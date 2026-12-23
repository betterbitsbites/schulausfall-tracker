import ipaddress
import os
import secrets
import tomllib

PRIVATE_NETZE = ["127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                 "::1/128", "fc00::/7"]

TOML_DEFAULTS = {
    "impressum": "",
    "datenschutz": "",
    "trusted_proxies": 0,
    "admin_netze": PRIVATE_NETZE,
    "betreiber": "",
    "https": False,
    "proxy_quellen": ["127.0.0.1/32", "::1/128"],
    # E-Mail-Bestätigung der Instanzen (leer = aus)
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_tls": "starttls",  # starttls | ssl | aus
    "smtp_benutzer": "",
    "smtp_passwort": "",
    "smtp_absender": "",
    "nur_bestaetigte": False,
    "basis_url": "",  # Adresse für Links in Mails; leer = Adresse, unter der die Instanz den Tracker aufruft  # Freigabe nur für Instanzen mit bestätigter Adresse
}


def _secret_key(data_dir: str) -> str:
    pfad = os.path.join(data_dir, "secret_key")
    if not os.path.exists(pfad):
        fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    with open(pfad) as f:
        return f.read().strip()


def load(overrides: dict | None = None) -> dict:
    overrides = dict(overrides or {})
    data_dir = overrides.pop("DATA_DIR", None) or os.environ.get(
        "TRACKER_DATA_DIR", "/var/lib/schulausfall-tracker")
    os.makedirs(data_dir, exist_ok=True)
    werte = dict(TOML_DEFAULTS)
    toml_pfad = os.path.join(data_dir, "config.toml")
    if os.path.exists(toml_pfad):
        with open(toml_pfad, "rb") as f:
            werte.update({k: v for k, v in tomllib.load(f).items() if k in TOML_DEFAULTS})
    cfg = {k.upper(): v for k, v in werte.items()}
    cfg["TRUSTED_PROXIES"] = int(cfg["TRUSTED_PROXIES"])
    for k in ("ADMIN_NETZE", "PROXY_QUELLEN"):
        if not isinstance(cfg[k], list) or not all(isinstance(n, str) for n in cfg[k]):
            raise ValueError(f"config.toml: {k.lower()} muss eine Liste von Netzen sein")
        for n in cfg[k]:
            ipaddress.ip_network(n, strict=False)
    cfg["HTTPS"] = bool(cfg["HTTPS"])
    cfg["NUR_BESTAETIGTE"] = bool(cfg["NUR_BESTAETIGTE"])
    if cfg["SMTP_TLS"] not in ("starttls", "ssl", "aus"):
        raise ValueError("config.toml: smtp_tls muss starttls, ssl oder aus sein")
    cfg["DATA_DIR"] = data_dir
    cfg["DB_PATH"] = os.path.join(data_dir, "tracker.db")
    cfg["SECRET_KEY"] = _secret_key(data_dir)
    cfg.update(overrides)
    return cfg
