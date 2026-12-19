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


def test_einzelne_schulen_sichtbar(client_mit_daten):
    assert client_mit_daten.get("/api/v2/auswertung/kreis").get_json()["zeilen"] != []
    fach = client_mit_daten.get("/api/v2/auswertung/fach?schule=DE-HE/9999").get_json()
    assert [z["gruppe"] for z in fach["zeilen"]] == ["englisch"]
    assert client_mit_daten.get("/auswertung/fach?kreis=06999&stufe=7").status_code == 200


def test_schule_als_name(client_mit_daten):
    html = client_mit_daten.get("/auswertung/schule").get_data(as_text=True)
    assert "Musterschule" in html


@pytest.mark.parametrize("url", [
    "/auswertung/klasse",
    "/auswertung/stufe?von=2026-12-01&bis=2026-12-02", "/auswertung/gesamt?monat=2026-13",
    "/auswertung/gesamt?stufe=x", "/auswertung/gesamt?lehrer=x",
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



def test_auswahl_formular_schulen_und_zeitraum(client_mit_daten):
    html = client_mit_daten.get("/auswertung/fach").get_data(as_text=True)
    assert '<select name="schule"' in html and 'value="DE-HE/9999"' in html
    assert '<select name="zeitraum"' in html and f'value="{HEUTE:%Y-%m}"' in html
    assert '<select name="stufe"' in html


def test_leere_auswahl_wird_ignoriert(client_mit_daten):
    r = client_mit_daten.get("/api/v2/auswertung/fach?schule=&stufe=&zeitraum=")
    assert r.status_code == 200 and r.get_json()["filter"] == {}


def test_zeitraum_parameter(client_mit_daten):
    d = client_mit_daten.get(f"/api/v2/auswertung/gesamt?zeitraum={HEUTE:%Y-%m}").get_json()
    assert d["von"] == f"{HEUTE:%Y-%m}-01"
    d = client_mit_daten.get("/api/v2/auswertung/gesamt?zeitraum=2026-2").get_json()
    assert (d["von"], d["bis"]) == ("2027-02-01", "2027-07-31")
    assert client_mit_daten.get("/auswertung/gesamt?zeitraum=quatsch").status_code == 400


def test_auswahl_bleibt_gewaehlt(client_mit_daten):
    html = client_mit_daten.get("/auswertung/fach?schule=DE-HE/9999").get_data(as_text=True)
    assert 'value="DE-HE/9999" selected' in html


def test_zeitraeume_auswahl():
    from tracker.views_public import zeitraeume
    werte = [v for v, _ in zeitraeume(date(2027, 1, 15))]
    assert werte[:3] == ["2026-1", "2027-01", "2026-12"]
    assert "2026-2" not in werte and "2025-2" in werte and "2025-08" in werte
    assert [v for v, _ in zeitraeume(date(2027, 3, 1))][:2] == ["2026-2", "2026-1"]


def test_gruppenlinks_behalten_auswahl(client_mit_daten):
    html = client_mit_daten.get("/auswertung/gesamt?schule=DE-HE/9999").get_data(as_text=True)
    assert 'href="/auswertung/fach?schule=DE-HE%2F9999"' in html


def test_umschalter_vertretung(app, conn_app):
    p = schule(conn_app, "1111")
    melde(conn_app, p, "plan", "05b", HEUTE.isoformat(),
          [(1, "englisch", "ausfall_vertretung"), (2, "sport", "stattgefunden")], stufe=5)
    c = app.test_client()
    plan = lambda d: next(z for z in d["zeilen"] if z["erfassung"] == "plan")
    assert plan(c.get("/api/v2/auswertung/gesamt").get_json())["quote"] == 0.5
    assert plan(c.get("/api/v2/auswertung/gesamt?vertretung=stattgefunden").get_json())["quote"] == 0.0
    assert c.get("/api/v2/auswertung/gesamt?vertretung=quatsch").status_code == 400
    html = c.get("/auswertung/gesamt?vertretung=stattgefunden").get_data(as_text=True)
    assert "Vertretung zählt als" in html and "vertretung=ausfall" in html


def test_neues_layout_kacheln_balken_ohne_inline(client_mit_daten):
    html = client_mit_daten.get("/auswertung/stufe").get_data(as_text=True)
    assert 'class="kacheln"' in html and 'class="balken"' in html
    assert "Klassen-Schultage" in html and "Stufe 5" in html
    assert "style=" not in html and "<script>" not in html        # CSP: keine Inline-Stile/-Skripte
    assert 'src="/static/auswahl.js"' in html and "<noscript><button>" in html


def test_filter_zeigt_schulnamen(client_mit_daten):
    html = client_mit_daten.get("/auswertung/stufe?schule=DE-HE/9999").get_data(as_text=True)
    assert "Schule: Musterschule" in html and "schule = DE-HE" not in html


def test_startseite_verlauf_und_stufen(client_mit_daten):
    html = client_mit_daten.get("/").get_data(as_text=True)
    assert "Verlauf nach Monat" in html and "Nach Stufe" in html


def test_zahl_deutsch():
    from tracker.darstellung import zahl
    assert zahl(1234.5, 2) == "1.234,50" and zahl(None) == "–" and zahl(0.9, 2) == "0,90"


def test_chip_zeigt_keine_namen_nicht_freigeschalteter_schulen(client_mit_daten, conn_app):
    from .test_auswertung import schule
    schule(conn_app, "7777", frei=False)
    conn_app.execute("update schule set name='Geheimschule' where kennung='7777'")
    conn_app.commit()
    html = client_mit_daten.get("/auswertung/stufe?schule=DE-HE/7777").get_data(as_text=True)
    assert "Geheimschule" not in html


def test_zeitraum_beschriftung_aus_monat_und_halbjahr(client_mit_daten):
    html = client_mit_daten.get("/auswertung/stufe?monat=2025-09").get_data(as_text=True)
    assert "September 2025" in html and "laufendes Halbjahr (" not in html
    assert 'value="2025-09" selected' in html or "2025-09" in html
    html = client_mit_daten.get("/?halbjahr=2025-2").get_data(as_text=True)
    assert "2. Halbjahr 2025/26" in html


def test_kachel_ohne_bezug_ohne_nullsatz(client_mit_daten, conn_app):
    from .test_auswertung import melde
    iid = conn_app.execute("select id from instanz limit 1").fetchone()[0]
    melde(conn_app, iid, "vp", "Q1", HEUTE.isoformat(), [(1, "englisch", "ausfall")], stufe=12)
    html = client_mit_daten.get("/auswertung/stufe?stufe=12").get_data(as_text=True)
    assert "in 0 Klassen-Schultagen" not in html


def test_balken_zeigen_prozentanteile(client_mit_daten):
    html = client_mit_daten.get("/auswertung/stufe").get_data(as_text=True)
    assert 'class="anteile"' in html and "ohne Ersatz 100 %" in html
