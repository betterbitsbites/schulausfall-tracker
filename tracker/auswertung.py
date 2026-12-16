"""Kennzahlen als reine Daten (dicts). Grundlage für Seiten, JSON und einen späteren statischen Export."""
import sqlite3
from collections import defaultdict
from datetime import date

from .schema import AUSFALL, RANG, schuljahr

GRUPPEN = ("gesamt", "bundesland", "kreis", "schulform", "stufe", "fach", "monat", "schule")
FILTER = ("bundesland", "kreis", "schulform", "stufe", "schule")
ZAEHLER = ("stattgefunden", "ausfall", "ausfall_vertretung", "ausfall_betreuung", "teilweise", "unklar")


def halbjahr(d: date) -> tuple[date, date]:
    if d.month >= 8:
        return date(d.year, 8, 1), date(d.year + 1, 1, 31)
    if d.month == 1:
        return date(d.year - 1, 8, 1), date(d.year, 1, 31)
    return date(d.year, 2, 1), date(d.year, 7, 31)


def klassentage(conn: sqlite3.Connection, von: date, bis: date, nur_frei: bool = True) -> dict[tuple, dict]:
    """Je Schule, Klasse und Tag ein Eintrag; die Meldungen aller Instanzen werden zusammengeführt.

    Erfassungsart und Stufe kommen von der Meldung mit dem höchsten Rang (plan > manuell > vp)."""
    frei = "and i.status in ('frei', 'geloescht')" if nur_frei else ""
    rows = conn.execute(f"""
        select t.instanz_id, t.bundesland, t.kennung, t.klasse, t.datum, t.erfassung, t.stufe,
               t.empfangen_am, s.kreis, s.schulform
        from meldung_tag t join instanz i on i.id = t.instanz_id
        join schule s on s.bundesland = t.bundesland and s.kennung = t.kennung
        where t.datum between ? and ? {frei}""", (von.isoformat(), bis.isoformat())).fetchall()
    out: dict[tuple, dict] = {}
    for r in sorted(rows, key=lambda r: (RANG[r["erfassung"]], r["empfangen_am"]), reverse=True):
        schluessel = (r["bundesland"], r["kennung"], r["klasse"], r["datum"])
        if schluessel not in out:
            out[schluessel] = {k: r[k] for k in ("bundesland", "kennung", "klasse", "datum", "erfassung",
                                                 "stufe", "kreis", "schulform")}
            out[schluessel]["instanzen"] = set()
        out[schluessel]["instanzen"].add(r["instanz_id"])
    return out


SCHWERE = ("ausfall", "ausfall_betreuung", "ausfall_vertretung")


def klassenstunden(eintraege) -> dict[int, tuple[str, bool]]:
    """(stunde, status)-Einträge einer Klasse an einem Tag → je Stunde (Status, nur teilweise).

    Fällt ein Teil der Stunde aus (ein Kurs, eine Gruppe), gilt sie als ausgefallen; bei mehreren
    Kategorien die schwerste. „nur teilweise“ markiert, dass andere Einträge stattfanden."""
    je_stunde: dict[int, list[str]] = defaultdict(list)
    for stunde, status in eintraege:
        je_stunde[stunde].append(status)
    out = {}
    for stunde, st in je_stunde.items():
        if any(s in AUSFALL for s in st):
            out[stunde] = (next(k for k in SCHWERE if k in st), not all(s in AUSFALL for s in st))
        elif "unklar" in st:
            out[stunde] = ("unklar", False)
        else:
            out[stunde] = ("stattgefunden", False)
    return out


def _gruppenwert(tag, gruppe: str):
    return {"gesamt": "gesamt", "bundesland": tag["bundesland"], "kreis": tag["kreis"],
            "schulform": tag["schulform"], "stufe": tag["stufe"], "monat": tag["datum"][:7],
            "schule": f"{tag['bundesland']}/{tag['kennung']}"}[gruppe]


def _passt(tag, filter: dict) -> bool:
    for k, v in filter.items():
        wert = f"{tag['bundesland']}/{tag['kennung']}" if k == "schule" else tag[k]
        if k == "stufe":
            v = int(v)
        if wert != v:
            return False
    return True


def _neu() -> dict:
    return {"schulen": set(), "tage": set(), "klassen": set(), "klassen_tage": 0, "ausfall_bezug": 0, "bezug_vertretung": 0, **{k: 0 for k in ZAEHLER}}


def _abschluss(gruppe, erfassung, a: dict, vorlaeufig: bool, vertretung_als_ausfall: bool = True) -> dict:
    ausfall_gesamt = a["ausfall"] + a["ausfall_betreuung"] + (a["ausfall_vertretung"] if vertretung_als_ausfall else 0)
    if not vertretung_als_ausfall:  # Vertretung zählt als stattgefunden: Soll bleibt, Ausfall sinkt
        a["ausfall_bezug"] -= a["bezug_vertretung"]
    schulen = len(a["schulen"])
    zeile = {"gruppe": gruppe, "erfassung": erfassung, "schulen": schulen, "_schulen": set(a["schulen"]),
             "klassen_tage": a["klassen_tage"], "schultage": len(a["tage"]), "klassen": len(a["klassen"]),
             **{k: a[k] for k in ZAEHLER},
             "ausfall_gesamt": ausfall_gesamt, "ausfall_bezug": a["ausfall_bezug"]}
    return _quoten(zeile, vorlaeufig)


def _quoten(z: dict, vorlaeufig: bool) -> dict:
    if z["erfassung"] == "vp":
        z["soll"], z["quote"] = None, None
        z["vorlaeufig"] = vorlaeufig
    else:
        z["soll"] = z["stattgefunden"] + z["ausfall"] + z["ausfall_vertretung"] + z["ausfall_betreuung"]
        z["quote"] = round(z["ausfall_gesamt"] / z["soll"], 4) if z["soll"] else None
        z["vorlaeufig"] = False
    z["je_klasse_tag"] = round(z["ausfall_bezug"] / z["klassen_tage"], 4) if z["klassen_tage"] else None
    return z


def _vp_klassen_tage(conn, von: date, bis: date, nur_frei: bool, alle: dict):
    """Bezug für vp: jeder geprüfte Tag einer Schule × jede Klasse ihres Verzeichnisses (bis Stufe 10).

    Ein Tag gilt als geprüft, wenn eine vp-Meldung der Schule für ihn vorliegt. Klassen-Tage, die eine
    andere Erfassungsart gewonnen hat, zählen dort und nicht hier."""
    frei = "and i.status in ('frei', 'geloescht')" if nur_frei else ""
    tage = conn.execute(f"""
        select distinct t.bundesland, t.kennung, t.datum, s.kreis, s.schulform
        from meldung_tag t join instanz i on i.id = t.instanz_id
        join schule s on s.bundesland = t.bundesland and s.kennung = t.kennung
        where t.erfassung = 'vp' and t.datum between ? and ? {frei}""",
                        (von.isoformat(), bis.isoformat())).fetchall()
    anders = {k for k, t in alle.items() if t["erfassung"] != "vp"}
    verzeichnis: dict[tuple, list] = {}
    for tag in tage:
        sj = schuljahr(date.fromisoformat(tag["datum"]))
        schluessel = (tag["bundesland"], tag["kennung"], sj)
        if schluessel not in verzeichnis:
            verzeichnis[schluessel] = conn.execute(
                "select name, stufe from klasse where bundesland=? and kennung=? and schuljahr=? "
                "and (stufe is null or stufe <= 10)", schluessel).fetchall()
        for k in verzeichnis[schluessel]:
            if (tag["bundesland"], tag["kennung"], k["name"], tag["datum"]) in anders:
                continue
            yield {"bundesland": tag["bundesland"], "kennung": tag["kennung"], "klasse": k["name"],
                   "datum": tag["datum"], "stufe": k["stufe"], "kreis": tag["kreis"],
                   "schulform": tag["schulform"]}


def kennzahlen(conn, von: date, bis: date, gruppe: str = "gesamt", filter: dict | None = None,
               nur_frei: bool = True, heute: date | None = None, vertretung_als_ausfall: bool = True) -> list[dict]:
    """Kennzahlen je Gruppe und Erfassungsart. `vertretung_als_ausfall=False`: Vertretung zählt als stattgefunden
    (nur Ausfall gesamt, Quote und je Klasse und Tag ändern sich; die Spalte Vertretung bleibt)."""
    filter = dict(filter or {})
    if gruppe not in GRUPPEN:
        raise ValueError(f"unbekannte Gruppe: {gruppe}")
    if set(filter) - set(FILTER):
        raise ValueError("unbekannter Filter")
    heute = heute or date.today()
    vorlaeufig = bis >= halbjahr(heute)[0]
    alle = klassentage(conn, von, bis, nur_frei)
    tage = {k: t for k, t in alle.items() if _passt(t, filter)}
    instanz_zu_tag = {(i, *k): k for k, t in tage.items() for i in t["instanzen"]}
    eintraege: dict[tuple, list] = defaultdict(list)
    if tage:
        rows = conn.execute("select instanz_id, bundesland, kennung, klasse, datum, stunde, fach, status "
                            "from meldung_stunde where datum between ? and ?",
                            (von.isoformat(), bis.isoformat()))
        for r in rows:
            k = instanz_zu_tag.get(tuple(r)[:5])
            if k is not None:
                eintraege[k].append((r["stunde"], r["fach"], r["status"]))
    acc: dict[tuple, dict] = defaultdict(_neu)
    gesamt_je_erfassung: dict[str, int] = defaultdict(int)
    bezug_je_erfassung: dict[str, dict] = defaultdict(lambda: {"tage": set(), "klassen": set()})

    def bezug(a, t) -> None:
        """Klassen-Tag in den Bezug aufnehmen: zählt Klassen-Tage, Schultage (Kalenderdaten) und Klassen."""
        a["klassen_tage"] += 1
        for ziel in (a, bezug_je_erfassung[t.get("erfassung", "vp")]):
            ziel["tage"].add(t["datum"])
            ziel["klassen"].add((t["bundesland"], t["kennung"], t["klasse"]))

    def zaehle(a, stunden: dict, im_bezug: bool) -> None:
        for status, teilweise in stunden.values():
            a[status] += 1
            a["teilweise"] += teilweise
            if status in AUSFALL and im_bezug:
                a["ausfall_bezug"] += 1
                a["bezug_vertretung"] += status == "ausfall_vertretung"

    for k, t in tage.items():
        e = t["erfassung"]
        im_bezug = e != "vp" or t["stufe"] is None or t["stufe"] <= 10
        if e != "vp":
            gesamt_je_erfassung[e] += 1
            if gruppe == "fach":
                bezug({"klassen_tage": 0, "tage": set(), "klassen": set()}, t)
        if gruppe == "fach":
            je_fach: dict[str, list] = defaultdict(list)
            for stunde, fach, status in eintraege[k]:
                je_fach[fach].append((stunde, status))
            for fach, liste in je_fach.items():
                a = acc[(fach, e)]
                a["schulen"].add((t["bundesland"], t["kennung"]))
                zaehle(a, klassenstunden(liste), im_bezug)
            continue
        a = acc[(_gruppenwert(t, gruppe), e)]
        a["schulen"].add((t["bundesland"], t["kennung"]))
        if e != "vp":
            bezug(a, t)
        zaehle(a, klassenstunden((s, st) for s, _f, st in eintraege[k]), im_bezug)
    for pseudo in _vp_klassen_tage(conn, von, bis, nur_frei, alle):
        if not _passt(pseudo, filter):
            continue
        gesamt_je_erfassung["vp"] += 1
        if gruppe != "fach":
            a = acc[(_gruppenwert(pseudo, gruppe), "vp")]
            a["schulen"].add((pseudo["bundesland"], pseudo["kennung"]))
            bezug(a, pseudo)
        else:
            bezug({"klassen_tage": 0, "tage": set(), "klassen": set()}, pseudo)
    if gruppe == "fach":
        for (_g, e), a in acc.items():
            a["klassen_tage"] = gesamt_je_erfassung[e]
            a["tage"], a["klassen"] = bezug_je_erfassung[e]["tage"], bezug_je_erfassung[e]["klassen"]
    zeilen = [_abschluss(g, e, a, vorlaeufig, vertretung_als_ausfall) for (g, e), a in acc.items()]
    return sorted(zeilen, key=lambda z: (z["gruppe"] is None, _sortwert(z["gruppe"]), z["erfassung"]))


def _sortwert(g) -> tuple:
    """Zahlen (Stufen) numerisch vor Text, Text alphabetisch."""
    return (0, g, "") if isinstance(g, int) else (1, 0, str(g))


def oeffentlich(zeilen: list[dict]) -> list[dict]:
    """Interne Felder (Schulkennungen) entfernen."""
    return [{k: v for k, v in z.items() if not k.startswith("_")} for z in zeilen]


def teilnehmer(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("""
        select s.bundesland, s.kennung, s.name, s.schulform, s.kreis, min(i.angemeldet_am) as seit,
               (select group_concat(distinct t.erfassung) from meldung_tag t
                  join instanz j on j.id = t.instanz_id and j.status = 'frei'
                 where t.bundesland = s.bundesland and t.kennung = s.kennung) as erfassung,
               (select count(distinct t.datum) from meldung_tag t
                  join instanz j on j.id = t.instanz_id and j.status = 'frei'
                 where t.bundesland = s.bundesland and t.kennung = s.kennung) as tage
        from schule s join instanz i on i.bundesland = s.bundesland and i.kennung = s.kennung
        where i.status = 'frei'
        group by s.bundesland, s.kennung order by s.bundesland, s.name""").fetchall()
    return [{"name": r["name"], "schulform": r["schulform"], "kreis": r["kreis"],
             "bundesland": r["bundesland"], "seit": r["seit"][:10],
             "erfassung": sorted((r["erfassung"] or "").split(",")) if r["erfassung"] else [],
             "tage": r["tage"]} for r in rows]
