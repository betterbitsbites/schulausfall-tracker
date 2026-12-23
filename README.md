# schulausfall-tracker

Zentrale, öffentliche Auswertung von Unterrichtsausfall über Schulen hinweg.

Daten kommen ausschließlich von lokalen [schulausfall](https://github.com/betterbitsbites/schulausfall)-Instanzen,
die Stunden- und Vertretungspläne automatisch erfassen. Jede Klasse und jeder Tag wird genau einmal gezählt;
mit Stundenplan ergibt sich eine echte Ausfallquote (Ausfall im Verhältnis zum Soll).

- Vereinbarung zwischen Instanzen und Tracker: [docs/meldeformat-v2.md](docs/meldeformat-v2.md)
- Aufbau, Sicherheit, Datenschutz: [docs/architektur.md](docs/architektur.md)

## Installation / Update (Proxmox)

Auf dem Proxmox-Host als root:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/betterbitsbites/schulausfall-tracker/main/ct/schulausfall-tracker.sh)"
```

- Erster Lauf: legt einen Debian-LXC an (Tag `schulausfall-tracker`), installiert den Tracker
  (Port 8090) und gibt das Passwort für die Verwaltung aus.
- Jeder weitere Lauf: sichert die Datenbank (`/var/lib/schulausfall-tracker/backups/`, die letzten 10)
  und aktualisiert. Im Container geht auch einfach `update`.

## Betrieb

| Was | Wo |
|---|---|
| Öffentliche Seiten | `http://<ip>:8090/` (Übersicht, Auswertungen, Wer macht mit?, Methodik) |
| Auswertungen als JSON | `/api/v2/auswertung/<gruppe>` mit `gesamt, bundesland, kreis, schulform, stufe, fach, monat, schule` |
| Verwaltung | `http://<ip>:8090/admin`, nur aus dem LAN (siehe `admin_netze`) |
| Anmeldung einer Instanz | `POST /api/v2/anmeldung` |
| Meldungen | `POST /api/v2/meldung` mit `Authorization: Bearer <token>` |

Neue Instanzen melden sich selbst an und dürfen sofort senden; ihre Zahlen erscheinen öffentlich erst,
wenn sie unter **Verwaltung** auf `frei` gesetzt sind. `gesperrt` weist Meldungen ab und nimmt die
Zahlen aus der Auswertung. Löschen mit „Zahlen behalten“ entfernt Kontakt und Token, die Zahlen
zählen weiter.

Befehle im Container (als root):

```bash
F="runuser -u tracker -- env TRACKER_DATA_DIR=/var/lib/schulausfall-tracker /opt/schulausfall-tracker/.venv/bin/flask --app tracker.wsgi"
$F admin-passwort            # Passwort der Verwaltung ändern
$F backup /tmp/tracker.db    # konsistente Kopie der Datenbank
```

## Umzug auf einen anderen Server

Alle Daten liegen in `/var/lib/schulausfall-tracker` (`tracker.db`, `secret_key`, `config.toml`).

```bash
$F export /var/lib/schulausfall-tracker/umzug.tar.gz      # alter Server
$F import /var/lib/schulausfall-tracker/umzug.tar.gz      # neuer Server (frisch installiert), danach:
systemctl restart schulausfall-tracker
```

Tokens bleiben gültig; die Instanzen tragen nur die neue Tracker-Adresse ein.

## Öffentlicher Betrieb

In `/var/lib/schulausfall-tracker/config.toml` (Beispiel: [install/config.toml.beispiel](install/config.toml.beispiel)):

- `impressum` und `datenschutz` ausfüllen. Solange einer leer ist, warnt der Dienst beim Start.
- `https = true`, sobald die Seiten über https erreichbar sind.
- Hinter Cloudflare Tunnel oder Reverse-Proxy: `trusted_proxies = 1` und unter `proxy_quellen` die
  Adresse des Proxys eintragen (läuft `cloudflared` im selben Container: Standard `127.0.0.1`).
  Nur von dort werden Kopfzeilen wie `X-Forwarded-For` beachtet. Ohne diese Einstellung sähe der
  Tracker alle Besucher mit der Adresse des Proxys: `/admin` wäre dann aus dem Internet erreichbar
  und alle teilten sich eine Anfragebegrenzung.
- Port 8090 dann nicht zusätzlich direkt ins Internet freigeben.
- `admin_netze` so lassen oder einschränken; `/admin` nicht ins Internet freigeben.
- Optional E-Mail-Bestätigung: `smtp_*` und `basis_url` eintragen. Neue Instanzen, deren Kontakt eine
  E-Mail-Adresse ist, bekommen einen Bestätigungslink (7 Tage gültig). Die Verwaltung zeigt
  „bestätigt“ und kann die Mail erneut senden. Mit `nur_bestaetigte = true` lässt sich nur eine
  Instanz mit bestätigter Adresse freigeben.

Öffentlich gibt es nur Monate und Halbjahre, auch je Schule, Stufe und Fach, aber nie einzelne
Klassen, Tage oder Stunden.

### Statt der App: statische Seiten

Die öffentlichen Seiten lassen sich als Dateien erzeugen und von einem beliebigen Webserver oder
einem Dienst für statische Seiten ausliefern. Die App bleibt dann im Heimnetz, nur die Annahme
(`/api/v2/anmeldung`, `/meldung`, `/status`, `/zugang`, `/bestaetigung`, `/bestaetigen/…`) muss erreichbar sein.

```sh
$F statisch /var/www/tracker      # ersetzt das Verzeichnis; z. B. alle 30 Minuten per Timer
```

Enthalten sind Übersicht, Methodik, Teilnehmer, Impressum, Datenschutz sowie alle Auswertungen je
Gruppe, Zeitraum (Halbjahre und Monate des laufenden und vorigen Schuljahres) und Zählweise der
Vertretung, dazu je ein JSON unter `/api/v2/auswertung/<gruppe>/<zeitraum>/<vertretung>.json`.
Filter nach Schule und Stufe gibt es nur live. Der Export muss im Wurzelverzeichnis der Domain liegen.

## Weiterentwicklung

Wünsche und offene Punkte stehen als [Issues](../../issues) auf GitHub.

## Entwicklung

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
TRACKER_DATA_DIR=/tmp/tracker .venv/bin/flask --app tracker.wsgi run --port 8090
```
