from tracker import create_app


def test_migrate_legt_tabellen_an(conn):
    namen = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    assert {"instanz", "schule", "klasse", "meldung_tag", "meldung_stunde",
            "widerspruch", "protokoll", "setting"} <= namen


def test_secret_key_wird_angelegt_und_bleibt(tmp_path):
    a = create_app({"DATA_DIR": str(tmp_path), "TESTING": True})
    b = create_app({"DATA_DIR": str(tmp_path), "TESTING": True})
    assert a.config["SECRET_KEY"] == b.config["SECRET_KEY"]
    assert len(a.config["SECRET_KEY"]) == 64
    assert oct((tmp_path / "secret_key").stat().st_mode)[-3:] == "600"


def test_config_toml_wird_gelesen(tmp_path):
    (tmp_path / "config.toml").write_text('impressum = "Musterverein"\ntrusted_proxies = 1\n')
    app = create_app({"DATA_DIR": str(tmp_path), "TESTING": True})
    assert app.config["IMPRESSUM"] == "Musterverein"
    assert app.config["TRUSTED_PROXIES"] == 1


def test_config_standardwerte(app):
    assert app.config["TRUSTED_PROXIES"] == 0
    assert "192.168.0.0/16" in app.config["ADMIN_NETZE"]
    assert app.config["MAX_CONTENT_LENGTH"] == 1024 * 1024


def test_sicherheitsheader(client):
    r = client.get("/static/style.css")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Referrer-Policy"] == "same-origin"


def test_warnung_ohne_impressum(tmp_path, caplog):
    create_app({"DATA_DIR": str(tmp_path), "TESTING": True})
    assert "nicht öffentlich betreiben" in caplog.text
