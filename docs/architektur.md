# Architektur des Trackers

Der Tracker sammelt Ausfalldaten, die lokale [schulausfall](https://github.com/betterbitsbites/schulausfall)-Instanzen
melden, und wertet sie schulübergreifend öffentlich aus. Das Meldeformat ist in
[meldeformat-v2.md](meldeformat-v2.md) festgelegt; dieses Dokument beschreibt, wie der Tracker
gebaut ist.

## Ziel

Belastbare, vergleichbare Zahlen zum Unterrichtsausfall, erhoben automatisch aus den Plänen der
Schulen statt aus Einzelmeldungen. Vorbild und Abgrenzung: die Elternerhebung in Niedersachsen
(manuelles Formular, keine Bezugsgröße, Doppelmeldungen gemittelt, Glaubwürdigkeit angreifbar).

**Ziele**
- Meldungen freigeschalteter Instanzen annehmen, prüfen, je Klasse und Tag genau einmal zählen.
- Öffentliche Auswertung nach Schulform, Kreis, Bundesland, Stufe, Fach und Kategorie, dazu
  „Wer macht mit?“.
- Läuft zunächst in einem LXC im Heimnetz, muss aber ohne Umbau öffentlich betrieben werden
  können (Datenschutz, Sicherheit) und samt Datenbank auf einen anderen Server umziehen können.

**Nicht-Ziele**
- Keine Eingabe von Hand im Tracker, keine Elternkonten, keine Erfassung (das macht die Instanz).
- Keine personenbezogenen Daten von Schülern oder Lehrkräften.

**Darf nicht passieren** (auch wenn alles technisch funktioniert)
- Rückschluss auf einzelne Lehrkräfte, z. B. „Englisch 07d fehlte am 10.12.“ → Krankheit einer
  bestimmten Person. Öffentlich gibt es deshalb keine Tageswerte je Klasse und Fach.
- Zahlen, die belastbarer wirken als sie sind (Schätzungen aus `vp` ohne Kennzeichnung).
- Unbemerkte Manipulation durch eine einzelne Instanz.

## Ansätze

| | Ansatz | Bewertung |
|---|---|---|
| **A** | Eine Flask-App: Annahme-API, Verwaltung und öffentliche Seiten, SQLite | **gewählt**: bekanntes Muster aus schulausfall, ein Dienst, Umzug = Datenverzeichnis kopieren |
| B | Annahme getrennt; öffentliche Seiten als statische Dateien (z. B. Cloudflare Pages) | später nachrüstbar: Auswertung liefert reine Daten, eine Export-Funktion kann daraus statische Seiten erzeugen. Lokal bringt B keinen Gewinn, solange kein öffentlicher Verkehr ankommt |
| C | PostgreSQL/Docker | verworfen: Datenmenge (Tausende Zeilen je Schule und Halbjahr) rechtfertigt es nicht |

## Aufbau

Python 3.11+, Flask (App-Factory), Jinja, SQLite (WAL) mit nummerierten Migrationen, gunicorn
unter systemd (Port 8090), Proxmox-Skript `ct/schulausfall-tracker.sh` und Installer
`install/tracker-install.sh` wie bei schulausfall (git fetch + reset --hard, Migrationen beim Start).

Module (`tracker/`):

| Modul | Aufgabe |
|---|---|
| `db.py`, `migrations/` | Verbindung, Migrationen |
| `schema.py` | Prüfung einer Meldung gegen Meldeformat v2 (reine Funktion, liefert Fehlerliste) |
| `annahme.py` | Meldung speichern: ersetzt Daten derselben Instanz für Klasse und Tag |
| `auswertung.py` | Kennzahlen als reine Daten (dicts), keine Templates; Grundlage für Seiten, JSON und späteren statischen Export |
| `instanzen.py` | Anmeldung, Token, Freigabe, Sperre |
| `views_api.py` | `POST /api/v2/anmeldung`, `POST /api/v2/meldung`, `GET /api/v2/status` |
| `views_public.py` | öffentliche Seiten |
| `views_admin.py` | Verwaltung |
| `cli.py` | `flask --app tracker.wsgi admin-passwort` (`--zufall`), `backup`, `export`, `import` |
| `begrenzung.py` | Anfragebegrenzung im Speicher |

## Daten

Alle veränderlichen Daten liegen in **einem Datenverzeichnis** (Standard `/var/lib/schulausfall-tracker`):
`tracker.db`, `secret_key`, `config.toml`. Code und Daten sind getrennt.

Tabellen (Kern):
- `instanz(id, token_hash, status: wartend|frei|gesperrt|geloescht, schule_kennung, bundesland, kontakt,
  angemeldet_am, zuletzt_gemeldet_am)`; `kontakt` ist die einzige personenbezogene Angabe und
  erscheint nie öffentlich.
- `schule(bundesland, kennung, name, kreis, schulform)`, PK (bundesland, kennung).
- `klasse(schule, schuljahr, name, stufe)`; Klassenverzeichnis aus `vp`-Meldungen.
- `meldung_tag(instanz, schule, klasse, datum, erfassung, empfangen_am)`: Abdeckung.
- `meldung_stunde(… , stunde, fach, status, fachfremd)`.
- `widerspruch(...)`: wenn zwei `vp`-Instanzen für dieselbe Klasse und denselben Tag verschiedene Ausfälle melden.
- `protokoll`: nur Anfragen angemeldeter Instanzen mit Zeit, Pfad, Ergebnis, Größe; 90 Tage;
  **keine IP-Adressen**.

Zählregel: je Klasse und Tag werden die Meldungen aller Instanzen zusammengeführt (wie im
Meldeformat); die Erfassungsart des Klassen-Tags ist die der ranghöchsten Meldung
(`plan` > `manuell` > `vp`). Ausgewertet wird beim Abruf, nicht vorab verdichtet.

## Sicherheit

- **Schreiben nur mit Token.** Token 32 Byte zufällig, einmalig bei der Anmeldung angezeigt,
  gespeichert nur als SHA-256. Meldungen von `wartend` werden angenommen, fließen aber erst nach
  Freigabe in öffentliche Zahlen. `gesperrt` → 403.
- **Eingaben streng prüfen:** JSON-Schema-Prüfung, Größe der Anfrage begrenzt (1 MiB), feste
  Wertelisten (Status, Fach, Schulform, Bundesland), Datum höchstens 14 Tage zurück und nicht in
  der Zukunft, Stunde 1–12, Schuljahr passend zum Datum. Eine Instanz darf nur für die Schule
  melden, mit der sie angemeldet ist.
- **Begrenzung der Anfragen:** Anmeldung 5/Stunde je Absender, Meldung 120/Stunde je Instanz,
  Admin-Login 10/15 Minuten je Absender. Der Speicher dafür ist auf 10 000 Schlüssel begrenzt
  (abgelaufene zuerst, dann die am längsten unbenutzten). Schuldaten (Name, Kreis, Schulform) ändern nur
  freigeschaltete Instanzen; eine Anmeldung legt eine Schule nur neu an.
- **Verwaltung** unter `/admin`: Passwort-Login (gehasht), Sitzungscookie `Secure`/`HttpOnly`/
  `SameSite=Strict`, Abmeldung nach 2 Stunden ohne Nutzung und spätestens nach 8 Stunden, CSRF-Schutz über Herkunftsprüfung wie in schulausfall; zusätzlich per
  Einstellung auf bestimmte Netze beschränkbar (lokal: nur LAN).
- **Hinter Proxy/Tunnel:** Absender-IP nur aus Kopfzeilen übernehmen, wenn das in der
  Konfiguration eingeschaltet ist (`trusted_proxies`) und die Anfrage von einer eingetragenen
  `proxy_quellen`-Adresse kommt; sonst nicht fälschbar. Sitzungscookie `Secure` mit `https = true`.
- Sicherheits-Header (CSP ohne Fremdquellen, keine externen Skripte oder Schriften), keine
  Tracking- oder Analysedienste.

## Datenschutz

- Der Tracker kennt nur Schulen, Klassennamen, Stufen, Daten, Stundennummern, kanonische Fächer
  und Kategorien. Keine Lehrkräfte, Kürzel, Räume oder Freitexte (die Prüfung weist unbekannte
  Felder ab).
- **Öffentliche Mindestverdichtung:** öffentlich nur ganze Monate (`?monat=JJJJ-MM`) oder Halbjahre
  (`?halbjahr=JJJJ-1|2`, JJJJ = Beginn des Schuljahres); alle Gruppen und Filter (auch Schule
  und Fach) sind kombinierbar, Werte einzelner Schulen sind also öffentlich; nie einzelne Klassen,
  Tage oder Stunden. Auswertungen werden 5 Minuten zwischengespeichert.
  Rohdaten nie öffentlich.
- Lanis-Zugänge nur als HMAC eines sha256-Werts (Abgleich doppelt genutzter Zugänge, siehe Meldeformat);
  sichtbar ist nur, welche Instanzen einen Zugang teilen.
- Optional E-Mail-Bestätigung des Kontakts: gespeichert nur der Hash des Links, Adresse nur für Bestätigung
  und Rückfragen.
- Kontaktdaten der Betreiber nur in der Verwaltung; Löschung einer Instanz samt Kontakt möglich,
  ihre Zahlen bleiben auf Wunsch anonym erhalten oder werden mitgelöscht.
- Impressum und Datenschutzerklärung als Seiten mit Platzhaltertexten in `config.toml`;
  öffentlicher Betrieb erst, wenn sie ausgefüllt sind (Startwarnung, solange leer).

## Öffentliche Seiten

- **Übersicht:** Ausfall gesamt und nach Kategorie im laufenden Halbjahr, getrennt nach
  Erfassungsart; Hinweis „vorläufig“ bei `vp` bis Halbjahresende.
- **Auswertungen:** nach Bundesland, Kreis, Schulform, Stufe, Fach, Monat.
- **Wer macht mit?** Schulen mit freigeschalteten Instanzen (Name, Schulform, Kreis, Erfassungsart,
  seit wann, Abdeckung in Tagen).
- **Methodik:** wie gezählt wird, was nicht zählt, Grenzen der Schätzung.
- Alle Auswertungen auch als JSON unter `/api/v2/auswertung/...` (gleiche Daten wie die Seiten).

Kennzahlen:
- `plan`/`manuell`: Ausfallquote = ausgefallene / gemeldete Soll-Stunden.
- `vp`: bis Stundentafeln vorliegen keine Quote, sondern **Ausfallstunden je Klasse und
  Schultag**. Bezug: jeder geprüfte Tag der Schule (es liegt eine `vp`-Meldung vor) × jede Klasse
  ihres Klassenverzeichnisses bis Stufe 10. Der Tracker rechnet das selbst, die Zahl stimmt also
  auch, wenn eine Meldung Klassen weglässt. Klassen-Tage, für die eine andere Erfassungsart gilt,
  zählen dort. Oberstufe nur absolut.
- Parallele Kurse: Fällt ein Teil der Stunde aus, gilt die Klassenstunde als ausgefallen
  (Kategorie: ohne Ersatz vor Betreuung vor Vertretung); `teilweise` zählt diese Stunden zusätzlich
  („davon teilweise“). Bei der Gruppe Fach gilt dieselbe Regel je Stunde und Fach.
- `unklar` wird getrennt gezählt und nie als Ausfall.
- Umschalter `?vertretung=ausfall|stattgefunden` (Standard `ausfall`, auch in `/api/v2/auswertung`, Teil des
  Cache-Schlüssels): bei `stattgefunden` fehlen Klassenstunden der Kategorie Vertretung in Ausfall gesamt,
  Quote und je Klasse und Tag; Soll und die Spalte Vertretung bleiben.

## Verwaltung

Anmeldungen freigeben, sperren, löschen; je Instanz letzte Meldung, Abdeckung, Fehlerzähler;
Widerspruchsliste (offene; einzeln oder alle als erledigt markieren, wieder öffnen); Backup herunterladen.

## Umzug

`export <datei>` schreibt eine konsistente Kopie (SQLite-Backup-API) plus Konfiguration und
Schlüssel in ein Archiv; `import <datei>` stellt es auf dem neuen Server her. Tokens bleiben
gültig, Instanzen ändern nur die Tracker-Adresse. Die Instanz-Seite trägt die Adresse als
Einstellung, nicht fest im Code.

## Dem Bauenden überlassen

Gestaltung der Seiten (schlicht, ohne Fremdquellen, druckbar), Diagramme als serverseitiges SVG
oder einfache Tabellen, genaue Grenzen der Anfragebegrenzung, Struktur der Templates.

## Offen (nicht Teil des ersten Ausbaus)

- Stundentafeln für Quoten aus `vp`.
- Statischer Export (Ansatz B) für den öffentlichen Betrieb.
- Senden auf Instanz-Seite (Anmeldung, Vorschau mit Zustimmung, Meldung v2 für `plan`).
