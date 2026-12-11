import io
import sqlite3
import tarfile

from tracker import create_app, db, instanzen

from .conftest import SCHULE


def neue_app(pfad):
    pfad.mkdir(exist_ok=True)
    return create_app({"DATA_DIR": str(pfad), "TESTING": True})


def test_admin_passwort_zu_kurz_und_gesetzt(app, monkeypatch, conn_app):
    eingaben = iter(["kurz", "kurz"])
    monkeypatch.setattr("tracker.cli.getpass", lambda _p: next(eingaben))
    r = app.test_cli_runner().invoke(args=["admin-passwort"])
    assert r.exit_code != 0 and "12" in r.output
    eingaben = iter(["lang-genug-123", "anders-als-vorher"])
    r = app.test_cli_runner().invoke(args=["admin-passwort"])
    assert r.exit_code != 0
    eingaben = iter(["lang-genug-123", "lang-genug-123"])
    r = app.test_cli_runner().invoke(args=["admin-passwort"])
    assert r.exit_code == 0
    assert conn_app.execute("select value from setting where key='admin_passwort_hash'").fetchone()


def test_backup(app, tmp_path):
    ziel = tmp_path / "kopie.db"
    r = app.test_cli_runner().invoke(args=["backup", str(ziel)])
    assert r.exit_code == 0
    assert sqlite3.connect(ziel).execute("select count(*) from instanz").fetchone()[0] == 0


def test_export_import_rundreise(tmp_path):
    alt = neue_app(tmp_path / "alt")
    c = db.connect(alt.config["DB_PATH"])
    _, token = instanzen.anmelden(c, SCHULE, "k@example.org")
    c.close()
    (tmp_path / "alt" / "config.toml").write_text('impressum = "Musterverein"\n')
    archiv = tmp_path / "umzug.tar.gz"
    r = alt.test_cli_runner().invoke(args=["export", str(archiv)])
    assert r.exit_code == 0, r.output
    assert oct(archiv.stat().st_mode)[-3:] == "600"
    with tarfile.open(archiv) as t:
        assert sorted(t.getnames()) == ["config.toml", "secret_key", "tracker.db"]
    neu = neue_app(tmp_path / "neu")
    r = neu.test_cli_runner().invoke(args=["import", str(archiv)])
    assert r.exit_code == 0, r.output
    wieder = neue_app(tmp_path / "neu")
    assert wieder.config["SECRET_KEY"] == alt.config["SECRET_KEY"]
    assert wieder.config["IMPRESSUM"] == "Musterverein"
    s = wieder.test_client().get("/api/v2/status", headers={"Authorization": f"Bearer {token}"})
    assert s.status_code == 200


def test_import_in_befuellte_datenbank_ohne_force_bricht_ab(tmp_path):
    alt = neue_app(tmp_path / "alt")
    archiv = tmp_path / "a.tar.gz"
    alt.test_cli_runner().invoke(args=["export", str(archiv)])
    neu = neue_app(tmp_path / "neu")
    c = db.connect(neu.config["DB_PATH"])
    instanzen.anmelden(c, SCHULE, "")
    c.close()
    r = neu.test_cli_runner().invoke(args=["import", str(archiv)])
    assert r.exit_code != 0 and "--force" in r.output
    assert neu.test_cli_runner().invoke(args=["import", str(archiv), "--force"]).exit_code == 0


def test_import_lehnt_fremde_pfade_ab(tmp_path):
    archiv = tmp_path / "boese.tar.gz"
    with tarfile.open(archiv, "w:gz") as t:
        info = tarfile.TarInfo("../x")
        info.size = 1
        t.addfile(info, io.BytesIO(b"x"))
    neu = neue_app(tmp_path / "neu")
    r = neu.test_cli_runner().invoke(args=["import", str(archiv)])
    assert r.exit_code != 0
    assert not (tmp_path / "x").exists()


def test_admin_passwort_zufall(app, conn_app):
    r = app.test_cli_runner().invoke(args=["admin-passwort", "--zufall"])
    assert r.exit_code == 0
    pw = r.output.strip().split()[-1]
    assert len(pw) >= 16
    from werkzeug.security import check_password_hash
    h = conn_app.execute("select value from setting where key='admin_passwort_hash'").fetchone()[0]
    assert check_password_hash(h, pw)


def test_admin_passwort_zufall_nur_wenn_keins_gesetzt(app):
    app.test_cli_runner().invoke(args=["admin-passwort", "--zufall"])
    r = app.test_cli_runner().invoke(args=["admin-passwort", "--zufall", "--nur-wenn-leer"])
    assert r.exit_code == 0 and "bereits gesetzt" in r.output
