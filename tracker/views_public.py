import calendar
import re
import time
from datetime import date

from flask import Blueprint, abort, current_app, jsonify, render_template, request

from . import auswertung as aw
from .db import get_db

bp = Blueprint("public", __name__)

ZUSAMMENFASSEN = ("kreis", "schulform", "fach")
MIT_SCHULE = ("gesamt", "stufe", "monat")
FACH_FILTER = ("bundesland",)
CACHE_SEKUNDEN = 300
_MONAT = re.compile(r"(\d{4})-(\d{2})")
_HALBJAHR = re.compile(r"(\d{4})-([12])")
GRUPPEN_TEXT = {"gesamt": "Gesamt", "bundesland": "Bundesland", "kreis": "Kreis", "schulform": "Schulform",
                "stufe": "Stufe", "fach": "Fach", "monat": "Monat", "schule": "Schule"}


def zeitraum(args, heute: date) -> tuple[date, date]:
    """Öffentlich nur ganze Monate (?monat=JJJJ-MM) oder Halbjahre (?halbjahr=JJJJ-1|2, JJJJ = Beginn des Schuljahres)."""
    if "monat" in args and "halbjahr" in args:
        raise ValueError("monat oder halbjahr")
    if "monat" in args:
        m = _MONAT.fullmatch(args["monat"])
        if not m or not 1 <= int(m[2]) <= 12:
            raise ValueError("monat")
        j, mo = int(m[1]), int(m[2])
        return date(j, mo, 1), date(j, mo, calendar.monthrange(j, mo)[1])
    if "halbjahr" in args:
        m = _HALBJAHR.fullmatch(args["halbjahr"])
        if not m:
            raise ValueError("halbjahr")
        j = int(m[1])
        return (date(j, 8, 1), date(j + 1, 1, 31)) if m[2] == "1" else (date(j + 1, 2, 1), date(j + 1, 7, 31))
    return aw.halbjahr(heute)


def erlaubt(gruppe: str, filter: dict) -> bool:
    if gruppe not in aw.GRUPPEN:
        return False
    if gruppe == "fach" and set(filter) - set(FACH_FILTER):
        return False
    return "schule" not in filter or gruppe in MIT_SCHULE


def _abfrage(gruppe: str):
    unbekannt = set(request.args) - set(aw.FILTER) - {"monat", "halbjahr"}
    filter = {k: v for k, v in request.args.items() if k in aw.FILTER}
    if unbekannt or not erlaubt(gruppe, filter):
        abort(400)
    try:
        if "stufe" in filter:
            filter["stufe"] = int(filter["stufe"])
        von, bis = zeitraum(request.args, date.today())
    except ValueError:
        abort(400)
    schluessel = (gruppe, von, bis, tuple(sorted(filter.items())))
    cache = current_app.extensions.setdefault("auswertung_cache", {})
    treffer = cache.get(schluessel)
    if treffer and treffer[0] > time.monotonic():
        return von, bis, filter, treffer[1]
    zeilen = aw.kennzahlen(get_db(), von, bis, gruppe, filter)
    if gruppe in ZUSAMMENFASSEN:
        zeilen = aw.zusammenfassen(zeilen)
    zeilen = aw.oeffentlich(zeilen)
    if len(cache) > 1000:
        cache.clear()
    cache[schluessel] = (time.monotonic() + CACHE_SEKUNDEN, zeilen)
    return von, bis, filter, zeilen


def _schulnamen() -> dict:
    return {f"{r[0]}/{r[1]}": r[2] for r in get_db().execute("select bundesland, kennung, name from schule")}


@bp.get("/")
def index():
    von, bis, _f, zeilen = _abfrage("gesamt")
    return render_template("index.html", von=von, bis=bis, zeilen=zeilen,
                           teilnehmer=len(aw.teilnehmer(get_db())))


@bp.get("/auswertung/<gruppe>")
def auswertung(gruppe):
    von, bis, filter, zeilen = _abfrage(gruppe)
    namen = _schulnamen() if gruppe == "schule" else {}
    return render_template("auswertung.html", gruppe=gruppe, gruppen=GRUPPEN_TEXT, von=von, bis=bis,
                           filter=filter, zeilen=zeilen, namen=namen)


@bp.get("/api/v2/auswertung/<gruppe>")
def auswertung_json(gruppe):
    von, bis, filter, zeilen = _abfrage(gruppe)
    resp = jsonify({"von": von.isoformat(), "bis": bis.isoformat(), "gruppe": gruppe,
                    "filter": filter, "zeilen": zeilen})
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


@bp.get("/teilnehmer")
def teilnehmer():
    return render_template("teilnehmer.html", schulen=aw.teilnehmer(get_db()))


@bp.get("/methodik")
def methodik():
    return render_template("methodik.html")


@bp.get("/impressum")
def impressum():
    return render_template("rechtstext.html", titel="Impressum", text=current_app.config["IMPRESSUM"])


@bp.get("/datenschutz")
def datenschutz():
    return render_template("rechtstext.html", titel="Datenschutz", text=current_app.config["DATENSCHUTZ"])
