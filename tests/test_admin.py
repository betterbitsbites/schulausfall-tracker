import pytest
from werkzeug.security import generate_password_hash

from tracker import create_app

from .conftest import _anmelden


def passwort_setzen(conn, pw="richtig-langes-pw"):
    conn.execute("insert into setting values ('admin_passwort_hash', ?)", (generate_password_hash(pw),))
    conn.commit()


@pytest.fixture
def client_admin(client, conn_app):
    passwort_setzen(conn_app)
    r = client.post("/admin/login", data={"passwort": "richtig-langes-pw"})
    assert r.status_code == 302
    return client


def test_admin_aus_fremdem_netz_404(client):
    assert client.get("/admin", environ_base={"REMOTE_ADDR": "198.51.100.7"}).status_code == 404
    assert client.get("/admin/login", environ_base={"REMOTE_ADDR": "198.51.100.7"}).status_code == 404


def test_leere_admin_netze_erlauben_alle(tmp_path):
    (tmp_path / "config.toml").write_text("admin_netze = []\n")
    c = create_app({"DATA_DIR": str(tmp_path), "TESTING": True}).test_client()
    assert c.get("/admin/login", environ_base={"REMOTE_ADDR": "198.51.100.7"}).status_code == 200


def test_ohne_login_umleitung(client):
    r = client.get("/admin")
    assert r.status_code == 302 and "/admin/login" in r.headers["Location"]


def test_ohne_passwort_hinweis(client):
    assert "admin-passwort" in client.get("/admin/login").get_data(as_text=True)
    assert client.post("/admin/login", data={"passwort": "x"}).status_code == 403


def test_login_falsch_richtig(client, conn_app):
    passwort_setzen(conn_app)
    assert client.post("/admin/login", data={"passwort": "falsch"}).status_code == 403
    assert client.post("/admin/login", data={"passwort": "richtig-langes-pw"}).status_code == 302
    assert client.get("/admin").status_code == 200
    client.post("/admin/logout")
    assert client.get("/admin").status_code == 302


def test_login_begrenzung(client, conn_app):
    passwort_setzen(conn_app)
    for _ in range(10):
        client.post("/admin/login", data={"passwort": "falsch"})
    assert client.post("/admin/login", data={"passwort": "richtig-langes-pw"}).status_code == 429


def test_uebersicht_zeigt_instanzen_und_kontakt(client_admin):
    _anmelden(client_admin)
    html = client_admin.get("/admin").get_data(as_text=True)
    assert "Musterschule" in html and "k@example.org" in html and "wartend" in html


def test_freigeben_aendert_status(client_admin, conn_app):
    _, iid = _anmelden(client_admin)
    r = client_admin.post(f"/admin/instanz/{iid}/status", data={"status": "frei"})
    assert r.status_code == 302
    assert conn_app.execute("select status from instanz").fetchone()[0] == "frei"
    assert client_admin.post(f"/admin/instanz/{iid}/status", data={"status": "boss"}).status_code == 400
    assert client_admin.post("/admin/instanz/gibtsnicht/status", data={"status": "frei"}).status_code == 404


def test_loeschen(client_admin, conn_app):
    _, a = _anmelden(client_admin)
    _, b = _anmelden(client_admin)
    client_admin.post(f"/admin/instanz/{a}/loeschen", data={"daten": "behalten"})
    client_admin.post(f"/admin/instanz/{b}/loeschen", data={"daten": "loeschen"})
    rows = conn_app.execute("select id, status, kontakt from instanz").fetchall()
    assert [tuple(r) for r in rows] == [(a, "geloescht", "")]


def test_post_fremde_herkunft_403(client_admin, conn_app):
    _, iid = _anmelden(client_admin)
    r = client_admin.post(f"/admin/instanz/{iid}/status", data={"status": "frei"},
                          headers={"Origin": "https://boese.example"})
    assert r.status_code == 403
    assert conn_app.execute("select status from instanz").fetchone()[0] == "wartend"


def test_backup_ist_sqlite(client_admin):
    r = client_admin.get("/admin/backup")
    assert r.status_code == 200 and r.data.startswith(b"SQLite format 3")
    assert "attachment" in r.headers["Content-Disposition"]


def test_menue_verwaltung_nur_im_admin_netz(client):
    html = client.get("/").get_data(as_text=True)
    assert 'href="/admin"' in html
    fremd = client.get("/", environ_base={"REMOTE_ADDR": "198.51.100.7"}).get_data(as_text=True)
    assert 'href="/admin"' not in fremd


def test_freigabe_leert_auswertungs_cache(client_admin, conn_app):
    from .test_auswertung import melde
    _, iid = _anmelden(client_admin)
    from datetime import date
    melde(conn_app, iid, "plan", "05b", date.today().isoformat(), [(1, "englisch", "ausfall")], stufe=5)
    conn_app.execute("update instanz set status='wartend' where id=?", (iid,))
    conn_app.commit()
    assert client_admin.get("/api/v2/auswertung/gesamt").get_json()["zeilen"] == []
    client_admin.post(f"/admin/instanz/{iid}/status", data={"status": "frei"})
    assert client_admin.get("/api/v2/auswertung/gesamt").get_json()["zeilen"] != []


def test_sitzung_ist_permanent_mit_ablauf(client_admin, app):
    client = client_admin
    assert app.permanent_session_lifetime.total_seconds() <= 8 * 3600
    cookie = client.get_cookie("session")
    assert cookie is not None and cookie.expires is not None


def test_sitzung_laeuft_nach_hoechstdauer_ab(client_admin, monkeypatch):
    from datetime import timedelta
    from tracker import views_admin
    client = client_admin
    assert client.get("/admin").status_code == 200
    monkeypatch.setattr(views_admin, "SITZUNG_MAX", timedelta(seconds=-1))
    r = client.get("/admin")
    assert r.status_code == 302 and "/admin/login" in r.headers["Location"]
    monkeypatch.setattr(views_admin, "SITZUNG_MAX", timedelta(hours=8))
    assert client.get("/admin").status_code == 302  # Sitzung wurde gelöscht


def test_alte_sitzung_ohne_zeitstempel_gilt_nicht(client, conn_app, app):
    with client.session_transaction() as s:
        s["admin"] = True  # wie vor dieser Version angelegt
    assert client.get("/admin").status_code == 302


def _widerspruch(conn, wid, datum="2026-12-01"):
    conn.execute("insert into widerspruch(id, bundesland, kennung, klasse, datum, instanz_a, instanz_b, erkannt_am) "
                 "values (?,'DE-HE','9999','07b',?,'aaaaaaaa-1','bbbbbbbb-2','2026-12-02T10:00:00')", (wid, datum))
    conn.commit()


def test_widerspruch_erledigt_und_wieder_offen(client_admin, conn_app):
    _widerspruch(conn_app, 1)
    _widerspruch(conn_app, 2, "2026-12-03")
    assert "2026-12-01" in client_admin.get("/admin").get_data(as_text=True)
    client_admin.post("/admin/widerspruch/erledigt", data={"id": "1"})
    html = client_admin.get("/admin").get_data(as_text=True)
    assert "2026-12-01" not in html and "2026-12-03" in html and "auch 1 erledigte zeigen" in html
    html = client_admin.get("/admin?widersprueche=alle").get_data(as_text=True)
    assert "2026-12-01" in html and "wieder öffnen" in html
    client_admin.post("/admin/widerspruch/erledigt", data={"id": "1", "rueckgaengig": "1"})
    assert conn_app.execute("select erledigt_am from widerspruch where id=1").fetchone()[0] is None
    client_admin.post("/admin/widerspruch/erledigt", data={"id": "alle"})
    assert conn_app.execute("select count(*) from widerspruch where erledigt_am is null").fetchone()[0] == 0
    assert client_admin.post("/admin/widerspruch/erledigt", data={"id": "x"}).status_code == 400


def test_widerspruch_erledigt_braucht_admin(client, conn_app):
    _widerspruch(conn_app, 1)
    client.post("/admin/widerspruch/erledigt", data={"id": "1"})
    assert conn_app.execute("select erledigt_am from widerspruch").fetchone()[0] is None
