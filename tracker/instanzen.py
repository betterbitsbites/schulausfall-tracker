import hashlib
import secrets
import sqlite3
import uuid
from datetime import datetime


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def schule_speichern(conn: sqlite3.Connection, s: dict, aendern: bool) -> None:
    """Neue Schule anlegen; vorhandene Daten nur ändern, wenn `aendern` (freigeschaltete Instanz)."""
    konflikt = ("do update set name=excluded.name, kreis=excluded.kreis, schulform=excluded.schulform"
                if aendern else "do nothing")
    conn.execute(
        "insert into schule(bundesland, kennung, name, kreis, schulform) values (?,?,?,?,?) "
        f"on conflict(bundesland, kennung) {konflikt}",
        (s["bundesland"], s["kennung"], s["name"], s["kreis"], s["schulform"]))


def anmelden(conn: sqlite3.Connection, schule: dict, kontakt: str) -> tuple[str, str]:
    iid, token = str(uuid.uuid4()), secrets.token_urlsafe(32)
    with conn:
        schule_speichern(conn, schule, aendern=False)
        conn.execute(
            "insert into instanz(id, token_hash, status, bundesland, kennung, kontakt, angemeldet_am) "
            "values (?,?,'wartend',?,?,?,?)",
            (iid, token_hash(token), schule["bundesland"], schule["kennung"], kontakt,
             datetime.now().isoformat(timespec="seconds")))
    return iid, token


def zum_token(conn: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    if not token:
        return None
    return conn.execute("select * from instanz where token_hash=?", (token_hash(token),)).fetchone()


def setze_status(conn: sqlite3.Connection, iid: str, status: str) -> None:
    with conn:
        conn.execute("update instanz set status=? where id=?", (status, iid))


def loeschen(conn: sqlite3.Connection, iid: str, daten_behalten: bool) -> None:
    with conn:
        conn.execute("delete from zugang where instanz_id=?", (iid,))
        if daten_behalten:
            conn.execute("update instanz set kontakt='', status='geloescht', token_hash=?, kontakt_bestaetigt=null, "
                         "bestaetigung_hash=null, bestaetigung_bis=null where id=?",
                         (token_hash(secrets.token_urlsafe(32)), iid))
        else:
            conn.execute("delete from widerspruch where instanz_a=? or instanz_b=?", (iid, iid))
            conn.execute("delete from instanz where id=?", (iid,))
