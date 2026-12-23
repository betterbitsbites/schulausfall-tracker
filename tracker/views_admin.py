import ipaddress
import sqlite3
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlparse

from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash

from . import begrenzung, instanzen
from .db import get_db

bp = Blueprint("admin", __name__, url_prefix="/admin")
STATUS = ("wartend", "frei", "gesperrt")  # "geloescht" nur über Löschen


def gleiche_herkunft() -> bool:
    """Browser-POSTs von fremden Seiten abweisen (Origin/Referer muss zum eigenen Host passen)."""
    quelle = request.headers.get("Origin") or request.headers.get("Referer")
    return not quelle or urlparse(quelle).netloc == request.host


def _im_netz(adresse: str | None, netze: list[str]) -> bool:
    if not netze:
        return True
    try:
        ip = ipaddress.ip_address(adresse or "")
    except ValueError:
        return False
    return any(ip in ipaddress.ip_network(n, strict=False) for n in netze)


@bp.app_context_processor
def _menue():
    netze = current_app.config["ADMIN_NETZE"]
    return {"admin_menue": bool(netze) and _im_netz(request.remote_addr, netze)}


@bp.before_request
def _vorher():
    if not _im_netz(request.remote_addr, current_app.config["ADMIN_NETZE"]):
        abort(404)
    if request.method == "POST" and not gleiche_herkunft():
        abort(403)


SITZUNG_MAX = timedelta(hours=8)  # spätestens dann neu anmelden, auch bei laufender Nutzung


def admin_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        seit = session.get("seit")
        try:
            abgelaufen = seit is None or datetime.now(timezone.utc) - datetime.fromisoformat(seit) > SITZUNG_MAX
        except (TypeError, ValueError):
            abgelaufen = True
        if not session.get("admin") or abgelaufen:
            session.clear()
            return redirect(url_for("admin.login"))
        return f(*a, **kw)
    return wrapper


def _passwort_hash() -> str | None:
    row = get_db().execute("select value from setting where key='admin_passwort_hash'").fetchone()
    return row[0] if row else None


@bp.route("/login", methods=["GET", "POST"])
def login():
    pw_hash = _passwort_hash()
    if request.method == "GET":
        return render_template("admin_login.html", ohne_passwort=pw_hash is None)
    if not begrenzung.erlaubt(f"login:{request.remote_addr}", 10, 900):
        return render_template("admin_login.html", fehler="Zu viele Versuche, bitte später erneut."), 429
    if pw_hash is None or not check_password_hash(pw_hash, request.form.get("passwort", "")):
        return render_template("admin_login.html", ohne_passwort=pw_hash is None, fehler="Falsches Passwort."), 403
    session.clear()
    session.permanent = True  # Cookie läuft nach PERMANENT_SESSION_LIFETIME ohne Nutzung ab
    session["admin"] = True
    session["seit"] = datetime.now(timezone.utc).isoformat()
    return redirect(url_for("admin.uebersicht"))


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("admin.login"))


@bp.get("")
@admin_required
def uebersicht():
    conn = get_db()
    liste = conn.execute("""
        select i.*, s.name, (select count(distinct datum) from meldung_tag t where t.instanz_id = i.id) as tage
        from instanz i left join schule s on s.bundesland = i.bundesland and s.kennung = i.kennung
        order by case i.status when 'wartend' then 0 when 'frei' then 1 else 2 end, i.angemeldet_am""").fetchall()
    alle = request.args.get("widersprueche") == "alle"
    widersprueche = conn.execute(f"""
        select w.*, s.name from widerspruch w
        left join schule s on s.bundesland = w.bundesland and s.kennung = w.kennung
        {'' if alle else 'where w.erledigt_am is null'}
        order by w.erkannt_am desc limit 200""").fetchall()
    erledigt = conn.execute("select count(*) from widerspruch where erledigt_am is not null").fetchone()[0]
    from .zugang import geteilt
    from . import mail
    return render_template("admin.html", instanzen=liste, widersprueche=widersprueche, status=STATUS,
                           mail_aktiv=mail.aktiv(current_app.config), alle_widersprueche=alle,
                           erledigte_widersprueche=erledigt,
                           geteilt=geteilt(conn))


def _instanz_oder_404(iid: str):
    inst = get_db().execute("select * from instanz where id=?", (iid,)).fetchone()
    if not inst:
        abort(404)
    return inst


@bp.post("/instanz/<iid>/status")
@admin_required
def status(iid):
    _instanz_oder_404(iid)
    neu = request.form.get("status")
    if neu not in STATUS:
        abort(400)
    if neu == "frei" and current_app.config["NUR_BESTAETIGTE"] and not _instanz_oder_404(iid)["kontakt_bestaetigt"]:
        flash("Freigabe nur mit bestätigter E-Mail-Adresse (nur_bestaetigte in config.toml).")
        return redirect(url_for("admin.uebersicht"))
    instanzen.setze_status(get_db(), iid, neu)
    return redirect(url_for("admin.uebersicht"))


@bp.post("/widerspruch/erledigt")
@admin_required
def widerspruch_erledigt():
    """Einen (id) oder alle offenen Widersprüche als erledigt markieren; rueckgaengig=1 öffnet wieder."""
    conn = get_db()
    jetzt = datetime.now().isoformat(timespec="seconds")
    wid = request.form.get("id", "")
    with conn:
        if request.form.get("rueckgaengig") and wid.isdigit():
            conn.execute("update widerspruch set erledigt_am=null where id=?", (int(wid),))
        elif wid.isdigit():
            conn.execute("update widerspruch set erledigt_am=? where id=? and erledigt_am is null", (jetzt, int(wid)))
        elif wid == "alle":
            conn.execute("update widerspruch set erledigt_am=? where erledigt_am is null", (jetzt,))
        else:
            abort(400)
    return redirect(url_for("admin.uebersicht", **({"widersprueche": "alle"} if request.form.get("alle") else {})))


@bp.post("/instanz/<iid>/bestaetigung")
@admin_required
def bestaetigung(iid):
    from . import mail
    inst = _instanz_oder_404(iid)
    try:
        mail.bestaetigung_senden(get_db(), current_app.config, inst, current_app.config["BASIS_URL"] or request.host_url)
        flash("Bestätigungsmail gesendet.")
    except mail.NichtGesendet as e:
        flash(f"Nicht gesendet: {e}.")
    return redirect(url_for("admin.uebersicht"))


@bp.post("/instanz/<iid>/loeschen")
@admin_required
def loeschen(iid):
    _instanz_oder_404(iid)
    daten = request.form.get("daten")
    if daten not in ("behalten", "loeschen"):
        abort(400)
    instanzen.loeschen(get_db(), iid, daten_behalten=daten == "behalten")
    return redirect(url_for("admin.uebersicht"))


@bp.get("/backup")
@admin_required
def backup():
    ziel = sqlite3.connect(":memory:")
    get_db().backup(ziel)
    daten = ziel.serialize()
    ziel.close()
    return Response(daten, mimetype="application/vnd.sqlite3", headers={
        "Content-Disposition": f"attachment; filename=tracker-{date.today().isoformat()}.db",
        "Cache-Control": "no-store"})
