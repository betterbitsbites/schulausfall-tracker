"""Meldungen speichern: je Instanz, Klasse und Tag ersetzt eine neue Meldung die alte."""
import re
import sqlite3
from datetime import datetime

from .instanzen import schule_speichern
from .schema import AUSFALL

_OBERSTUFE = {"E1": 11, "E2": 11, "Q1": 12, "Q2": 12, "Q3": 13, "Q4": 13}


def stufe_aus_name(name: str) -> int | None:
    if name[:2].upper() in _OBERSTUFE:
        return _OBERSTUFE[name[:2].upper()]
    m = re.search(r"\d+", name)
    return int(m.group()) if m and 1 <= int(m.group()) <= 13 else None


_STUFE_BUCHSTABE = re.compile(r"0*(\d{1,2})([A-Za-z])")


def klassenname(name: str) -> str:
    """Einheitliche Schreibweise: Stufe zweistellig, Buchstabe klein („9a“, „9A“ → „09a“); andere Namen
    („Q1“, „R7“, „05/1“) unverändert. Gleich wie `klassenname_v2` in schulausfall."""
    name = name.strip()
    m = _STUFE_BUCHSTABE.fullmatch(name)
    return f"{int(m[1]):02d}{m[2].lower()}" if m and 1 <= int(m[1]) <= 13 else name


def vereinheitlichen(meldung: dict, abgelehnt: list[dict]) -> tuple[dict, list[dict]]:
    """Klassennamen vereinheitlichen; dieselbe Klasse unter zwei Schreibweisen wird zusammengeführt."""
    m = dict(meldung)
    if m.get("klassenverzeichnis"):
        kv = m["klassenverzeichnis"]
        m["klassenverzeichnis"] = dict(kv, klassen=list(dict.fromkeys(klassenname(n) for n in kv["klassen"])))
    zusammen: dict[str, dict] = {}
    for k in m["klassen"]:
        name = klassenname(k["name"])
        ziel = zusammen.setdefault(name, dict(k, name=name, tage=[]))
        tage = {t["datum"]: t for t in ziel["tage"]}
        for t in k["tage"]:
            if t["datum"] in tage:
                tage[t["datum"]]["stunden"] = tage[t["datum"]]["stunden"] + t["stunden"]
            else:
                ziel["tage"].append(dict(t, stunden=list(t["stunden"])))
    m["klassen"] = list(zusammen.values())
    return m, [dict(a, klasse=klassenname(a["klasse"])) if isinstance(a.get("klasse"), str) else a
               for a in abgelehnt]


def _klasse_ergaenzen(conn, bl, kennung, sj, name, stufe) -> None:
    conn.execute("insert into klasse(bundesland, kennung, schuljahr, name, stufe) values (?,?,?,?,?) "
                 "on conflict do update set stufe=coalesce(excluded.stufe, klasse.stufe)",
                 (bl, kennung, sj, name, stufe))


def _ausfaelle(conn, iid, bl, kennung, klasse, datum) -> set:
    rows = conn.execute(
        "select stunde, status from meldung_stunde where instanz_id=? and bundesland=? and kennung=? "
        "and klasse=? and datum=? and status in (?,?,?)", (iid, bl, kennung, klasse, datum, *AUSFALL))
    return {tuple(r) for r in rows}


def _widersprueche(conn, iid, bl, kennung, klasse, datum, jetzt) -> None:
    """Nur zwischen vp-Meldungen: sie sehen denselben Plan der ganzen Schule. Meldungen aus dem
    Stundenplan eines Kindes zeigen nur dessen Kurse; Unterschiede sind dort normal."""
    eigene = _ausfaelle(conn, iid, bl, kennung, klasse, datum)
    andere = conn.execute("select instanz_id from meldung_tag where bundesland=? and kennung=? "
                          "and klasse=? and datum=? and instanz_id<>? and erfassung='vp'",
                          (bl, kennung, klasse, datum, iid))
    for (oid,) in andere.fetchall():
        if _ausfaelle(conn, oid, bl, kennung, klasse, datum) == eigene:
            continue
        a, b = sorted((iid, oid))
        schon = conn.execute("select 1 from widerspruch where bundesland=? and kennung=? and klasse=? "
                             "and datum=? and instanz_a=? and instanz_b=?",
                             (bl, kennung, klasse, datum, a, b)).fetchone()
        if not schon:
            conn.execute("insert into widerspruch(bundesland, kennung, klasse, datum, instanz_a, "
                         "instanz_b, erkannt_am) values (?,?,?,?,?,?,?)",
                         (bl, kennung, klasse, datum, a, b, jetzt))


def speichern(conn: sqlite3.Connection, instanz, meldung: dict, abgelehnt: list[dict],
              jetzt: datetime) -> int:
    """Speichert eine geprüfte Meldung; Tage aus `abgelehnt` werden übersprungen."""
    meldung, abgelehnt = vereinheitlichen(meldung, abgelehnt)
    iid, erfassung, s = instanz["id"], meldung["erfassung"], meldung["schule"]
    bl, kennung = s["bundesland"], s["kennung"]
    zeit = jetzt.isoformat(timespec="seconds")
    weg = {(a["klasse"], a["datum"]) for a in abgelehnt}
    angenommen = 0
    with conn:
        schule_speichern(conn, s, aendern=instanz["status"] == "frei")
        kv = meldung.get("klassenverzeichnis")
        if kv:
            for name in kv["klassen"]:
                _klasse_ergaenzen(conn, bl, kennung, kv["schuljahr"], name, stufe_aus_name(name))
        for k in meldung["klassen"]:
            _klasse_ergaenzen(conn, bl, kennung, k["schuljahr"], k["name"], k["stufe"])
            for t in k["tage"]:
                if (k["name"], t["datum"]) in weg:
                    continue
                schluessel = (iid, bl, kennung, k["name"], t["datum"])
                conn.execute("delete from meldung_tag where instanz_id=? and bundesland=? and kennung=? "
                             "and klasse=? and datum=?", schluessel)
                conn.execute("insert into meldung_tag values (?,?,?,?,?,?,?,?)",
                             (*schluessel, erfassung, k["stufe"], zeit))
                conn.executemany(
                    "insert into meldung_stunde values (?,?,?,?,?,?,?,?,?)",
                    [(*schluessel, st["stunde"], st["fach"], st["status"],
                      None if "fachfremd" not in st else int(st["fachfremd"])) for st in t["stunden"]])
                if erfassung == "vp":
                    _widersprueche(conn, iid, bl, kennung, k["name"], t["datum"], zeit)
                angenommen += 1
        conn.execute("update instanz set zuletzt_gemeldet_am=? where id=?", (zeit, iid))
    return angenommen
