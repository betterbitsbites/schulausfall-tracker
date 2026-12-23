"""Doppelt genutzte Lanis-Zugänge erkennen (Issue #9).

Die Instanz schickt je Lanis-Zugang nur sha256("<schulnummer>:<benutzer>") (64 Hex-Zeichen), nie den Namen.
Gespeichert wird davon nur ein HMAC mit dem secret_key des Trackers: Eine kopierte Datenbank allein
erlaubt kein Durchprobieren von Namen. Abgleichen dürfen nur freigegebene Instanzen (sonst könnte sich
jeder anmelden und erratene Benutzernamen prüfen), und verglichen wird nur mit freigegebenen."""
import hashlib
import hmac
import re
import sqlite3
from datetime import datetime

MAX_ZUGAENGE = 10  # eine Familie hat wenige Kinder; klein halten erschwert das Durchprobieren von Namen
_HEX64 = re.compile(r"[0-9a-f]{64}")


def pruefen(daten) -> list[str] | None:
    """Liste der Schlüssel oder None, wenn die Anfrage nicht passt."""
    if not isinstance(daten, dict) or set(daten) != {"zugaenge"}:
        return None
    z = daten["zugaenge"]
    if not isinstance(z, list) or len(z) > MAX_ZUGAENGE or not all(isinstance(x, str) and _HEX64.fullmatch(x) for x in z):
        return None
    return list(dict.fromkeys(z))


def _hmac(secret: str, schluessel: str) -> str:
    return hmac.new(secret.encode(), schluessel.encode(), hashlib.sha256).hexdigest()


def abgleichen(conn: sqlite3.Connection, secret: str, iid: str, zugaenge: list[str]) -> list[str]:
    """Liste der Instanz ersetzen; zurück: die Schlüssel, die auch eine andere Instanz gemeldet hat."""
    gehasht = {_hmac(secret, z): z for z in zugaenge}
    jetzt = datetime.now().isoformat(timespec="seconds")
    with conn:
        conn.execute("delete from zugang where instanz_id=?", (iid,))
        conn.executemany("insert into zugang(instanz_id, schluessel, gemeldet_am) values (?,?,?)",
                         [(iid, h, jetzt) for h in gehasht])
        doppelt = {r[0] for r in conn.execute(
            f"""select distinct z.schluessel from zugang z join instanz i on i.id = z.instanz_id
                where z.instanz_id <> ? and i.status = 'frei'
                and z.schluessel in ({','.join('?' * len(gehasht))})""", (iid, *gehasht))} if gehasht else set()
    return sorted(gehasht[h] for h in doppelt)


def geteilt(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """Instanz -> andere Instanzen mit mindestens einem gemeinsamen Zugang (für die Verwaltung)."""
    out: dict[str, set] = {}
    for a, b in conn.execute("""select distinct x.instanz_id, y.instanz_id from zugang x
                                join zugang y on y.schluessel = x.schluessel and y.instanz_id <> x.instanz_id
                                join instanz i on i.id = y.instanz_id and i.status <> 'geloescht'"""):
        out.setdefault(a, set()).add(b)
    return {k: sorted(v) for k, v in out.items()}
