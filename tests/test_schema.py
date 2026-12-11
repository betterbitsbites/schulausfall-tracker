import copy
from datetime import date, timedelta

import pytest

from tracker.schema import pruefe_meldung, schuljahr

HEUTE = date(2026, 12, 11)


def gueltig(erfassung="plan"):
    m = {
        "schema": 2, "instanz": "abc", "erfassung": erfassung,
        "schule": {"kennung": "9999", "name": "Musterschule", "bundesland": "DE-HE",
                   "kreis": "06999", "schulform": "gymnasium"},
        "klassen": [{"name": "07d", "stufe": 7, "schuljahr": "2026/27", "tage": [
            {"datum": "2026-12-10", "stunden": [
                {"stunde": 1, "fach": "englisch", "status": "stattgefunden"},
                {"stunde": 2, "fach": "englisch", "status": "ausfall"},
                {"stunde": 3, "fach": "mathematik", "status": "ausfall_vertretung", "fachfremd": True}]},
            {"datum": "2026-12-11", "stunden": []}]}],
    }
    if erfassung == "vp":
        m["klassen"][0]["tage"][0]["stunden"] = [
            {"stunde": 2, "fach": "englisch", "status": "ausfall"}]
        m["klassenverzeichnis"] = {"schuljahr": "2026/27", "klassen": ["07a", "07d"]}
    return m


def setze(obj, pfad, wert):
    for p in pfad[:-1]:
        obj = obj[p]
    obj[pfad[-1]] = wert


def test_beispiel_ist_gueltig():
    assert pruefe_meldung(gueltig(), HEUTE) == ([], [])
    assert pruefe_meldung(gueltig("vp"), HEUTE) == ([], [])


@pytest.mark.parametrize("pfad", [("lehrer",), ("schule", "ort"), ("klassen", 0, "lehrkraft"),
                                  ("klassen", 0, "tage", 0, "raum"),
                                  ("klassen", 0, "tage", 0, "stunden", 0, "text")])
def test_unbekanntes_feld_ist_harter_fehler(pfad):
    m = gueltig()
    setze(m, pfad, "x")
    fehler, _ = pruefe_meldung(m, HEUTE)
    assert any("unbekanntes Feld" in f for f in fehler)


@pytest.mark.parametrize("feld,wert", [("status", "krank"), ("fach", "E"), ("stunde", 13),
                                       ("stunde", "1"), ("stunde", True)])
def test_falsche_stundenwerte(feld, wert):
    m = gueltig()
    m["klassen"][0]["tage"][0]["stunden"][0][feld] = wert
    fehler, _ = pruefe_meldung(m, HEUTE)
    assert len(fehler) == 1


@pytest.mark.parametrize("pfad,wert", [
    (("schema",), 1), (("erfassung",), "auto"), (("schule", "kreis"), "6611"),
    (("schule", "bundesland"), "HE"), (("schule", "schulform"), "uni"),
    (("schule", "kennung"), "99/99"), (("schule", "name"), ""),
    (("klassen", 0, "name"), "<b>"), (("klassen", 0, "stufe"), 14),
    (("klassen", 0, "tage"), "x")])
def test_falsche_kopfwerte(pfad, wert):
    m = gueltig()
    setze(m, pfad, wert)
    fehler, _ = pruefe_meldung(m, HEUTE)
    assert fehler


def test_fehlende_pflichtfelder():
    m = gueltig()
    del m["schule"]["kreis"]
    assert pruefe_meldung(m, HEUTE)[0]
    m = gueltig()
    del m["klassen"][0]["tage"][0]["stunden"][0]["fach"]
    assert pruefe_meldung(m, HEUTE)[0]


def test_stufe_darf_null_sein():
    m = gueltig()
    m["klassen"][0]["stufe"] = None
    assert pruefe_meldung(m, HEUTE) == ([], [])


def test_vp_ohne_klassenverzeichnis():
    m = gueltig("vp")
    del m["klassenverzeichnis"]
    assert pruefe_meldung(m, HEUTE)[0]


def test_vp_mit_stattgefunden_oder_fachfremd():
    m = gueltig("vp")
    m["klassen"][0]["tage"][0]["stunden"][0]["status"] = "stattgefunden"
    assert pruefe_meldung(m, HEUTE)[0]
    m = gueltig("vp")
    m["klassen"][0]["tage"][0]["stunden"][0].update(status="ausfall_vertretung", fachfremd=False)
    assert pruefe_meldung(m, HEUTE)[0]


def test_fachfremd_nur_bei_vertretung_und_bool():
    m = gueltig()
    m["klassen"][0]["tage"][0]["stunden"][1]["fachfremd"] = True
    assert pruefe_meldung(m, HEUTE)[0]
    m = gueltig()
    m["klassen"][0]["tage"][0]["stunden"][2]["fachfremd"] = "ja"
    assert pruefe_meldung(m, HEUTE)[0]


def test_tag_in_zukunft_und_zu_alt_werden_abgelehnt():
    m = gueltig()
    m["klassen"][0]["tage"][0]["datum"] = "2026-12-12"
    m["klassen"][0]["tage"][1]["datum"] = (HEUTE - timedelta(days=15)).isoformat()
    fehler, abgelehnt = pruefe_meldung(m, HEUTE)
    assert fehler == []
    assert [a["grund"] for a in abgelehnt] == ["Zukunft", "älter als 14 Tage"]
    assert abgelehnt[0]["klasse"] == "07d"


def test_genau_14_tage_erlaubt():
    m = gueltig()
    m["klassen"][0]["tage"][1]["datum"] = (HEUTE - timedelta(days=14)).isoformat()
    assert pruefe_meldung(m, HEUTE) == ([], [])


def test_vp_leerer_alter_tag_erlaubt():
    m = gueltig("vp")
    m["klassen"][0]["tage"][1]["datum"] = "2026-09-01"
    assert pruefe_meldung(m, HEUTE) == ([], [])
    m["klassen"][0]["tage"][0]["datum"] = "2026-09-02"
    assert pruefe_meldung(m, HEUTE)[1][0]["grund"] == "älter als 14 Tage"


def test_datum_ungueltig_und_falsches_schuljahr():
    m = gueltig()
    m["klassen"][0]["tage"][0]["datum"] = "2026-13-01"
    assert pruefe_meldung(m, HEUTE)[1][0]["grund"] == "datum ungültig"
    m = gueltig()
    m["klassen"][0]["schuljahr"] = "2025/26"
    assert {a["grund"] for a in pruefe_meldung(m, HEUTE)[1]} == {"falsches Schuljahr"}


def test_schuljahr_grenze():
    assert schuljahr(date(2026, 7, 31)) == "2025/26"
    assert schuljahr(date(2026, 8, 1)) == "2026/27"


def test_kein_dict_oder_zu_viele_klassen():
    assert pruefe_meldung([], HEUTE)[0]
    m = gueltig()
    m["klassen"] = [copy.deepcopy(m["klassen"][0]) for _ in range(201)]
    assert pruefe_meldung(m, HEUTE)[0]


def test_zu_viele_tage_oder_stunden():
    m = gueltig()
    m["klassen"][0]["tage"] = [{"datum": "2026-12-10", "stunden": []}] * 32
    assert pruefe_meldung(m, HEUTE)[0]
    m = gueltig()
    m["klassen"][0]["tage"][0]["stunden"] = [{"stunde": 1, "fach": "englisch", "status": "ausfall"}] * 41
    assert pruefe_meldung(m, HEUTE)[0]
