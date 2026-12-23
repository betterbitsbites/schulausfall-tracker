from datetime import date, datetime, timedelta
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request

from . import annahme, begrenzung, instanzen, mail, zugang
from .db import get_db
from .schema import pruefe_meldung, pruefe_schule

bp = Blueprint("api", __name__, url_prefix="/api/v2")
MELDUNGEN_JE_STUNDE = 120
PROTOKOLL_TAGE = 90


@bp.after_request
def _nachher(resp):
    resp.headers["Cache-Control"] = "no-store"
    inst = g.get("instanz")
    if inst is None:
        return resp
    jetzt = datetime.now()
    conn = get_db()
    with conn:
        conn.execute("insert into protokoll(zeit, instanz_id, pfad, code, bytes) values (?,?,?,?,?)",
                     (jetzt.isoformat(timespec="seconds"), inst["id"], request.path, resp.status_code,
                      request.content_length or 0))
        conn.execute("delete from protokoll where zeit < ?",
                     ((jetzt - timedelta(days=PROTOKOLL_TAGE)).isoformat(timespec="seconds"),))
    return resp


def _fehler(code: int, fehler):
    return jsonify({"fehler": fehler}), code


def token_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        kopf = request.headers.get("Authorization", "")
        token = kopf[7:] if kopf.startswith("Bearer ") else ""
        inst = instanzen.zum_token(get_db(), token)
        if inst is None:
            return _fehler(401, "token")
        if inst["status"] in ("gesperrt", "geloescht"):
            return _fehler(403, "gesperrt")
        g.instanz = inst
        return f(*a, **kw)
    return wrapper


@bp.post("/anmeldung")
def anmeldung():
    if not begrenzung.erlaubt(f"anmeldung:{request.remote_addr}", 5, 3600):
        return _fehler(429, "zu viele Anfragen")
    daten = request.get_json(silent=True)
    if not isinstance(daten, dict) or set(daten) - {"schule", "kontakt"}:
        return _fehler(400, ["JSON mit schule und kontakt erwartet"])
    fehler = pruefe_schule(daten.get("schule"))
    kontakt = daten.get("kontakt", "")
    if not isinstance(kontakt, str) or len(kontakt) > 200:
        fehler.append("kontakt: höchstens 200 Zeichen")
    if fehler:
        return _fehler(400, fehler)
    conn = get_db()
    iid, token = instanzen.anmelden(conn, daten["schule"], kontakt)
    mail_gesendet = _bestaetigung(conn, iid)
    return jsonify({"instanz": iid, "token": token, "status": "wartend", "bestaetigung_gesendet": mail_gesendet}), 201


def _bestaetigung(conn, iid) -> bool:
    inst = conn.execute("select * from instanz where id=?", (iid,)).fetchone()
    try:
        mail.bestaetigung_senden(conn, current_app.config, inst, current_app.config["BASIS_URL"] or request.host_url)
        return True
    except mail.NichtGesendet:
        return False


@bp.post("/bestaetigung")
@token_required
def bestaetigung_erneut():
    """Bestätigungsmail erneut an den Kontakt der Instanz senden."""
    inst = g.instanz
    if not begrenzung.erlaubt(f"bestaetigung:{inst['id']}", 5, 24 * 3600):
        return _fehler(429, "zu viele Anfragen")
    try:
        mail.bestaetigung_senden(get_db(), current_app.config, inst, current_app.config["BASIS_URL"] or request.host_url)
    except mail.NichtGesendet as e:
        return _fehler(409, str(e))
    return jsonify({"gesendet": True})


@bp.get("/status")
@token_required
def status():
    i = g.instanz
    return jsonify({"instanz": i["id"], "status": i["status"],
                    "zuletzt_gemeldet_am": i["zuletzt_gemeldet_am"],
                    "kontakt_bestaetigt": bool(i["kontakt_bestaetigt"]),
                    "bestaetigung_moeglich": mail.aktiv(current_app.config) and mail.ist_adresse(i["kontakt"]),
                    "bestaetigung_noetig": current_app.config["NUR_BESTAETIGTE"]})


@bp.post("/meldung")
@token_required
def meldung():
    inst = g.instanz
    if not begrenzung.erlaubt(f"meldung:{inst['id']}", MELDUNGEN_JE_STUNDE, 3600):
        return _fehler(429, "zu viele Anfragen")
    m = request.get_json(silent=True)
    if not isinstance(m, dict):
        return _fehler(400, ["JSON-Objekt erwartet"])
    if m.get("instanz") != inst["id"]:
        return _fehler(403, "instanz")
    s = m.get("schule")
    if not isinstance(s, dict) or (s.get("bundesland"), s.get("kennung")) != (inst["bundesland"], inst["kennung"]):
        return _fehler(403, "schule")
    fehler, abgelehnt = pruefe_meldung(m, date.today())
    conn = get_db()
    if fehler:
        with conn:
            conn.execute("update instanz set fehler=fehler+1 where id=?", (inst["id"],))
        return _fehler(400, fehler)
    n = annahme.speichern(conn, inst, m, abgelehnt, datetime.now())
    return jsonify({"angenommen": n, "abgelehnt": abgelehnt})


@bp.post("/zugang")
@token_required
def zugang_abgleichen():
    """Doppelt genutzte Lanis-Zugänge: {"zugaenge": [sha256-hex, ...]} -> {"doppelt": [...]}"""
    inst = g.instanz
    if inst["status"] != "frei":
        return _fehler(409, "erst nach der Freigabe")
    if not begrenzung.erlaubt(f"zugang:{inst['id']}", 24, 24 * 3600):
        return _fehler(429, "zu viele Anfragen")
    liste = zugang.pruefen(request.get_json(silent=True))
    if liste is None:
        return _fehler(400, [f"JSON {{\"zugaenge\": [...]}} mit höchstens {zugang.MAX_ZUGAENGE} sha256-Werten (hex) erwartet"])
    return jsonify({"doppelt": zugang.abgleichen(get_db(), current_app.config["SECRET_KEY"], inst["id"], liste)})
