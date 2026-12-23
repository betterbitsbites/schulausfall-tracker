import os
import secrets
import sqlite3
import tarfile
import tempfile
from getpass import getpass

import click
from flask import Flask, current_app
from flask.cli import with_appcontext
from werkzeug.security import generate_password_hash

from . import db

DATEIEN = ("tracker.db", "secret_key", "config.toml")
MIN_LAENGE = 12


@click.command("admin-passwort")
@click.option("--zufall", is_flag=True, help="Zufälliges Passwort erzeugen und ausgeben.")
@click.option("--nur-wenn-leer", is_flag=True, help="Nichts tun, wenn schon ein Passwort gesetzt ist.")
@with_appcontext
def admin_passwort(zufall, nur_wenn_leer):
    """Passwort für die Verwaltung setzen."""
    conn = db.connect(current_app.config["DB_PATH"])
    if nur_wenn_leer and conn.execute("select 1 from setting where key='admin_passwort_hash'").fetchone():
        conn.close()
        click.echo("Passwort bereits gesetzt.")
        return
    if zufall:
        pw = secrets.token_urlsafe(16)
    else:
        pw = getpass("Neues Passwort: ")
        if len(pw) < MIN_LAENGE:
            raise click.ClickException(f"Mindestens {MIN_LAENGE} Zeichen.")
        if getpass("Wiederholen: ") != pw:
            raise click.ClickException("Die Eingaben stimmen nicht überein.")
    with conn:
        conn.execute("insert into setting(key, value) values ('admin_passwort_hash', ?) "
                     "on conflict(key) do update set value=excluded.value", (generate_password_hash(pw),))
    conn.close()
    click.echo(f"Passwort gesetzt: {pw}" if zufall else "Passwort gesetzt.")


def _sicherung(ziel: str) -> None:
    quelle = db.connect(current_app.config["DB_PATH"])
    kopie = sqlite3.connect(ziel)
    quelle.backup(kopie)
    kopie.close()
    quelle.close()


@click.command("backup")
@with_appcontext
@click.argument("ziel")
def backup(ziel):
    """Konsistente Kopie der Datenbank schreiben."""
    _sicherung(ziel)
    click.echo(f"Backup: {ziel}")


@click.command("export")
@with_appcontext
@click.argument("archiv")
def export(archiv):
    """Datenbank, Schlüssel und Konfiguration für einen Umzug in ein Archiv packen."""
    data_dir = current_app.config["DATA_DIR"]
    with tempfile.TemporaryDirectory(dir=data_dir) as tmp:
        kopie = os.path.join(tmp, "tracker.db")
        _sicherung(kopie)
        fd = os.open(archiv, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.chmod(archiv, 0o600)
        with os.fdopen(fd, "wb") as f, tarfile.open(fileobj=f, mode="w:gz") as t:
            t.add(kopie, "tracker.db")
            for name in ("secret_key", "config.toml"):
                pfad = os.path.join(data_dir, name)
                if os.path.exists(pfad):
                    t.add(pfad, name)
    click.echo(f"Export: {archiv}")


def _hat_daten(pfad: str) -> bool:
    if not os.path.exists(pfad):
        return False
    conn = sqlite3.connect(pfad)
    try:
        return conn.execute("select count(*) from instanz").fetchone()[0] > 0
    except sqlite3.Error:
        return True
    finally:
        conn.close()


@click.command("import")
@with_appcontext
@click.argument("archiv")
@click.option("--force", is_flag=True, help="Vorhandene Daten überschreiben.")
def import_(archiv, force):
    """Archiv aus `export` in dieses Datenverzeichnis übernehmen."""
    data_dir = current_app.config["DATA_DIR"]
    inhalt: dict[str, bytes] = {}
    with tarfile.open(archiv, "r:gz") as t:
        for m in t.getmembers():
            if m.name not in DATEIEN or not m.isfile():
                raise click.ClickException(f"Unerwarteter Eintrag im Archiv: {m.name!r}")
            inhalt[m.name] = t.extractfile(m).read()
    if "tracker.db" not in inhalt or "secret_key" not in inhalt:
        raise click.ClickException("Archiv unvollständig (tracker.db und secret_key nötig).")
    if not inhalt["tracker.db"].startswith(b"SQLite format 3"):
        raise click.ClickException("tracker.db ist keine SQLite-Datenbank.")
    db_pfad = os.path.join(data_dir, "tracker.db")
    if _hat_daten(db_pfad) and not force:
        raise click.ClickException("Hier liegen schon Daten. Mit --force überschreiben.")
    for endung in ("", "-wal", "-shm"):
        if os.path.exists(db_pfad + endung):
            os.remove(db_pfad + endung)
    for name, daten in inhalt.items():
        pfad = os.path.join(data_dir, name)
        fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(daten)
    conn = db.connect(db_pfad)
    db.migrate(conn)
    conn.close()
    click.echo("Import fertig. Dienst neu starten.")


@click.command("statisch")
@click.argument("ziel")
@with_appcontext
def statisch(ziel):
    """Öffentliche Seiten und JSON als statische Dateien nach ZIEL schreiben (ZIEL wird ersetzt)."""
    from .statisch import exportieren
    n = exportieren(current_app._get_current_object(), ziel)
    click.echo(f"{n} Dateien nach {ziel}")


def register(app: Flask) -> None:
    for befehl in (admin_passwort, backup, export, import_, statisch):
        app.cli.add_command(befehl)
