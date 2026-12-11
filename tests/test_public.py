from datetime import date

import pytest

from tracker import create_app
from tracker.views_public import zeitraum

from .test_auswertung import melde, schule

HEUTE = date.today()


@pytest.fixture
def client_mit_daten(app, conn_app):
    i = schule(conn_app)
    melde(conn_app, i, "vp", "07a", HEUTE.isoformat(), [(1, "englisch", "ausfall")])
    p = schule(conn_app, "1111")
    melde(conn_app, p, "plan", "05b", HEUTE.isoformat(), [(1, "englisch", "ausfall"), (2, "sport", "stattgefunden")], stufe=5)
    conn_app.execute("update instanz set kontakt='geheim@example.org'")
    conn_app.commit()
    return app.test_client()


def test_startseite_200_und_vorlaeufig(client_mit_daten):
    r = client_mit_daten.get("/")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "vorläufig" in html and "50" in html  # Quote plan 50 %


def test_json_auswertung(client_mit_daten):
    r = client_mit_daten.get("/api/v2/auswertung/gesamt")
    d = r.get_json()
    assert r.status_code == 200 and d["gruppe"] == "gesamt"
    assert {z["erfassung"] for z in d["zeilen"]} == {"plan", "vp"}
    assert d["von"] and d["bis"]


def test_html_auswertung_stufe(client_mit_daten):
    r = client_mit_daten.get("/auswertung/stufe")
    assert r.status_code == 200 and "<table" in r.get_data(as_text=True)


def test_kleine_gruppen_werden_zusammengefasst(client_mit_daten):
    # zwei Schulen: weder einzeln noch als „weitere“ sichtbar
    assert client_mit_daten.get("/api/v2/auswertung/kreis").get_json()["zeilen"] == []
    assert client_mit_daten.get("/api/v2/auswertung/fach").get_json()["zeilen"] == []


def test_schule_als_name(client_mit_daten):
    html = client_mit_daten.get("/auswertung/schule").get_data(as_text=True)
    assert "Musterschule" in html


@pytest.mark.parametrize("url", [
    "/auswertung/fach?schule=DE-HE/9999", "/auswertung/klasse",
    "/auswertung/stufe?von=2026-12-01&bis=2026-12-02", "/auswertung/gesamt?monat=2026-13",
    "/auswertung/gesamt?stufe=x", "/auswertung/gesamt?lehrer=x", "/api/v2/auswertung/schulform?schule=DE-HE/9999",
    "/auswertung/gesamt?halbjahr=2026-3"])
def test_unerlaubte_auswertungen_400(client, url):
    assert client.get(url).status_code == 400


def test_zeitraum():
    h = date(2026, 12, 11)
    assert zeitraum({}, h) == (date(2026, 8, 1), date(2027, 1, 31))
    assert zeitraum({"monat": "2026-12"}, h) == (date(2026, 12, 1), date(2026, 12, 31))
    assert zeitraum({"monat": "2027-02"}, h) == (date(2027, 2, 1), date(2027, 2, 28))
    assert zeitraum({"halbjahr": "2026-1"}, h) == (date(2026, 8, 1), date(2027, 1, 31))
    assert zeitraum({"halbjahr": "2026-2"}, h) == (date(2027, 2, 1), date(2027, 7, 31))
    with pytest.raises(ValueError):
        zeitraum({"monat": "2026-12", "halbjahr": "2026-1"}, h)


def test_monat_und_halbjahr_parameter(client_mit_daten):
    assert client_mit_daten.get(f"/auswertung/gesamt?monat={HEUTE:%Y-%m}").status_code == 200
    assert client_mit_daten.get("/auswertung/gesamt?halbjahr=2026-1").status_code == 200


def test_teilnehmer_ohne_kontakt(client_mit_daten):
    html = client_mit_daten.get("/teilnehmer").get_data(as_text=True)
    assert "Musterschule" in html and "geheim@example.org" not in html


def test_methodik(client):
    html = client.get("/methodik").get_data(as_text=True)
    assert "plan" in html and "Schnee" in html


def test_impressum_aus_config(tmp_path):
    (tmp_path / "config.toml").write_text('impressum = "Musterverein e. V."\n')
    c = create_app({"DATA_DIR": str(tmp_path), "TESTING": True}).test_client()
    assert "Musterverein e. V." in c.get("/impressum").get_data(as_text=True)
    assert "noch nicht hinterlegt" in c.get("/datenschutz").get_data(as_text=True)


def test_leere_tabelle_nennt_mindestzahl(client):
    html = client.get("/").get_data(as_text=True)
    assert "mindestens 3 Schulen" in html
