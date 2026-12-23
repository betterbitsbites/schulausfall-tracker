import ipaddress
import logging
from datetime import timedelta

from flask import Flask, request
from werkzeug.middleware.proxy_fix import ProxyFix

from . import cli, config, db

log = logging.getLogger(__name__)

class NurVonProxy:
    """X-Forwarded-*-Kopfzeilen nur beachten, wenn die Anfrage von einer eingetragenen Proxy-Quelle kommt."""

    def __init__(self, wsgi_app, anzahl: int, quellen: list[str]):
        self.direkt = wsgi_app
        self.proxy = ProxyFix(wsgi_app, x_for=anzahl, x_proto=anzahl, x_host=anzahl)
        self.quellen = [ipaddress.ip_network(q, strict=False) for q in quellen]

    def __call__(self, environ, start_response):
        try:
            ip = ipaddress.ip_address(environ.get("REMOTE_ADDR", ""))
        except ValueError:
            ip = None
        if ip is not None and any(ip in q for q in self.quellen):
            return self.proxy(environ, start_response)
        return self.direkt(environ, start_response)


CSP = "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    cfg = config.load(overrides)
    app.config.update(cfg)
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    app.config["SESSION_COOKIE_SECURE"] = app.config["HTTPS"]
    app.config["PREFERRED_URL_SCHEME"] = "https" if app.config["HTTPS"] else "http"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Strict"
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=2)  # Verwaltung: Abmeldung nach 2 h ohne Nutzung
    n = app.config["TRUSTED_PROXIES"]
    if n > 0:
        app.wsgi_app = NurVonProxy(app.wsgi_app, n, app.config["PROXY_QUELLEN"])
    conn = db.connect(cfg["DB_PATH"])
    db.migrate(conn)
    conn.close()
    app.teardown_appcontext(db.close_db)
    from .darstellung import zahl
    app.add_template_filter(zahl, "zahl")
    from .darstellung import BUNDESLAENDER, ERFASSUNG, gruppenname
    app.jinja_env.globals.update(ERFASSUNG=ERFASSUNG, gruppenname=gruppenname, BUNDESLAENDER=BUNDESLAENDER)
    cli.register(app)

    from . import views_admin, views_api, views_public
    app.register_blueprint(views_admin.bp)
    app.register_blueprint(views_api.bp)
    app.register_blueprint(views_public.bp)

    @app.after_request
    def _header(resp):
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        if request.method == "POST" and resp.status_code < 400:
            app.extensions.pop("auswertung_cache", None)  # neue Daten oder Freigaben sofort zeigen
        return resp

    if not app.config["IMPRESSUM"] or not app.config["DATENSCHUTZ"]:
        log.warning("Impressum/Datenschutz leer: nicht öffentlich betreiben")
    return app
