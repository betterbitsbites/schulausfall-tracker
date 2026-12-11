"""Befunde aus dem Review: je ein Test, der den Fehler zeigt."""
from datetime import date, timedelta

from tracker import auswertung as aw
from tracker import create_app, instanzen

from .conftest import SCHULE, _anmelden
from .test_annahme import meldung, senden
from .test_auswertung import melde, schule

HEUTE = date.today()


# 1: Schuldaten nicht durch Anmeldung oder wartende Instanz überschreibbar
def test_anmeldung_ueberschreibt_vorhandene_schule_nicht(client, conn_app):
    _anmelden(client)
    _anmelden(client, schule={**SCHULE, "name": "BOESER NAME", "kreis": "01001"}, ip="192.0.2.77")
    assert tuple(conn_app.execute("select name, kreis from schule").fetchone()) == ("Musterschule", "06999")


def test_wartende_instanz_aendert_schuldaten_nicht(client, conn_app):
    token, iid = _anmelden(client)
    senden(client, token, meldung(iid, schule={**SCHULE, "name": "Anders"}))
    assert conn_app.execute("select name from schule").fetchone()[0] == "Musterschule"
    instanzen.setze_status(conn_app, iid, "frei")
    senden(client, token, meldung(iid, schule={**SCHULE, "name": "Anders"}))
    assert conn_app.execute("select name from schule").fetchone()[0] == "Anders"


# 2: „weitere“ nur, wenn sie selbst mindestens 3 verschiedene Schulen und 2 Gruppen umfasst
def test_weitere_mit_einer_schule_wird_unterdrueckt(conn):
    ids = [schule(conn, k) for k in ("1111", "2222", "3333")]
    for i in ids:
        melde(conn, i, "plan", "07a", "2026-12-10", [(1, "englisch", "ausfall")])
    melde(conn, ids[0], "plan", "07a", "2026-12-11", [(1, "latein", "ausfall")])
    melde(conn, ids[0], "plan", "07a", "2026-12-14", [(1, "kunst", "ausfall")])
    z = aw.zusammenfassen(aw.kennzahlen(conn, date(2026, 12, 1), date(2026, 12, 31), "fach",
                                        heute=date(2027, 3, 1)))
    assert [r["gruppe"] for r in z] == ["englisch"]


def test_weitere_zaehlt_verschiedene_schulen(conn):
    ids = [schule(conn, k) for k in ("1111", "2222", "3333")]
    for i in ids:
        melde(conn, i, "plan", "07a", "2026-12-10", [(1, "latein", "ausfall"), (2, "kunst", "ausfall")])
    for i in ids[:2]:
        melde(conn, i, "plan", "07a", "2026-12-11", [(1, "musik", "ausfall"), (2, "sport", "ausfall")])
    z = {r["gruppe"]: r for r in aw.zusammenfassen(aw.kennzahlen(
        conn, date(2026, 12, 1), date(2026, 12, 31), "fach", heute=date(2027, 3, 1)))}
    assert "weitere" not in z  # musik+sport: nur 2 verschiedene Schulen


def test_oeffentliches_json_ohne_interne_felder(client):
    d = client.get("/api/v2/auswertung/gesamt").get_json()
    assert all(not k.startswith("_") for z in d["zeilen"] for k in z)


# 3: Verwaltung im Browser: Referrer-Policy und Cookie
def test_referrer_policy_same_origin(client):
    assert client.get("/").headers["Referrer-Policy"] == "same-origin"


def test_cookie_secure_nur_mit_https(tmp_path):
    a = create_app({"DATA_DIR": str(tmp_path / "a")})
    assert a.config["SESSION_COOKIE_SECURE"] is False
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "config.toml").write_text("https = true\n")
    assert create_app({"DATA_DIR": str(tmp_path / "b")}).config["SESSION_COOKIE_SECURE"] is True


def test_login_mit_browser_origin(client, conn_app):
    from .test_admin import passwort_setzen
    passwort_setzen(conn_app)
    r = client.post("/admin/login", data={"passwort": "richtig-langes-pw"},
                    headers={"Origin": "http://localhost", "Referer": "http://localhost/admin/login"})
    assert r.status_code == 302


# 4: „Zahlen behalten“ hält die Zahlen in der Auswertung
def test_geloeschte_instanz_mit_daten_zaehlt_weiter(conn):
    i = schule(conn)
    melde(conn, i, "plan", "07a", "2026-12-10", [(1, "englisch", "ausfall")])
    instanzen.loeschen(conn, i, daten_behalten=True)
    assert aw.kennzahlen(conn, date(2026, 12, 1), date(2026, 12, 31), heute=date(2027, 3, 1))[0]["ausfall"] == 1
    assert aw.teilnehmer(conn) == []


def test_geloeschte_instanz_kann_nicht_melden(client, conn_app):
    token, iid = _anmelden(client)
    conn_app.execute("update instanz set status='geloescht' where id=?", (iid,))
    conn_app.commit()
    assert client.get("/api/v2/status", headers={"Authorization": f"Bearer {token}"}).status_code in (401, 403)


# 5: Datum nur als JJJJ-MM-TT
def test_iso_wochendatum_abgelehnt(client_mit_instanz, conn_app):
    client, token, iid = client_mit_instanz
    wd = HEUTE.strftime("%G-W%V-%u")
    r = senden(client, token, meldung(iid, tage=[{"datum": wd, "stunden": []}]))
    assert r.get_json()["angenommen"] == 0
    assert conn_app.execute("select count(*) from meldung_tag").fetchone()[0] == 0


def test_datum_als_liste_400(client_mit_instanz):
    client, token, iid = client_mit_instanz
    assert senden(client, token, meldung(iid, tage=[{"datum": [1], "stunden": []}])).status_code == 400


# 6: Fach nur ohne Filter oder mit Bundesland
def test_fach_mit_feinem_filter_400(client):
    assert client.get("/auswertung/fach?kreis=06999").status_code == 400
    assert client.get("/auswertung/fach?schulform=gymnasium").status_code == 400
    assert client.get("/auswertung/fach?stufe=7").status_code == 400
    assert client.get("/auswertung/fach?bundesland=DE-HE").status_code == 200


# 7: Weitergeleitete Kopfzeilen nur von eingetragenen Proxy-Quellen
def _proxy_app(tmp_path, quellen):
    (tmp_path / "config.toml").write_text(f"trusted_proxies = 1\nproxy_quellen = {quellen}\n")
    return create_app({"DATA_DIR": str(tmp_path), "TESTING": True}).test_client()


def test_xff_von_fremder_quelle_ignoriert(tmp_path):
    c = _proxy_app(tmp_path, '["10.0.0.1/32"]')
    r = c.get("/admin/login", environ_base={"REMOTE_ADDR": "198.51.100.9"},
              headers={"X-Forwarded-For": "127.0.0.1"})
    assert r.status_code == 404


def test_xff_von_proxy_quelle_beachtet(tmp_path):
    c = _proxy_app(tmp_path, '["10.0.0.1/32"]')
    r = c.get("/admin/login", environ_base={"REMOTE_ADDR": "10.0.0.1"},
              headers={"X-Forwarded-For": "198.51.100.7"})
    assert r.status_code == 404
    r = c.get("/admin/login", environ_base={"REMOTE_ADDR": "10.0.0.1"},
              headers={"X-Forwarded-For": "192.168.1.20"})
    assert r.status_code == 200


# 8: Protokoll nur für angemeldete Instanzen, alte Zeilen werden gelöscht
def test_unauthentifizierte_anfragen_nicht_protokolliert(client, conn_app):
    for _ in range(3):
        client.get("/api/v2/status")
    assert conn_app.execute("select count(*) from protokoll").fetchone()[0] == 0


def test_alte_protokollzeilen_werden_geloescht(client_mit_instanz, conn_app):
    client, token, _ = client_mit_instanz
    conn_app.execute("insert into protokoll(zeit, instanz_id, pfad, code, bytes) values ('2020-01-01T00:00:00', null, '/x', 200, 0)")
    conn_app.commit()
    client.get("/api/v2/status", headers={"Authorization": f"Bearer {token}"})
    assert conn_app.execute("select count(*) from protokoll where zeit < '2021'").fetchone()[0] == 0


# 9: Öffentliche Auswertung wird kurz zwischengespeichert
def test_auswertung_cache(client, monkeypatch):
    from tracker import views_public
    aufrufe = []
    echt = views_public.aw.kennzahlen
    monkeypatch.setattr(views_public.aw, "kennzahlen", lambda *a, **k: aufrufe.append(1) or echt(*a, **k))
    client.get("/")
    client.get("/")
    client.get("/api/v2/auswertung/gesamt")
    assert len(aufrufe) == 1


def test_admin_netze_als_text_wird_abgewiesen(tmp_path):
    import pytest
    (tmp_path / "config.toml").write_text('admin_netze = "192.168.0.0/16"\n')
    with pytest.raises(ValueError):
        create_app({"DATA_DIR": str(tmp_path), "TESTING": True})
