from datetime import date, timedelta

from tracker.schema import schuljahr

from .conftest import SCHULE, _anmelden

HEUTE = date.today()
D1 = (HEUTE - timedelta(days=1)).isoformat()
D2 = HEUTE.isoformat()


def meldung(iid, tage=None, erfassung="plan", klasse="07d", schule=SCHULE, **extra):
    if tage is None:
        tage = [{"datum": D1, "stunden": [
                    {"stunde": 1, "fach": "englisch", "status": "stattgefunden"},
                    {"stunde": 2, "fach": "englisch", "status": "ausfall"}]},
                {"datum": D2, "stunden": []}]
    m = {"schema": 2, "instanz": iid, "erfassung": erfassung, "schule": schule,
         "klassen": [{"name": klasse, "stufe": 7, "schuljahr": schuljahr(HEUTE), "tage": tage}]}
    m.update(extra)
    return m


def senden(client, token, m):
    return client.post("/api/v2/meldung", json=m, headers={"Authorization": f"Bearer {token}"})


def test_meldung_wird_gespeichert(client_mit_instanz, conn_app):
    client, token, iid = client_mit_instanz
    r = senden(client, token, meldung(iid))
    assert r.status_code == 200
    assert r.get_json() == {"angenommen": 2, "abgelehnt": []}
    assert conn_app.execute("select count(*) from meldung_tag").fetchone()[0] == 2
    assert conn_app.execute("select count(*) from meldung_stunde").fetchone()[0] == 2
    assert conn_app.execute("select zuletzt_gemeldet_am from instanz").fetchone()[0]
    assert tuple(conn_app.execute("select name, stufe from klasse").fetchone()) == ("07d", 7)


def test_erneutes_senden_ersetzt(client_mit_instanz, conn_app):
    client, token, iid = client_mit_instanz
    senden(client, token, meldung(iid))
    senden(client, token, meldung(iid, tage=[{"datum": D1, "stunden": [
        {"stunde": 5, "fach": "sport", "status": "ausfall_betreuung"}]}]))
    rows = conn_app.execute("select datum, stunde from meldung_stunde").fetchall()
    assert [tuple(r) for r in rows] == [(D1, 5)]
    assert conn_app.execute("select count(*) from meldung_tag").fetchone()[0] == 2


def test_fremde_schule_403(client_mit_instanz, conn_app):
    client, token, iid = client_mit_instanz
    r = senden(client, token, meldung(iid, schule={**SCHULE, "kennung": "8888"}))
    assert r.status_code == 403 and r.get_json()["fehler"] == "schule"
    assert conn_app.execute("select count(*) from meldung_tag").fetchone()[0] == 0


def test_fremde_instanz_id_403(client_mit_instanz):
    client, token, _ = client_mit_instanz
    r = senden(client, token, meldung("andere-id"))
    assert r.status_code == 403 and r.get_json()["fehler"] == "instanz"


def test_harter_fehler_speichert_nichts_und_zaehlt_fehler(client_mit_instanz, conn_app):
    client, token, iid = client_mit_instanz
    m = meldung(iid)
    m["klassen"][0]["tage"][0]["stunden"][0]["lehrer"] = "XY"
    r = senden(client, token, m)
    assert r.status_code == 400 and r.get_json()["fehler"]
    assert conn_app.execute("select count(*) from meldung_tag").fetchone()[0] == 0
    assert conn_app.execute("select fehler from instanz").fetchone()[0] == 1


def test_kein_json_400(client_mit_instanz):
    client, token, _ = client_mit_instanz
    r = client.post("/api/v2/meldung", data="x", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 400


def test_ohne_token_401(client):
    assert client.post("/api/v2/meldung", json={}).status_code == 401


def test_teilweise_abgelehnte_tage(client_mit_instanz, conn_app):
    client, token, iid = client_mit_instanz
    morgen = (HEUTE + timedelta(days=1)).isoformat()
    r = senden(client, token, meldung(iid, tage=[{"datum": D2, "stunden": []},
                                                 {"datum": morgen, "stunden": []}]))
    assert r.get_json() == {"angenommen": 1, "abgelehnt": [
        {"klasse": "07d", "datum": morgen, "grund": "Zukunft"}]}
    assert conn_app.execute("select count(*) from meldung_tag").fetchone()[0] == 1


def test_klassenverzeichnis_waechst_nur(client_mit_instanz, conn_app):
    client, token, iid = client_mit_instanz
    sj = schuljahr(HEUTE)
    tage = [{"datum": D2, "stunden": []}]
    senden(client, token, meldung(iid, tage, "vp", klassenverzeichnis={"schuljahr": sj, "klassen": ["07a", "07b"]}))
    senden(client, token, meldung(iid, tage, "vp", klassenverzeichnis={"schuljahr": sj, "klassen": ["07c"]}))
    namen = {r[0] for r in conn_app.execute("select name from klasse")}
    assert namen == {"07a", "07b", "07c", "07d"}


def test_verzeichnisklasse_bekommt_stufe_aus_name(client_mit_instanz, conn_app):
    client, token, iid = client_mit_instanz
    sj = schuljahr(HEUTE)
    senden(client, token, meldung(iid, [{"datum": D2, "stunden": []}], "vp",
                                  klassenverzeichnis={"schuljahr": sj, "klassen": ["05a", "Q1", "R7x"]}))
    stufen = {r[0]: r[1] for r in conn_app.execute("select name, stufe from klasse")}
    assert stufen["05a"] == 5 and stufen["Q1"] == 12 and stufen["R7x"] == 7


def test_widerspruch_bei_abweichenden_ausfaellen(client, conn_app):
    tok_a, a = _anmelden(client)
    tok_b, b = _anmelden(client)
    tok_c, c = _anmelden(client)
    kv = {"schuljahr": schuljahr(HEUTE), "klassen": ["07d"]}

    def vp(stunde):
        return [{"datum": D1, "stunden": [{"stunde": stunde, "fach": "englisch", "status": "ausfall"}]}]
    senden(client, tok_a, meldung(a))  # plan: Ausschnitt eines Kindes, nie Widerspruch
    senden(client, tok_b, meldung(b, tage=vp(3), erfassung="vp", klassenverzeichnis=kv))
    assert conn_app.execute("select count(*) from widerspruch").fetchone()[0] == 0
    senden(client, tok_c, meldung(c, tage=vp(3), erfassung="vp", klassenverzeichnis=kv))
    assert conn_app.execute("select count(*) from widerspruch").fetchone()[0] == 0
    senden(client, tok_c, meldung(c, tage=vp(4), erfassung="vp", klassenverzeichnis=kv))
    rows = conn_app.execute("select instanz_a, instanz_b from widerspruch").fetchall()
    assert [tuple(r) for r in rows] == [tuple(sorted((b, c)))]
    senden(client, tok_c, meldung(c, tage=vp(5), erfassung="vp", klassenverzeichnis=kv))
    assert conn_app.execute("select count(*) from widerspruch").fetchone()[0] == 1


def test_zu_grosse_anfrage_413(client_mit_instanz):
    client, token, iid = client_mit_instanz
    r = client.post("/api/v2/meldung", data=b"{" + b" " * (1024 * 1024 + 10) + b"}",
                    content_type="application/json", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 413


def test_meldung_begrenzung(client_mit_instanz, monkeypatch):
    from tracker import views_api
    client, token, iid = client_mit_instanz
    monkeypatch.setattr(views_api, "MELDUNGEN_JE_STUNDE", 2)
    for _ in range(2):
        assert senden(client, token, meldung(iid)).status_code == 200
    assert senden(client, token, meldung(iid)).status_code == 429
