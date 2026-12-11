"""Kennzahlen als reine Daten (dicts). Grundlage für Seiten, JSON und einen späteren statischen Export."""
import sqlite3
from collections import defaultdict
from datetime import date

from .schema import AUSFALL, RANG, schuljahr

GRUPPEN = ("gesamt", "bundesland", "kreis", "schulform", "stufe", "fach", "monat", "schule")
FILTER = ("bundesland", "kreis", "schulform", "stufe", "schule")
ZAEHLER = ("stattgefunden", "ausfall", "ausfall_vertretung", "ausfall_betreuung", "teilweise", "unklar")
MINDESTENS_SCHULEN = 3


def halbjahr(d: date) -> tuple[date, date]:
    if d.month >= 8:
        return date(d.year, 8, 1), date(d.year + 1, 1, 31)
    if d.month == 1:
        return date(d.year - 1, 8, 1), date(d.year, 1, 31)
    return date(d.year, 2, 1), date(d.year, 7, 31)


def gueltige_tage(conn: sqlite3.Connection, von: date, bis: date, nur_frei: bool = True) -> list[sqlite3.Row]:
    """Je Schule, Klasse und Tag genau eine Meldung: höchster Rang, dann zuletzt empfangen."""
    rang = "case t.erfassung " + " ".join(f"when '{e}' then {r}" for e, r in RANG.items()) + " end"
    frei = "and i.status in ('frei', 'geloescht')" if nur_frei else ""
    return conn.execute(f"""
        select * from (
          select t.instanz_id, t.bundesland, t.kennung, t.klasse, t.datum, t.erfassung, t.stufe,
                 s.kreis, s.schulform,
                 row_number() over (partition by t.bundesland, t.kennung, t.klasse, t.datum
                                    order by {rang} desc, t.empfangen_am desc) as nr
          from meldung_tag t join instanz i on i.id = t.instanz_id
          join schule s on s.bundesland = t.bundesland and s.kennung = t.kennung
          where t.datum between ? and ? {frei}
        ) where nr = 1""", (von.isoformat(), bis.isoformat())).fetchall()


def klassenstunden(eintraege) -> dict[int, str]:
    """(stunde, status)-Einträge einer Klasse an einem Tag → ein Status je Stunde."""
    je_stunde: dict[int, list[str]] = defaultdict(list)
    for stunde, status in eintraege:
        je_stunde[stunde].append(status)
    out = {}
    for stunde, st in je_stunde.items():
        if all(s in AUSFALL for s in st):
            out[stunde] = next(k for k in ("ausfall", "ausfall_betreuung", "ausfall_vertretung") if k in st)
        elif any(s in AUSFALL for s in st):
            out[stunde] = "teilweise"
        elif all(s == "stattgefunden" for s in st):
            out[stunde] = "stattgefunden"
        else:
            out[stunde] = "unklar" if all(s == "unklar" for s in st) else "teilweise"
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
    return {"schulen": set(), "klassen_tage": 0, "ausfall_bezug": 0, **{k: 0 for k in ZAEHLER}}


def _abschluss(gruppe, erfassung, a: dict, vorlaeufig: bool) -> dict:
    ausfall_gesamt = a["ausfall"] + a["ausfall_vertretung"] + a["ausfall_betreuung"]
    schulen = len(a["schulen"])
    zeile = {"gruppe": gruppe, "erfassung": erfassung, "schulen": schulen, "_schulen": set(a["schulen"]),
             "klassen_tage": a["klassen_tage"], **{k: a[k] for k in ZAEHLER},
             "ausfall_gesamt": ausfall_gesamt, "ausfall_bezug": a["ausfall_bezug"]}
    return _quoten(zeile, vorlaeufig)


def _quoten(z: dict, vorlaeufig: bool) -> dict:
    if z["erfassung"] == "vp":
        z["soll"], z["quote"] = None, None
        z["vorlaeufig"] = vorlaeufig
    else:
        z["soll"] = sum(z[k] for k in ZAEHLER if k != "unklar")
        z["quote"] = round(z["ausfall_gesamt"] / z["soll"], 4) if z["soll"] else None
        z["vorlaeufig"] = False
    z["je_klasse_tag"] = round(z["ausfall_bezug"] / z["klassen_tage"], 4) if z["klassen_tage"] else None
    return z


def _vp_klassen_tage(conn, von: date, bis: date, nur_frei: bool, gewinner: dict):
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
    anders = {(t["bundesland"], t["kennung"], t["klasse"], t["datum"])
              for t in gewinner.values() if t["erfassung"] != "vp"}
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
               nur_frei: bool = True, heute: date | None = None) -> list[dict]:
    filter = dict(filter or {})
    if gruppe not in GRUPPEN:
        raise ValueError(f"unbekannte Gruppe: {gruppe}")
    if set(filter) - set(FILTER):
        raise ValueError("unbekannter Filter")
    heute = heute or date.today()
    vorlaeufig = bis >= halbjahr(heute)[0]
    tage = [t for t in gueltige_tage(conn, von, bis, nur_frei) if _passt(t, filter)]
    gewinner = {(t["instanz_id"], t["bundesland"], t["kennung"], t["klasse"], t["datum"]): t for t in tage}
    eintraege: dict[tuple, list] = defaultdict(list)
    if gewinner:
        rows = conn.execute("select instanz_id, bundesland, kennung, klasse, datum, stunde, fach, status "
                            "from meldung_stunde where datum between ? and ?",
                            (von.isoformat(), bis.isoformat()))
        for r in rows:
            schluessel = tuple(r)[:5]
            if schluessel in gewinner:
                eintraege[schluessel].append((r["stunde"], r["fach"], r["status"]))
    acc: dict[tuple, dict] = defaultdict(_neu)
    gesamt_je_erfassung: dict[str, int] = defaultdict(int)
    for schluessel, t in gewinner.items():
        e = t["erfassung"]
        im_bezug = e != "vp" or t["stufe"] is None or t["stufe"] <= 10
        if im_bezug and e != "vp":
            gesamt_je_erfassung[e] += 1
        if gruppe == "fach":
            for _stunde, fach, status in eintraege[schluessel]:
                a = acc[(fach, e)]
                a["schulen"].add((t["bundesland"], t["kennung"]))
                a[status] += 1
                if status in AUSFALL and im_bezug:
                    a["ausfall_bezug"] += 1
            continue
        a = acc[(_gruppenwert(t, gruppe), e)]
        a["schulen"].add((t["bundesland"], t["kennung"]))
        if im_bezug and e != "vp":
            a["klassen_tage"] += 1
        for status in klassenstunden((s, st) for s, _f, st in eintraege[schluessel]).values():
            a[status] += 1
            if status in AUSFALL and im_bezug:
                a["ausfall_bezug"] += 1
    for pseudo in _vp_klassen_tage(conn, von, bis, nur_frei, gewinner):
        if not _passt(pseudo, filter):
            continue
        gesamt_je_erfassung["vp"] += 1
        if gruppe != "fach":
            a = acc[(_gruppenwert(pseudo, gruppe), "vp")]
            a["schulen"].add((pseudo["bundesland"], pseudo["kennung"]))
            a["klassen_tage"] += 1
    if gruppe == "fach":
        for (_g, e), a in acc.items():
            a["klassen_tage"] = gesamt_je_erfassung[e]
    zeilen = [_abschluss(g, e, a, vorlaeufig) for (g, e), a in acc.items()]
    return sorted(zeilen, key=lambda z: (str(z["gruppe"]), z["erfassung"]))


def zusammenfassen(zeilen: list[dict], mindestens: int = MINDESTENS_SCHULEN) -> list[dict]:
    """Gruppen mit zu wenigen Schulen je Erfassungsart zu „weitere“ zusammenlegen.

    „weitere“ erscheint nur, wenn es mindestens zwei Gruppen und `mindestens` verschiedene Schulen
    umfasst; sonst fällt der Rest weg (er wäre der Wert einzelner Schulen)."""
    out, rest = [], defaultdict(list)
    for z in zeilen:
        (out if z["schulen"] >= mindestens else rest[z["erfassung"]]).append(z)
    for e, gruppe in rest.items():
        schulen = set().union(*(z["_schulen"] for z in gruppe))
        if len(gruppe) < 2 or len(schulen) < mindestens:
            continue
        summe = {"gruppe": "weitere", "erfassung": e, "schulen": len(schulen), "_schulen": schulen}
        for k in ("klassen_tage", "ausfall_gesamt", "ausfall_bezug", *ZAEHLER):
            summe[k] = sum(z[k] for z in gruppe)
        out.append(_quoten(summe, any(z["vorlaeufig"] for z in gruppe)))
    return out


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
