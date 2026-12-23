import hashlib

from .conftest import SCHULE, _anmelden


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def abgleich(client, token, liste):
    return client.post("/api/v2/zugang", json={"zugaenge": liste}, headers={"Authorization": f"Bearer {token}"})


def test_doppelter_zugang_wird_erkannt(client, conn_app):
    t1, _ = _anmelden(client, SCHULE)
    t2, _ = _anmelden(client, SCHULE)
    a, b = sha("9999:max.muster"), sha("9999:erika.muster")
    assert abgleich(client, t1, [a, b]).get_json() == {"doppelt": []}
    assert abgleich(client, t2, [a]).get_json() == {"doppelt": [a]}
    assert abgleich(client, t1, [a, b]).get_json() == {"doppelt": [a]}
    # gespeichert wird nur ein HMAC, nicht der gesendete Wert
    gespeichert = {r[0] for r in conn_app.execute("select schluessel from zugang")}
    assert a not in gespeichert and len(gespeichert) == 2


def test_abgleich_ersetzt_liste(client, conn_app):
    t1, _ = _anmelden(client, SCHULE)
    t2, _ = _anmelden(client, SCHULE)
    a = sha("9999:max.muster")
    abgleich(client, t1, [a])
    abgleich(client, t1, [])  # Zugang in Instanz 1 entfernt
    assert abgleich(client, t2, [a]).get_json() == {"doppelt": []}


def test_geloeschte_instanz_zaehlt_nicht(client, conn_app):
    from tracker import instanzen
    t1, i1 = _anmelden(client, SCHULE)
    t2, _ = _anmelden(client, SCHULE)
    a = sha("9999:max.muster")
    abgleich(client, t1, [a])
    instanzen.loeschen(conn_app, i1, daten_behalten=True)
    assert abgleich(client, t2, [a]).get_json() == {"doppelt": []}
    assert conn_app.execute("select count(*) from zugang where instanz_id=?", (i1,)).fetchone()[0] == 0


def test_abgleich_formfehler_und_ohne_token(client):
    t1, _ = _anmelden(client, SCHULE)
    assert abgleich(client, t1, ["max.muster"]).status_code == 400  # nie Klartext
    assert abgleich(client, t1, [sha(str(i)) for i in range(51)]).status_code == 400
    assert client.post("/api/v2/zugang", json={"zugaenge": [], "x": 1},
                       headers={"Authorization": f"Bearer {t1}"}).status_code == 400
    assert client.post("/api/v2/zugang", json={"zugaenge": []}).status_code == 401


def test_verwaltung_zeigt_geteilte_zugaenge(client, conn_app):
    from .test_admin import passwort_setzen
    t1, i1 = _anmelden(client, SCHULE)
    t2, i2 = _anmelden(client, SCHULE)
    a = sha("9999:max.muster")
    abgleich(client, t1, [a])
    abgleich(client, t2, [a])
    passwort_setzen(conn_app)
    client.post("/admin/login", data={"passwort": "richtig-langes-pw"})
    html = client.get("/admin").get_data(as_text=True)
    assert f"gleicher Lanis-Zugang wie {i2[:8]}" in html and f"gleicher Lanis-Zugang wie {i1[:8]}" in html
