"""Prüfung einer Meldung gegen Meldeformat v2 (docs/meldeformat-v2.md)."""
import re
from datetime import date, timedelta

STATUS = ("stattgefunden", "ausfall", "ausfall_vertretung", "ausfall_betreuung", "unklar")
AUSFALL = ("ausfall", "ausfall_vertretung", "ausfall_betreuung")
ERFASSUNG = ("plan", "vp", "manuell")
RANG = {"plan": 3, "manuell": 2, "vp": 1}
FAECHER = (
    "deutsch", "englisch", "franzoesisch", "latein", "spanisch", "weitere_sprache", "mathematik",
    "physik", "chemie", "biologie", "nawi", "informatik", "geschichte", "erdkunde",
    "politik_wirtschaft", "religion", "ethik", "kunst", "musik", "darstellendes_spiel", "sport",
    "wahlpflicht", "klassenlehrerstunde", "foerderung", "ag", "sonstiges")
SCHULFORMEN = ("grundschule", "hauptschule", "realschule", "gymnasium", "gesamtschule",
               "oberschule", "foerderschule", "berufliche_schule", "sonstige")
BUNDESLAENDER = ("DE-BW", "DE-BY", "DE-BE", "DE-BB", "DE-HB", "DE-HH", "DE-HE", "DE-MV",
                 "DE-NI", "DE-NW", "DE-RP", "DE-SL", "DE-SN", "DE-ST", "DE-SH", "DE-TH")

MAX_KLASSEN, MAX_TAGE, MAX_STUNDEN, MAX_RUECKWIRKEND = 200, 31, 40, 14

_WURZEL = {"schema", "instanz", "erfassung", "schule", "klassen", "klassenverzeichnis"}
_SCHULE = {"kennung", "name", "bundesland", "kreis", "schulform"}
_KLASSE = {"name", "stufe", "schuljahr", "tage"}
_TAG = {"datum", "stunden"}
_STUNDE = {"stunde", "fach", "status", "fachfremd"}
_VERZEICHNIS = {"schuljahr", "klassen"}

_KENNUNG = re.compile(r"[A-Za-z0-9]{1,20}")
_KREIS = re.compile(r"[0-9]{5}")
_KLASSENNAME = re.compile(r"[A-Za-z0-9/ ._-]{1,10}")
_SCHULJAHR = re.compile(r"[0-9]{4}/[0-9]{2}")
_DATUM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def schuljahr(d: date) -> str:
    beginn = d.year if d.month >= 8 else d.year - 1
    return f"{beginn}/{(beginn + 1) % 100:02d}"


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _str(v, muster: re.Pattern | None = None, maxlen: int = 120) -> bool:
    if not isinstance(v, str) or not v or len(v) > maxlen:
        return False
    return muster is None or muster.fullmatch(v) is not None


def _felder(obj, erlaubt: set, pflicht: set, pfad: str, fehler: list) -> bool:
    if not isinstance(obj, dict):
        fehler.append(f"{pfad}: Objekt erwartet")
        return False
    for k in obj:
        if k not in erlaubt:
            fehler.append(f"unbekanntes Feld: {pfad}.{k}")
    for k in sorted(pflicht - obj.keys()):
        fehler.append(f"fehlt: {pfad}.{k}")
    return True


def pruefe_schule(s) -> list[str]:
    fehler: list[str] = []
    if not _felder(s, _SCHULE, _SCHULE, "schule", fehler):
        return fehler
    if "kennung" in s and not _str(s["kennung"], _KENNUNG):
        fehler.append("schule.kennung ungültig")
    if "name" in s and not _str(s["name"]):
        fehler.append("schule.name ungültig")
    if "bundesland" in s and s["bundesland"] not in BUNDESLAENDER:
        fehler.append("schule.bundesland ungültig")
    if "kreis" in s and not _str(s["kreis"], _KREIS):
        fehler.append("schule.kreis ungültig")
    if "schulform" in s and s["schulform"] not in SCHULFORMEN:
        fehler.append("schule.schulform ungültig")
    return fehler


def _pruefe_stunde(st, pfad: str, erfassung: str, fehler: list) -> None:
    if not _felder(st, _STUNDE, {"stunde", "fach", "status"}, pfad, fehler):
        return
    if "stunde" in st and not (_int(st["stunde"]) and 1 <= st["stunde"] <= 12):
        fehler.append(f"{pfad}.stunde ungültig")
    if "fach" in st and st["fach"] not in FAECHER:
        fehler.append(f"{pfad}.fach ungültig")
    status = st.get("status")
    if "status" in st and status not in STATUS:
        fehler.append(f"{pfad}.status ungültig")
    if erfassung == "vp" and status == "stattgefunden":
        fehler.append(f"{pfad}: stattgefunden bei vp nicht erlaubt")
    if "fachfremd" in st:
        if not isinstance(st["fachfremd"], bool):
            fehler.append(f"{pfad}.fachfremd muss true/false sein")
        elif erfassung == "vp" or status != "ausfall_vertretung":
            fehler.append(f"{pfad}.fachfremd nur bei ausfall_vertretung und nicht bei vp")


def _tag_grund(datum, stunden_leer: bool, klasse_sj, erfassung: str, heute: date) -> str | None:
    try:
        d = date.fromisoformat(datum) if _DATUM.fullmatch(datum) else None
    except ValueError:
        d = None
    if d is None:
        return "datum ungültig"
    if d > heute:
        return "Zukunft"
    if d < heute - timedelta(days=MAX_RUECKWIRKEND) and not (erfassung == "vp" and stunden_leer):
        return "älter als 14 Tage"
    if klasse_sj != schuljahr(d):
        return "falsches Schuljahr"
    return None


def pruefe_meldung(m, heute: date) -> tuple[list[str], list[dict]]:
    """Liefert (harte Fehler, abgelehnte Tage). Harte Fehler: ganze Meldung abweisen."""
    fehler: list[str] = []
    abgelehnt: list[dict] = []
    if not _felder(m, _WURZEL, {"schema", "instanz", "erfassung", "schule", "klassen"}, "meldung", fehler):
        return fehler, abgelehnt
    if m.get("schema") != 2 or isinstance(m.get("schema"), bool):
        fehler.append("schema muss 2 sein")
    if "instanz" in m and not _str(m["instanz"], maxlen=64):
        fehler.append("instanz ungültig")
    erfassung = m.get("erfassung")
    if "erfassung" in m and erfassung not in ERFASSUNG:
        fehler.append("erfassung ungültig")
    if "schule" in m:
        fehler += pruefe_schule(m["schule"])
    if erfassung == "vp":
        kv = m.get("klassenverzeichnis")
        if kv is None:
            fehler.append("klassenverzeichnis fehlt (Pflicht bei vp)")
        elif _felder(kv, _VERZEICHNIS, _VERZEICHNIS, "klassenverzeichnis", fehler):
            if "schuljahr" in kv and not _str(kv["schuljahr"], _SCHULJAHR):
                fehler.append("klassenverzeichnis.schuljahr ungültig")
            namen = kv.get("klassen")
            if not isinstance(namen, list) or len(namen) > MAX_KLASSEN or not all(
                    _str(n, _KLASSENNAME) for n in namen):
                fehler.append("klassenverzeichnis.klassen ungültig")
    elif "klassenverzeichnis" in m:
        fehler.append("klassenverzeichnis nur bei vp")
    klassen = m.get("klassen")
    if "klassen" in m and (not isinstance(klassen, list) or len(klassen) > MAX_KLASSEN):
        fehler.append(f"klassen: Liste mit höchstens {MAX_KLASSEN} Einträgen erwartet")
        return fehler, abgelehnt
    for i, k in enumerate(klassen or []):
        pk = f"klassen[{i}]"
        if not _felder(k, _KLASSE, _KLASSE, pk, fehler):
            continue
        if "name" in k and not _str(k["name"], _KLASSENNAME):
            fehler.append(f"{pk}.name ungültig")
        if "stufe" in k and k["stufe"] is not None and not (_int(k["stufe"]) and 1 <= k["stufe"] <= 13):
            fehler.append(f"{pk}.stufe ungültig")
        if "schuljahr" in k and not _str(k["schuljahr"], _SCHULJAHR):
            fehler.append(f"{pk}.schuljahr ungültig")
        tage = k.get("tage")
        if not isinstance(tage, list) or len(tage) > MAX_TAGE:
            fehler.append(f"{pk}.tage: Liste mit höchstens {MAX_TAGE} Einträgen erwartet")
            continue
        for j, t in enumerate(tage):
            pt = f"{pk}.tage[{j}]"
            if not _felder(t, _TAG, _TAG, pt, fehler):
                continue
            if "datum" in t and not isinstance(t["datum"], str):
                fehler.append(f"{pt}.datum: Text erwartet")
                continue
            stunden = t.get("stunden")
            if not isinstance(stunden, list) or len(stunden) > MAX_STUNDEN:
                fehler.append(f"{pt}.stunden: Liste mit höchstens {MAX_STUNDEN} Einträgen erwartet")
                continue
            for n, st in enumerate(stunden):
                _pruefe_stunde(st, f"{pt}.stunden[{n}]", erfassung, fehler)
            grund = _tag_grund(t.get("datum"), not stunden, k.get("schuljahr"), erfassung, heute)
            if grund:
                abgelehnt.append({"klasse": k.get("name"), "datum": t.get("datum"), "grund": grund})
    return fehler, abgelehnt
