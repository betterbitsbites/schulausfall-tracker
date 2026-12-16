"""Aufbereitung der Kennzahlen für die Seiten: Kacheln, Balken, Beschriftungen. Reine Funktionen ohne Datenbank."""
from datetime import date

ERFASSUNG = {"vp": "Vertretungsplan", "plan": "Stunden- und Vertretungsplan", "manuell": "von Hand erfasst"}
BUNDESLAENDER = {
    "DE-BW": "Baden-Württemberg", "DE-BY": "Bayern", "DE-BE": "Berlin", "DE-BB": "Brandenburg", "DE-HB": "Bremen",
    "DE-HH": "Hamburg", "DE-HE": "Hessen", "DE-MV": "Mecklenburg-Vorpommern", "DE-NI": "Niedersachsen",
    "DE-NW": "Nordrhein-Westfalen", "DE-RP": "Rheinland-Pfalz", "DE-SL": "Saarland", "DE-SN": "Sachsen",
    "DE-ST": "Sachsen-Anhalt", "DE-SH": "Schleswig-Holstein", "DE-TH": "Thüringen"}
MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember")
KATEGORIEN = (("ausfall", "ohne Ersatz"), ("ausfall_betreuung", "Betreuung"), ("ausfall_vertretung", "Vertretung"))


def zahl(x, stellen: int = 0) -> str:
    """Deutsche Schreibweise: 1.234 und 1,49."""
    if x is None:
        return "–"
    s = f"{x:,.{stellen}f}"
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def gruppenname(gruppe: str, wert, namen: dict) -> str:
    if wert is None:
        return "ohne Stufe" if gruppe == "stufe" else "unbekannt"
    if gruppe == "stufe":
        return f"Stufe {wert}"
    if gruppe == "monat":
        j, m = str(wert).split("-")
        return f"{MONATE[int(m) - 1]} {j}"
    if gruppe == "bundesland":
        return BUNDESLAENDER.get(wert, wert)
    if gruppe == "kreis":
        return f"Kreis {wert}"
    if gruppe == "schulform":
        return str(wert).capitalize()
    if gruppe == "gesamt":
        return "Alle"
    return namen.get(wert, wert)


def anteile(z: dict, vertretung_als_ausfall: bool) -> list[dict]:
    """Anteile der Kategorien am gezählten Ausfall (für gestapelte Balken)."""
    teile = [(k, t, z[k]) for k, t in KATEGORIEN if vertretung_als_ausfall or k != "ausfall_vertretung"]
    summe = sum(n for _k, _t, n in teile)
    return [{"klasse": k, "text": t, "anzahl": n, "anteil": n / summe if summe else 0} for k, t, n in teile]


def kacheln(zeilen: list[dict], vertretung_als_ausfall: bool) -> dict:
    """Summen über alle Erfassungsarten. Klassen-Tage sind je Erfassungsart getrennt, die Summe ist also eindeutig."""
    summe = {k: sum(z[k] for z in zeilen) for k in ("ausfall_gesamt", "klassen_tage", "ausfall", "ausfall_vertretung",
                                                     "ausfall_betreuung", "teilweise", "unklar", "ausfall_bezug")}
    return {**summe, "anteile": anteile(summe, vertretung_als_ausfall),
            "kennzahlen": [kennzahl(z) for z in zeilen]}


def kennzahl(z: dict) -> dict:
    return {"erfassung": ERFASSUNG.get(z["erfassung"], z["erfassung"]), "kurz": z["erfassung"],
            "je_klasse_tag": z["je_klasse_tag"], "quote": z["quote"], "vorlaeufig": z["vorlaeufig"],
            "klassen_tage": z["klassen_tage"], "schultage": z.get("schultage", 0), "klassen": z.get("klassen", 0),
            "ausfall_gesamt": z["ausfall_gesamt"], "ausfall_bezug": z["ausfall_bezug"],
            "ohne_bezug_std": z["ausfall_gesamt"] - z["ausfall_bezug"]}


def balken(zeilen: list[dict], gruppe: str, namen: dict, vertretung_als_ausfall: bool) -> dict:
    """Je Gruppe ein Block mit einem Balken je Erfassungsart; Länge = Ausfallstunden je Klasse und Schultag."""
    hoechst = max((z["je_klasse_tag"] or 0 for z in zeilen), default=0)
    bloecke: dict = {}
    for z in zeilen:
        b = bloecke.setdefault(z["gruppe"], {"name": gruppenname(gruppe, z["gruppe"], namen), "zeilen": []})
        laenge = (z["je_klasse_tag"] or 0) / hoechst * 100 if hoechst else 0
        x, teile = 0.0, []
        for a in anteile(z, vertretung_als_ausfall):
            breite = laenge * a["anteil"]
            teile.append({**a, "x": round(x, 2), "breite": round(breite, 2)})
            x += breite
        b["zeilen"].append({**kennzahl(z), "teile": teile, "ohne_bezug": not z["klassen_tage"]})
    return {"bloecke": list(bloecke.values()),
            "mehrere_arten": len({z["erfassung"] for z in zeilen}) > 1}


def zeitraum_text(von: date, bis: date, heute: date) -> str:
    """Beschriftung aus dem tatsächlich ausgewerteten Zeitraum, nicht aus den Argumenten."""
    from .auswertung import halbjahr
    if (von, bis) == halbjahr(heute):
        return "laufendes Halbjahr"
    if von.day == 1 and von.month == bis.month and von.year == bis.year:
        return f"{MONATE[von.month - 1]} {von.year}"
    if (von.month, von.day, bis.month, bis.day) == (8, 1, 1, 31):
        return f"1. Halbjahr {von.year}/{(von.year + 1) % 100:02d}"
    if (von.month, von.day, bis.month, bis.day) == (2, 1, 7, 31):
        return f"2. Halbjahr {von.year - 1}/{von.year % 100:02d}"
    return f"{von:%d.%m.%Y} – {bis:%d.%m.%Y}"
