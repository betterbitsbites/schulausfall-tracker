"""Bestätigung des Kontakts einer Instanz per E-Mail (Issue #8).

Nur aktiv, wenn in config.toml `smtp_host` und `smtp_absender` stehen. Die Adresse dient nur der
Bestätigung und dem Kontakt durch den Betreiber; sie wird nie öffentlich gezeigt und beim Löschen
der Instanz entfernt. Der Link enthält ein Zufallstoken; gespeichert wird nur dessen Hash."""
import hashlib
import logging
import re
import secrets
import smtplib
import sqlite3
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage

log = logging.getLogger(__name__)
GUELTIG = timedelta(days=7)
ABSTAND = timedelta(minutes=10)  # frühestens erneut senden
JE_ADRESSE_TAG = 3      # Bestätigungsmails an dieselbe Adresse je Tag (über alle Instanzen)
INSGESAMT_STUNDE = 30   # Bestätigungsmails insgesamt je Stunde: Missbrauch als Mailschleuder begrenzen
_ADRESSE = re.compile(r"[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[A-Za-z]{2,}")


def ist_adresse(text: str) -> bool:
    return bool(_ADRESSE.fullmatch((text or "").strip()))


def aktiv(cfg) -> bool:
    return bool(cfg.get("SMTP_HOST") and cfg.get("SMTP_ABSENDER"))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _senden(cfg, an: str, betreff: str, text: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["SMTP_ABSENDER"], an, betreff
    msg.set_content(text)
    port = int(cfg.get("SMTP_PORT") or 587)
    if cfg.get("SMTP_TLS") == "ssl":
        s = smtplib.SMTP_SSL(cfg["SMTP_HOST"], port, timeout=20, context=ssl.create_default_context())
    else:
        s = smtplib.SMTP(cfg["SMTP_HOST"], port, timeout=20)
        if cfg.get("SMTP_TLS", "starttls") == "starttls":
            s.starttls(context=ssl.create_default_context())
    with s:
        if cfg.get("SMTP_BENUTZER"):
            s.login(cfg["SMTP_BENUTZER"], cfg.get("SMTP_PASSWORT", ""))
        s.send_message(msg)


class NichtGesendet(Exception):
    pass


def bestaetigung_senden(conn: sqlite3.Connection, cfg, inst: sqlite3.Row, basis: str) -> None:
    """Link an den Kontakt der Instanz senden; NichtGesendet mit Grund, wenn das nicht geht."""
    if not aktiv(cfg):
        raise NichtGesendet("kein Mailversand eingerichtet")
    if not ist_adresse(inst["kontakt"]):
        raise NichtGesendet("Kontakt ist keine E-Mail-Adresse")
    if inst["kontakt_bestaetigt"]:
        raise NichtGesendet("schon bestätigt")
    jetzt = datetime.now()
    if inst["bestaetigung_gesendet"] and datetime.fromisoformat(inst["bestaetigung_gesendet"]) > jetzt - ABSTAND:
        raise NichtGesendet("gerade erst gesendet")
    from . import begrenzung
    adresse = inst["kontakt"].strip().lower()
    if not begrenzung.erlaubt(f"mail:{_hash(adresse)}", JE_ADRESSE_TAG, 24 * 3600) or \
            not begrenzung.erlaubt("mail:alle", INSGESAMT_STUNDE, 3600):
        raise NichtGesendet("zu viele Bestätigungsmails, später erneut versuchen")
    token = secrets.token_urlsafe(24)
    link = f"{basis.rstrip('/')}/bestaetigen/{token}"
    text = (f"Guten Tag,\n\nmit dieser Adresse wurde eine Schulausfall-Instanz beim Schulausfall-Tracker angemeldet "
            f"(Schule {inst['bundesland']}/{inst['kennung']}).\n\nBitte bestätigen Sie die Adresse bis "
            f"{(jetzt + GUELTIG):%d.%m.%Y}:\n{link}\n\nDie Adresse wird nur für diese Bestätigung und für Rückfragen "
            "des Betreibers verwendet, nie veröffentlicht und beim Abmelden der Instanz gelöscht.\n"
            "Wenn Sie nichts angemeldet haben, ignorieren Sie diese Mail.\n")
    try:
        _senden(cfg, inst["kontakt"].strip(), "Schulausfall-Tracker: Adresse bestätigen", text)
    except (OSError, smtplib.SMTPException) as e:
        log.warning("Bestätigungsmail für %s: %s", inst["id"][:8], type(e).__name__)
        raise NichtGesendet("Versand fehlgeschlagen") from e
    with conn:
        conn.execute("update instanz set bestaetigung_hash=?, bestaetigung_bis=?, bestaetigung_gesendet=? where id=?",
                     (_hash(token), (jetzt + GUELTIG).isoformat(timespec="seconds"),
                      jetzt.isoformat(timespec="seconds"), inst["id"]))


def zum_link(conn: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    if not token or len(token) > 100:
        return None
    i = conn.execute("select * from instanz where bestaetigung_hash=? and status<>'geloescht'", (_hash(token),)).fetchone()
    if i is None or datetime.fromisoformat(i["bestaetigung_bis"]) < datetime.now():
        return None
    return i


def bestaetigen(conn: sqlite3.Connection, iid: str) -> None:
    with conn:
        conn.execute("update instanz set kontakt_bestaetigt=?, bestaetigung_hash=null, bestaetigung_bis=null where id=?",
                     (datetime.now().isoformat(timespec="seconds"), iid))
