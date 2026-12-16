from datetime import date

import pytest

from tracker import auswertung as aw
from tracker.instanzen import anmelden, setze_status

from .conftest import SCHULE

VON, BIS, HEUTE = date(2026, 12, 1), date(2026, 12, 31), date(2027, 3, 1)


def schule(conn, kennung="9999", kreis="06999", schulform="gymnasium", frei=True):
    iid, _ = anmelden(conn, {**SCHULE, "kennung": kennung, "kreis": kreis, "schulform": schulform}, "")
    if frei:
        setze_status(conn, iid, "frei")
    return iid


def melde(conn, iid, erfassung, klasse, datum, stunden, empfangen="2026-12-20T10:00:00", stufe=7):
    bl, kennung = conn.execute("select bundesland, kennung from instanz where id=?", (iid,)).fetchone()
    with conn:
        conn.execute("insert into meldung_tag values (?,?,?,?,?,?,?,?)",
                     (iid, bl, kennung, klasse, datum, erfassung, stufe, empfangen))
        conn.executemany("insert into meldung_stunde values (?,?,?,?,?,?,?,?,?)",
                         [(iid, bl, kennung, klasse, datum, s, f, st, None) for s, f, st in stunden])


def eine(zeilen, erfassung):
    z = [r for r in zeilen if r["erfassung"] == erfassung]
    assert len(z) == 1
    return z[0]


def test_meldungen_werden_zusammengefuehrt_hoechster_rang_bestimmt_erfassung(conn):
    p, v = schule(conn), schule(conn)
    melde(conn, v, "vp", "07d", "2026-12-10", [(2, "englisch", "ausfall")])
    melde(conn, p, "plan", "07d", "2026-12-10", [(1, "englisch", "ausfall"), (2, "latein", "stattgefunden")])
    zeilen = aw.kennzahlen(conn, VON, BIS, heute=HEUTE)
    assert [r["erfassung"] for r in zeilen] == ["plan"]
    r = zeilen[0]
    assert r["ausfall_gesamt"] == 2 and r["teilweise"] == 1 and r["soll"] == 2 and r["klassen_tage"] == 1


def test_zwei_kinder_verschiedene_kurse_ausfall_zaehlt(conn):
    a, b = schule(conn), schule(conn)
    melde(conn, a, "plan", "07d", "2026-12-10", [(3, "religion", "ausfall")], empfangen="2026-12-20T09:00:00")
    melde(conn, b, "plan", "07d", "2026-12-10", [(3, "religion", "stattgefunden")], empfangen="2026-12-20T10:00:00")
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "plan")
    assert (r["ausfall_gesamt"], r["teilweise"], r["soll"]) == (1, 1, 1)


def test_wartende_instanz_zaehlt_nicht(conn):
    w = schule(conn, frei=False)
    melde(conn, w, "plan", "07d", "2026-12-10", [(1, "englisch", "ausfall")])
    assert aw.kennzahlen(conn, VON, BIS, heute=HEUTE) == []
    assert aw.kennzahlen(conn, VON, BIS, nur_frei=False, heute=HEUTE)[0]["ausfall"] == 1


def test_zeitraum_wird_beachtet(conn):
    i = schule(conn)
    melde(conn, i, "plan", "07d", "2026-11-30", [(1, "englisch", "ausfall")])
    assert aw.kennzahlen(conn, VON, BIS, heute=HEUTE) == []


def test_quote_plan(conn):
    i = schule(conn)
    melde(conn, i, "plan", "07d", "2026-12-10", [
        (1, "englisch", "stattgefunden"), (2, "englisch", "stattgefunden"), (3, "mathematik", "ausfall"),
        (4, "mathematik", "ausfall_vertretung"), (5, "sport", "stattgefunden"), (6, "sport", "unklar")])
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "plan")
    assert (r["soll"], r["ausfall_gesamt"], r["unklar"], r["quote"]) == (5, 2, 1, 0.4)
    assert (r["ausfall"], r["ausfall_vertretung"], r["stattgefunden"]) == (1, 1, 3)
    assert r["klassen_tage"] == 1 and r["schulen"] == 1 and r["vorlaeufig"] is False
    assert r["je_klasse_tag"] == 2.0


def test_parallelkurse_teilweise_zaehlt_als_ausfall(conn):
    i = schule(conn)
    melde(conn, i, "plan", "07d", "2026-12-10", [
        (3, "religion", "ausfall"), (3, "ethik", "stattgefunden"),
        (4, "religion", "ausfall_vertretung"), (4, "ethik", "ausfall_betreuung")])
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "plan")
    assert r["teilweise"] == 1 and r["ausfall"] == 1 and r["ausfall_betreuung"] == 1
    assert r["ausfall_gesamt"] == 2 and r["soll"] == 2 and r["quote"] == 1.0


def test_klassenstunden_regeln():
    assert aw.klassenstunden([(1, "ausfall"), (1, "ausfall_betreuung")]) == {1: ("ausfall", False)}
    assert aw.klassenstunden([(1, "ausfall_vertretung"), (1, "ausfall_betreuung")]) == {1: ("ausfall_betreuung", False)}
    assert aw.klassenstunden([(1, "ausfall_vertretung"), (1, "stattgefunden")]) == {1: ("ausfall_vertretung", True)}
    assert aw.klassenstunden([(1, "ausfall"), (1, "unklar")]) == {1: ("ausfall", True)}
    assert aw.klassenstunden([(1, "unklar"), (2, "stattgefunden")]) == {1: ("unklar", False), 2: ("stattgefunden", False)}
    assert aw.klassenstunden([(1, "unklar"), (1, "stattgefunden")]) == {1: ("unklar", False)}


def verzeichnis(conn, *namen, kennung="9999", schuljahr="2026/27"):
    from tracker.annahme import stufe_aus_name
    with conn:
        for n in namen:
            conn.execute("insert into klasse values ('DE-HE', ?, ?, ?, ?)", (kennung, schuljahr, n, stufe_aus_name(n)))


def test_vp_bezug_aus_verzeichnis_auch_wenn_klassen_fehlen(conn):
    i = schule(conn)
    verzeichnis(conn, "07a", "07b", "07c", "07d")
    melde(conn, i, "vp", "07a", "2026-12-10", [(1, "englisch", "ausfall"), (2, "englisch", "ausfall"),
                                               (3, "sport", "ausfall_betreuung"), (4, "kunst", "ausfall_vertretung")])
    melde(conn, i, "vp", "07b", "2026-12-11", [])
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "vp")
    assert r["soll"] is None and r["quote"] is None
    assert r["klassen_tage"] == 8 and r["ausfall_gesamt"] == 4 and r["je_klasse_tag"] == 0.5


def test_vp_bezug_ohne_klassentage_anderer_erfassung(conn):
    v, p = schule(conn), schule(conn)
    verzeichnis(conn, "07a", "07b")
    melde(conn, v, "vp", "07a", "2026-12-10", [(1, "englisch", "ausfall")])
    melde(conn, p, "plan", "07b", "2026-12-10", [(1, "englisch", "stattgefunden")])
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "vp")
    assert r["klassen_tage"] == 1


def test_vp_bezug_je_stufe_und_filter(conn):
    i = schule(conn)
    verzeichnis(conn, "05a", "05b", "07a")
    melde(conn, i, "vp", "07a", "2026-12-10", [(1, "englisch", "ausfall")])
    z = {r["gruppe"]: r for r in aw.kennzahlen(conn, VON, BIS, "stufe", heute=HEUTE)}
    assert z[5]["klassen_tage"] == 2 and z[5]["ausfall_gesamt"] == 0 and z[5]["je_klasse_tag"] == 0
    assert z[7]["klassen_tage"] == 1 and z[7]["je_klasse_tag"] == 1.0
    r = eine(aw.kennzahlen(conn, VON, BIS, filter={"stufe": 5}, heute=HEUTE), "vp")
    assert r["klassen_tage"] == 2
    f = {r["gruppe"]: r for r in aw.kennzahlen(conn, VON, BIS, "fach", heute=HEUTE)}
    assert f["englisch"]["klassen_tage"] == 3


def test_vp_oberstufe_nur_absolut(conn):
    i = schule(conn)
    verzeichnis(conn, "07a", "Q1")
    melde(conn, i, "vp", "07a", "2026-12-10", [(1, "englisch", "ausfall")])
    melde(conn, i, "vp", "Q1", "2026-12-10", [(1, "englisch", "ausfall"), (2, "physik", "ausfall")], stufe=12)
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "vp")
    assert r["ausfall_gesamt"] == 3 and r["klassen_tage"] == 1 and r["je_klasse_tag"] == 1.0


def test_vorlaeufig_im_laufenden_halbjahr(conn):
    i = schule(conn)
    melde(conn, i, "vp", "07a", "2026-12-10", [(1, "englisch", "ausfall")])
    assert eine(aw.kennzahlen(conn, VON, BIS, heute=date(2026, 12, 20)), "vp")["vorlaeufig"] is True
    assert eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "vp")["vorlaeufig"] is False


def test_gruppe_fach_zaehlt_je_stunde_und_fach_einmal(conn):
    i, j = schule(conn), schule(conn)
    melde(conn, i, "plan", "07d", "2026-12-10", [
        (3, "religion", "ausfall"), (3, "religion", "stattgefunden"), (3, "ethik", "stattgefunden"),
        (4, "englisch", "ausfall"), (4, "englisch", "ausfall"), (4, "englisch", "ausfall")])
    melde(conn, j, "plan", "07d", "2026-12-10", [(3, "religion", "ausfall")])
    z = {r["gruppe"]: r for r in aw.kennzahlen(conn, VON, BIS, gruppe="fach", heute=HEUTE)}
    assert z["religion"]["ausfall"] == 1 and z["religion"]["soll"] == 1 and z["religion"]["teilweise"] == 1
    assert z["englisch"]["ausfall"] == 1
    assert z["ethik"]["stattgefunden"] == 1 and z["ethik"]["quote"] == 0
    assert z["englisch"]["quote"] == 1.0


def test_gruppen_monat_stufe_schule_und_filter(conn):
    a = schule(conn, "1111", kreis="06611", schulform="realschule")
    b = schule(conn, "2222")
    melde(conn, a, "plan", "05a", "2026-12-10", [(1, "englisch", "ausfall")], stufe=5)
    melde(conn, b, "plan", "07d", "2027-01-11", [(1, "englisch", "ausfall")])
    von, bis = date(2026, 8, 1), date(2027, 1, 31)
    assert {r["gruppe"] for r in aw.kennzahlen(conn, von, bis, "monat", heute=HEUTE)} == {"2026-12", "2027-01"}
    assert {r["gruppe"] for r in aw.kennzahlen(conn, von, bis, "stufe", heute=HEUTE)} == {5, 7}
    assert {r["gruppe"] for r in aw.kennzahlen(conn, von, bis, "schule", heute=HEUTE)} == {"DE-HE/1111", "DE-HE/2222"}
    assert {r["gruppe"] for r in aw.kennzahlen(conn, von, bis, "kreis", heute=HEUTE)} == {"06611", "06999"}
    assert len(aw.kennzahlen(conn, von, bis, filter={"schulform": "realschule"}, heute=HEUTE)) == 1
    assert len(aw.kennzahlen(conn, von, bis, filter={"schule": "DE-HE/2222"}, heute=HEUTE)) == 1
    assert len(aw.kennzahlen(conn, von, bis, filter={"stufe": 5}, heute=HEUTE)) == 1
    assert len(aw.kennzahlen(conn, von, bis, filter={"kreis": "06611"}, heute=HEUTE)) == 1


def test_unbekannte_gruppe_oder_filter():
    with pytest.raises(ValueError):
        aw.kennzahlen(None, VON, BIS, gruppe="klasse")
    with pytest.raises(ValueError):
        aw.kennzahlen(None, VON, BIS, filter={"lehrer": "x"})


def test_teilnehmer_nur_freie(conn):
    i = schule(conn)
    schule(conn, "8888", frei=False)
    melde(conn, i, "vp", "07a", "2026-12-10", [])
    melde(conn, i, "vp", "07b", "2026-12-10", [])
    melde(conn, i, "vp", "07a", "2026-12-11", [])
    t = aw.teilnehmer(conn)
    assert len(t) == 1
    assert t[0]["name"] == "Musterschule" and t[0]["erfassung"] == ["vp"] and t[0]["tage"] == 2
    assert "kontakt" not in t[0]


def test_halbjahr_grenzen():
    assert aw.halbjahr(date(2027, 1, 31)) == (date(2026, 8, 1), date(2027, 1, 31))
    assert aw.halbjahr(date(2027, 2, 1)) == (date(2027, 2, 1), date(2027, 7, 31))
    assert aw.halbjahr(date(2026, 8, 1)) == (date(2026, 8, 1), date(2027, 1, 31))


def test_vertretung_als_stattgefunden(conn):
    i = schule(conn)
    melde(conn, i, "plan", "07d", "2026-12-10", [
        (1, "englisch", "stattgefunden"), (2, "englisch", "stattgefunden"), (3, "mathematik", "ausfall"),
        (4, "mathematik", "ausfall_vertretung"), (5, "sport", "stattgefunden"), (6, "sport", "unklar")])
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE, vertretung_als_ausfall=False), "plan")
    assert (r["soll"], r["ausfall_gesamt"], r["quote"], r["je_klasse_tag"]) == (5, 1, 0.2, 1.0)
    assert r["ausfall_vertretung"] == 1        # Spalte bleibt sichtbar


def test_schultage_und_klassen_je_zeile(conn):
    i = schule(conn)
    verzeichnis(conn, "07a", "07b", "07c", "07d")
    melde(conn, i, "vp", "07a", "2026-12-10", [(1, "englisch", "ausfall")])
    melde(conn, i, "vp", "07b", "2026-12-11", [])
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "vp")
    assert r["klassen_tage"] == 8 and r["schultage"] == 2 and r["klassen"] == 4
    p = schule(conn, "1111")
    melde(conn, p, "plan", "05b", "2026-12-10", [(1, "englisch", "stattgefunden")], stufe=5)
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "plan")
    assert r["klassen_tage"] == 1 and r["schultage"] == 1 and r["klassen"] == 1
    f = {z["gruppe"]: z for z in aw.kennzahlen(conn, VON, BIS, "fach", heute=HEUTE) if z["erfassung"] == "vp"}
    assert f["englisch"]["schultage"] == 2


def test_stufen_numerisch_sortiert(conn):
    i = schule(conn)
    for kl, st in (("10a", 10), ("05a", 5), ("Q1", 12), ("07a", 7)):
        melde(conn, i, "plan", kl, "2026-12-10", [(1, "englisch", "ausfall")], stufe=st)
    melde(conn, i, "plan", "X", "2026-12-10", [(1, "englisch", "ausfall")], stufe=None)
    assert [z["gruppe"] for z in aw.kennzahlen(conn, VON, BIS, "stufe", heute=HEUTE)] == [5, 7, 10, 12, None]


def test_schultage_sind_kalendertage_ueber_schulen(conn):
    a, b = schule(conn), schule(conn, "1111")
    for i in (a, b):
        melde(conn, i, "plan", "07a", "2026-12-10", [(1, "englisch", "ausfall")])
    r = eine(aw.kennzahlen(conn, VON, BIS, heute=HEUTE), "plan")
    assert r["klassen_tage"] == 2 and r["schultage"] == 1 and r["klassen"] == 2
