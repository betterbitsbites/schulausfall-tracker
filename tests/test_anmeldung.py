import hashlib

from tracker import begrenzung, instanzen

from .conftest import SCHULE


def anmelden(client, schule=SCHULE, ip="192.0.2.5", **headers):
    return client.post("/api/v2/anmeldung", json={"schule": schule, "kontakt": "betreiber@example.org"},
                       environ_base={"REMOTE_ADDR": ip}, headers=headers)


def test_anmeldung_liefert_token_und_speichert_nur_hash(client, conn_app):
    r = anmelden(client)
    assert r.status_code == 201
    d = r.get_json()
    assert d["status"] == "wartend" and d["instanz"]
    row = conn_app.execute("select * from instanz").fetchone()
    assert row["token_hash"] == hashlib.sha256(d["token"].encode()).hexdigest()
    assert d["token"] not in [str(v) for v in tuple(row)]
    assert row["kontakt"] == "betreiber@example.org"
    assert conn_app.execute("select name from schule").fetchone()[0] == "Musterschule"
    assert r.headers["Cache-Control"] == "no-store"


def test_anmeldung_ungueltige_schule_400(client):
    r = anmelden(client, schule={**SCHULE, "kreis": "x"})
    assert r.status_code == 400 and r.get_json()["fehler"]


def test_anmeldung_kontakt_zu_lang_400(client):
    r = client.post("/api/v2/anmeldung", json={"schule": SCHULE, "kontakt": "x" * 201})
    assert r.status_code == 400


def test_anmeldung_kein_json_400(client):
    assert client.post("/api/v2/anmeldung", data="x").status_code == 400


def test_anmeldung_begrenzt_auf_5_je_stunde(client):
    for _ in range(5):
        assert anmelden(client).status_code == 201
    assert anmelden(client).status_code == 429
    assert anmelden(client, ip="192.0.2.6").status_code == 201


def test_xff_ohne_trusted_proxy_umgeht_begrenzung_nicht(client):
    for i in range(5):
        anmelden(client, **{"X-Forwarded-For": f"198.51.100.{i}"})
    assert anmelden(client, **{"X-Forwarded-For": "198.51.100.99"}).status_code == 429


def test_status_mit_token(client):
    token = anmelden(client).get_json()["token"]
    r = client.get("/api/v2/status", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.get_json()["status"] == "wartend"


def test_status_falsches_token_401_gesperrt_403(client, conn_app):
    d = anmelden(client).get_json()
    assert client.get("/api/v2/status").status_code == 401
    assert client.get("/api/v2/status", headers={"Authorization": "Bearer falsch"}).status_code == 401
    instanzen.setze_status(conn_app, d["instanz"], "gesperrt")
    r = client.get("/api/v2/status", headers={"Authorization": f"Bearer {d['token']}"})
    assert r.status_code == 403


def test_protokoll_ohne_ip(client, conn_app):
    token = anmelden(client).get_json()["token"]
    client.get("/api/v2/status", headers={"Authorization": f"Bearer {token}"},
               environ_base={"REMOTE_ADDR": "192.0.2.5"})
    row = conn_app.execute("select * from protokoll").fetchone()
    assert row["pfad"] == "/api/v2/status" and row["code"] == 200
    assert "192.0.2.5" not in [str(v) for v in tuple(row)]


def test_loeschen_mit_und_ohne_daten(conn):
    a, tok_a = instanzen.anmelden(conn, SCHULE, "a@example.org")
    b, _ = instanzen.anmelden(conn, SCHULE, "b@example.org")
    conn.execute("insert into meldung_tag values (?, 'DE-HE', '9999', '07d', '2026-12-10', 'plan', 7, 'x')", (a,))
    conn.execute("insert into meldung_tag values (?, 'DE-HE', '9999', '07d', '2026-12-10', 'plan', 7, 'x')", (b,))
    conn.commit()
    instanzen.loeschen(conn, a, daten_behalten=True)
    row = conn.execute("select * from instanz where id=?", (a,)).fetchone()
    assert row["kontakt"] == "" and row["status"] == "geloescht"
    assert instanzen.zum_token(conn, tok_a) is None
    assert conn.execute("select count(*) from meldung_tag where instanz_id=?", (a,)).fetchone()[0] == 1
    instanzen.loeschen(conn, b, daten_behalten=False)
    assert conn.execute("select count(*) from instanz where id=?", (b,)).fetchone()[0] == 0
    assert conn.execute("select count(*) from meldung_tag where instanz_id=?", (b,)).fetchone()[0] == 0


def test_begrenzung_fenster():
    begrenzung.leeren()
    assert all(begrenzung.erlaubt("k", 2, 3600, jetzt=t) for t in (0, 1))
    assert not begrenzung.erlaubt("k", 2, 3600, jetzt=2)
    assert begrenzung.erlaubt("k", 2, 3600, jetzt=3601)


def test_begrenzung_hat_obergrenze(monkeypatch):
    begrenzung.leeren()
    monkeypatch.setattr(begrenzung, "MAX_SCHLUESSEL", 50)
    for i in range(500):
        assert begrenzung.erlaubt(f"ip:{i}", 5, 3600, jetzt=float(i))
    assert begrenzung.anzahl_schluessel() <= 50
    # zuletzt benutzte Schlüssel bleiben begrenzt
    assert all(begrenzung.erlaubt("ip:499", 5, 3600, jetzt=500.0) for _ in range(4))
    assert not begrenzung.erlaubt("ip:499", 5, 3600, jetzt=500.0)


def test_begrenzung_raeumt_abgelaufene_zuerst(monkeypatch):
    begrenzung.leeren()
    monkeypatch.setattr(begrenzung, "MAX_SCHLUESSEL", 10)
    for i in range(10):  # füllt alles, Fenster 10 s: bei t=1000 längst abgelaufen
        begrenzung.erlaubt(f"alt:{i}", 2, 10, jetzt=float(i))
    for _ in range(2):  # gesperrt; beim Überlauf werden die abgelaufenen entfernt, nicht dieser
        begrenzung.erlaubt("aktiv", 2, 3600, jetzt=1000.0)
    begrenzung.erlaubt("neu", 2, 10, jetzt=1001.0)
    assert begrenzung.anzahl_schluessel() == 2
    assert not begrenzung.erlaubt("aktiv", 2, 3600, jetzt=1002.0)  # Sperre nicht vergessen
