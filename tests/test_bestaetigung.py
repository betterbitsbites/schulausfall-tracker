import re

import pytest

from tracker import mail

from .conftest import SCHULE


@pytest.fixture
def postfach(app, monkeypatch):
    app.config.update(SMTP_HOST="smtp.example.org", SMTP_ABSENDER="tracker@example.org")
    gesendet = []
    monkeypatch.setattr(mail, "_senden", lambda cfg, an, betreff, text: gesendet.append((an, text)))
    return gesendet


def anmelden(client, kontakt="eltern@example.org"):
    r = client.post("/api/v2/anmeldung", json={"schule": SCHULE, "kontakt": kontakt})
    return r.get_json()


def link(text):
    return re.search(r"http://localhost(/bestaetigen/\S+)", text)[1]


def status(client, token):
    return client.get("/api/v2/status", headers={"Authorization": f"Bearer {token}"}).get_json()


def test_anmeldung_sendet_link_und_bestaetigen(client, postfach, conn_app):
    d = anmelden(client)
    assert d["bestaetigung_gesendet"] is True and postfach[0][0] == "eltern@example.org"
    pfad = link(postfach[0][1])
    assert status(client, d["token"])["kontakt_bestaetigt"] is False
    # GET bestätigt nicht (Mail-Scanner), erst der Knopf
    assert "Adresse bestätigen" in client.get(pfad).get_data(as_text=True)
    assert status(client, d["token"])["kontakt_bestaetigt"] is False
    assert "ist bestätigt" in client.post(pfad).get_data(as_text=True)
    s = status(client, d["token"])
    assert s["kontakt_bestaetigt"] is True and s["bestaetigung_moeglich"] is True
    # Link nur einmal gültig, gespeichert nur der Hash
    assert client.post(pfad).status_code == 404
    assert pfad.rsplit("/", 1)[1] not in str(conn_app.execute("select * from instanz").fetchall()[0])


def test_ohne_mailversand_oder_adresse_kein_versand(client, app, monkeypatch):
    gesendet = []
    monkeypatch.setattr(mail, "_senden", lambda *a: gesendet.append(a))
    assert anmelden(client)["bestaetigung_gesendet"] is False  # kein SMTP eingetragen
    app.config.update(SMTP_HOST="smtp.example.org", SMTP_ABSENDER="tracker@example.org")
    d = anmelden(client, "Familie Muster, Tel. 123")
    assert d["bestaetigung_gesendet"] is False and not gesendet
    assert status(client, d["token"])["bestaetigung_moeglich"] is False


def test_erneut_senden_mit_abstand(client, postfach, conn_app):
    d = anmelden(client)
    kopf = {"Authorization": f"Bearer {d['token']}"}
    r = client.post("/api/v2/bestaetigung", headers=kopf)
    assert r.status_code == 409 and "gerade erst" in r.get_json()["fehler"]
    conn_app.execute("update instanz set bestaetigung_gesendet='2000-01-01T00:00:00'")
    conn_app.commit()
    assert client.post("/api/v2/bestaetigung", headers=kopf).get_json() == {"gesendet": True}
    assert len(postfach) == 2
    assert client.post(link(postfach[0][1])).status_code == 404  # alter Link ersetzt
    assert client.post(link(postfach[1][1])).status_code == 200


def test_abgelaufener_link(client, postfach, conn_app):
    anmelden(client)
    conn_app.execute("update instanz set bestaetigung_bis='2000-01-01T00:00:00'")
    conn_app.commit()
    assert client.get(link(postfach[0][1])).status_code == 404


def test_versandfehler_wird_gemeldet(client, app, monkeypatch):
    app.config.update(SMTP_HOST="smtp.example.org", SMTP_ABSENDER="tracker@example.org")

    def kaputt(*a):
        raise OSError("weg")
    monkeypatch.setattr(mail, "_senden", kaputt)
    assert anmelden(client)["bestaetigung_gesendet"] is False


def test_loeschen_entfernt_bestaetigung(client, postfach, conn_app):
    from tracker import instanzen
    d = anmelden(client)
    client.post(link(postfach[0][1]))
    instanzen.loeschen(conn_app, d["instanz"], daten_behalten=True)
    r = conn_app.execute("select kontakt, kontakt_bestaetigt, bestaetigung_hash from instanz").fetchone()
    assert tuple(r) == ("", None, None)


def test_freigabe_nur_bestaetigt(client, postfach, conn_app, app):
    from .test_admin import passwort_setzen
    app.config["NUR_BESTAETIGTE"] = True
    d = anmelden(client)
    passwort_setzen(conn_app)
    client.post("/admin/login", data={"passwort": "richtig-langes-pw"})
    r = client.post(f"/admin/instanz/{d['instanz']}/status", data={"status": "frei"}, follow_redirects=True)
    assert "nur mit bestätigter" in r.get_data(as_text=True)
    assert conn_app.execute("select status from instanz").fetchone()[0] == "wartend"
    client.post(link(postfach[0][1]))
    client.post(f"/admin/instanz/{d['instanz']}/status", data={"status": "frei"})
    assert conn_app.execute("select status from instanz").fetchone()[0] == "frei"
    assert status(client, d["token"])["bestaetigung_noetig"] is True


def test_verwaltung_sendet_erneut(client, postfach, conn_app):
    from .test_admin import passwort_setzen
    d = anmelden(client)
    conn_app.execute("update instanz set bestaetigung_gesendet='2000-01-01T00:00:00'")
    conn_app.commit()
    passwort_setzen(conn_app)
    client.post("/admin/login", data={"passwort": "richtig-langes-pw"})
    html = client.get("/admin").get_data(as_text=True)
    assert "Bestätigung senden" in html
    r = client.post(f"/admin/instanz/{d['instanz']}/bestaetigung", follow_redirects=True)
    assert "Bestätigungsmail gesendet" in r.get_data(as_text=True) and len(postfach) == 2


def test_adresse_erkennen():
    assert mail.ist_adresse(" a.b@example.org ")
    for x in ("", "a@b", "a b@example.org", "x@example.org, y@example.org", "<a@example.org>"):
        assert not mail.ist_adresse(x)


def test_mails_je_adresse_begrenzt(client, postfach, conn_app):
    for _ in range(4):
        anmelden(client, "Eltern@Example.org")
    assert len(postfach) == mail.JE_ADRESSE_TAG  # auch über mehrere Instanzen, Groß/klein egal
    assert anmelden(client, "andere@example.org")["bestaetigung_gesendet"] is True


def test_mails_insgesamt_begrenzt(client, postfach, monkeypatch):
    monkeypatch.setattr(mail, "INSGESAMT_STUNDE", 2)
    from tracker import begrenzung
    ergebnisse = [anmelden(client, f"a{i}@example.org")["bestaetigung_gesendet"] for i in range(3)]
    begrenzung.leeren()
    assert ergebnisse == [True, True, False]
