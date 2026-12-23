import calendar
import re
import time
from datetime import date

from flask import Blueprint, abort, current_app, jsonify, render_template, request

from . import auswertung as aw
from . import darstellung as ds
from .db import get_db

bp = Blueprint("public", __name__)


@bp.app_context_processor
def _statisch():
    """Im statischen Export (#3) führen Links auf Pfade statt auf Abfrage-Parameter."""
    from . import statisch
    if not request.environ.get("tracker.statisch"):
        return {"statisch": False}
    return {"statisch": True, "s_link": statisch.link, "s_json": statisch.json_link,
            "s_aktuell": statisch.laufendes_halbjahr(date.today())}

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
    return gruppe in aw.GRUPPEN


MONATSNAMEN = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
               "Oktober", "November", "Dezember")


def _argumente() -> dict:
    """Leere Formularfelder ignorieren; ?zeitraum= (JJJJ-MM oder JJJJ-1|2) auf monat/halbjahr abbilden."""
    args = {k: v for k, v in request.args.items() if v != ""}
    z = args.pop("zeitraum", None)
    if z is not None:
        if "monat" in args or "halbjahr" in args:
            raise ValueError("zeitraum")
        if _MONAT.fullmatch(z):
            args["monat"] = z
        elif _HALBJAHR.fullmatch(z):
            args["halbjahr"] = z
        else:
            raise ValueError("zeitraum")
    return args


def zeitraeume(heute: date) -> list[tuple[str, str]]:
    """Auswahl: Halbjahre und Monate des laufenden und des vorigen Schuljahres, neueste zuerst."""
    beginn = heute.year if heute.month >= 8 else heute.year - 1
    out = []
    for j in (beginn, beginn - 1):
        hj = [(f"{j}-2", f"2. Halbjahr {j}/{(j + 1) % 100:02d}"), (f"{j}-1", f"1. Halbjahr {j}/{(j + 1) % 100:02d}")]
        monate = []
        for i in range(12):
            jahr, mon = (j, 8 + i) if i < 5 else (j + 1, i - 4)
            if date(jahr, mon, 1) <= heute:
                monate.append((f"{jahr}-{mon:02d}", f"{MONATSNAMEN[mon - 1]} {jahr}"))
        if j == beginn and heute < date(j + 1, 2, 1):
            hj = hj[1:]
        out += hj + monate[::-1]
    return out


def _schulauswahl() -> list[tuple[str, str]]:
    return [(f"{r[0]}/{r[1]}", r[2]) for r in get_db().execute(
        "select distinct s.bundesland, s.kennung, s.name from schule s join instanz i "
        "on i.bundesland = s.bundesland and i.kennung = s.kennung where i.status = 'frei' order by s.name")]


def _abfrage(gruppe: str):
    try:
        args = _argumente()
    except ValueError:
        abort(400)
    vertretung = args.pop("vertretung", "ausfall")
    if vertretung not in ("ausfall", "stattgefunden"):
        abort(400)
    unbekannt = set(args) - set(aw.FILTER) - {"monat", "halbjahr"}
    filter = {k: v for k, v in args.items() if k in aw.FILTER}
    if unbekannt or not erlaubt(gruppe, filter):
        abort(400)
    try:
        if "stufe" in filter:
            filter["stufe"] = int(filter["stufe"])
        von, bis = zeitraum(args, date.today())
    except ValueError:
        abort(400)
    schluessel = (gruppe, von, bis, tuple(sorted(filter.items())), vertretung)
    cache = current_app.extensions.setdefault("auswertung_cache", {})
    treffer = cache.get(schluessel)
    if treffer and treffer[0] > time.monotonic():
        return von, bis, filter, treffer[1]
    zeilen = aw.kennzahlen(get_db(), von, bis, gruppe, filter, vertretung_als_ausfall=vertretung == "ausfall")
    zeilen = aw.oeffentlich(zeilen)
    if len(cache) > 1000:
        cache.clear()
    cache[schluessel] = (time.monotonic() + CACHE_SEKUNDEN, zeilen)
    return von, bis, filter, zeilen


def _schulnamen() -> dict:
    return {f"{r[0]}/{r[1]}": r[2] for r in get_db().execute("select bundesland, kennung, name from schule")}


def _vertretung_als_ausfall() -> bool:
    return request.args.get("vertretung", "ausfall") != "stattgefunden"


def _filter_chips(filter: dict, gewaehlt: dict, namen: dict) -> list[dict]:
    """Gesetzte Filter lesbar, je mit Link, der nur diesen Filter entfernt."""
    from urllib.parse import urlencode
    chips = []
    for k, v in filter.items():
        rest = {a: b for a, b in gewaehlt.items() if a != k}
        text = {"schule": lambda: f"Schule: {namen.get(v, v)}", "stufe": lambda: f"Stufe {v}",
                "kreis": lambda: f"Kreis {v}", "bundesland": lambda: ds.BUNDESLAENDER.get(v, v),
                "schulform": lambda: str(v).capitalize()}[k]()
        chips.append({"text": text, "query": urlencode(rest)})
    return chips


@bp.get("/")
def index():
    von, bis, _f, zeilen = _abfrage("gesamt")
    *_, monate = _abfrage("monat")
    *_, stufen = _abfrage("stufe")
    va = _vertretung_als_ausfall()
    return render_template("index.html", von=von, bis=bis, zeilen=zeilen, kacheln=ds.kacheln(zeilen, va),
                           monate=ds.balken(monate, "monat", {}, va), stufen=ds.balken(stufen, "stufe", {}, va),
                           teilnehmer=len(aw.teilnehmer(get_db())),
                           zeitraum_text=ds.zeitraum_text(von, bis, date.today()))


@bp.get("/auswertung/<gruppe>")
def auswertung(gruppe):
    von, bis, filter, zeilen = _abfrage(gruppe)
    *_, gesamt = _abfrage("gesamt")
    namen = _schulnamen() if gruppe == "schule" else {}
    gewaehlt = {k: v for k, v in request.args.items() if v != ""}
    for alt in ("monat", "halbjahr"):          # alte Adressen: in die Auswahl „zeitraum“ übernehmen
        if alt in gewaehlt:
            gewaehlt["zeitraum"] = gewaehlt.pop(alt)
    va = _vertretung_als_ausfall()
    auswahl = zeitraeume(date.today())
    return render_template("auswertung.html", gruppe=gruppe, gruppen=GRUPPEN_TEXT, von=von, bis=bis,
                           filter=filter, zeilen=zeilen, namen=namen, gewaehlt=gewaehlt,
                           schulen=_schulauswahl(), zeitraeume=auswahl, stufen=range(5, 14),
                           kacheln=ds.kacheln(gesamt, va), balken=ds.balken(zeilen, gruppe, namen, va),
                           chips=_filter_chips(filter, gewaehlt, dict(_schulauswahl())),
                           zeitraum_text=ds.zeitraum_text(von, bis, date.today()))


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


@bp.route("/bestaetigen/<token>", methods=["GET", "POST"])
def bestaetigen(token):
    """Bestätigungslink aus der Mail. GET zeigt nur einen Knopf (Mail-Scanner rufen Links auf), POST bestätigt."""
    from . import begrenzung, mail
    if not begrenzung.erlaubt(f"bestaetigen:{request.remote_addr}", 20, 3600):
        return render_template("bestaetigen.html", zustand="ungueltig"), 429
    conn = get_db()
    inst = mail.zum_link(conn, token)
    if inst is None:
        return render_template("bestaetigen.html", zustand="ungueltig"), 404
    if request.method == "POST":
        mail.bestaetigen(conn, inst["id"])
        return render_template("bestaetigen.html", zustand="bestaetigt")
    return render_template("bestaetigen.html", zustand="offen")
