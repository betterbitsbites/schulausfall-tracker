# Meldeformat v2

Vereinbarung zwischen den lokalen Instanzen (Erfassung) und dem Tracker (zentrale Auswertung).
Beide Seiten halten sich an genau dieses Dokument. Änderungen nur mit neuer Versionsnummer.

Status: Der Tracker nimmt Meldungen nach diesem Format an. Grundlage ist der Klassen-Export
`schema: 1` von [schulausfall](https://github.com/betterbitsbites/schulausfall) (`/k/<token>.json`).

## Grundsätze

1. **Nur Instanzen melden.** Keine Einträge von Hand direkt im Tracker. Wer kein Lanis, Untis oder
   DSB hat, meldet über die manuelle Erfassung seiner Instanz (Erfassungsart `manuell`).
2. **Nur Klassendaten.** Nie Schülernamen, Fehlzeiten, Lehrkräfte oder Kürzel, Räume, freie Texte
   aus Vertretungsplan oder Schulkalender, keine schulinternen Kurscodes.
3. **Wenige feste Kategorien.** Jede Datenquelle bildet ihre Bezeichnungen in der Instanz auf die
   Liste unten ab. Was sich nicht sicher zuordnen lässt, wird `unklar` gemeldet, nicht geraten.
4. **Abdeckung ist Pflicht.** Ein gemeldeter Tag bedeutet: An diesem Tag lagen Daten vor. Ein Tag
   ohne Ausfälle wird mit leerer Liste gemeldet. Nicht gemeldete Tage gelten als unbekannt, nie als
   „kein Ausfall“.

## Erfassungsarten

| `erfassung` | Quelle | Was gemeldet wird | Quote |
|---|---|---|---|
| `plan` | Stundenplan + Vertretungsplan (Lanis, WebUntis) | jede Soll-Stunde mit Status | exakt |
| `vp` | nur Vertretungsplan (z. B. DSBmobile, ganze Schule) | nur Abweichungen | geschätzt über Stundentafel |
| `manuell` | Eltern tragen Plan einmal und Ausfälle laufend ein | jede Soll-Stunde mit Status | exakt, getrennt ausgewiesen |

Der Tracker weist `manuell` immer getrennt aus und kennzeichnet Quoten aus `vp` als Schätzung.

Bei `manuell` meldet die Instanz jeden Schultag ab Beginn der Erfassung; Stunden, die niemand als
ausgefallen eingetragen hat, kommen als `stattgefunden`. Die Quote ist dadurch eine Untergrenze.

## Kategorien je Stunde

| `status` | Bedeutung | zählt als Ausfall |
|---|---|---|
| `stattgefunden` | Unterricht wie geplant (nur bei `plan`/`manuell`) | nein |
| `ausfall` | kein Ersatz: kein Unterricht, keine Lehrkraft (Entfall, EVA, früher Schluss, pädagogischer Tag) | ja |
| `ausfall_vertretung` | Ersatz durch Unterricht einer anderen Lehrkraft; optional `fachfremd: true/false` | ja |
| `ausfall_betreuung` | Ersatz durch Aufsicht ohne Fachunterricht („Betreuung“) | ja |
| `unklar` | Abweichung erkannt, Art nicht sicher zuordenbar | getrennt gezählt |

Alle drei `ausfall*`-Kategorien bedeuten: Die geplante Stunde der eigenen Lehrkraft fand nicht
statt. Der Tracker weist „Ausfall gesamt“ und die Aufteilung nach Ersatz aus.

Nicht gemeldet werden: Raumänderung, getauschte oder vorgezogene Stunden (fallen nicht aus),
Ferien und bewegliche Ferientage, Schnee- und Hitzefrei. Pädagogische Tage und
Fortbildungstage der Lehrkräfte zählen als `ausfall`.

Zuordnung bekannter Bezeichnungen (Instanz pflegt die Tabelle, Unbekanntes → `unklar`):

| Quelle meldet | → `status` |
|---|---|
| Entfall, Fällt aus, Freisetzung | `ausfall` |
| Eigenverantwortliches Arbeiten, EVA, Aufgaben | `ausfall` |
| Betreuung, Aufsicht, Mitbetreuung | `ausfall_betreuung` |
| Vertretung, Statt-Vertretung, Sondereinsatz | `ausfall_vertretung` |
| Raumänderung, Raum-Vtr., Verlegung, Tausch, Vorziehung, Klausur | nicht melden |

`fachfremd` nur bei `plan` und `manuell` setzen, und nur wenn das Fach der Vertretung sicher
bekannt ist. Bei `vp` wird `fachfremd` nie gesendet: ohne Stundenplan ist das ausgefallene Fach
nicht überprüfbar.

`fach` ist immer das **geplante (ausgefallene) Fach**, nie das Fach der Vertretungslehrkraft.
Jeder Parser muss für seine Quelle festlegen und mit einer Testseite belegen, welche Spalte das ist
(Untis-HTML aus DSBmobile, geprüft an einer Probeseite: Änderungen stehen als `<s>alt</s>?neu`,
bei Entfall ist das Fach durchgestrichen `<s>G</s>`; ohne `?` ist das Fach unverändert. Maßgeblich
ist immer der durchgestrichene bzw. einzige Wert. Rote Schrift markiert nur Änderungen seit der
letzten Planversion und hat keine Bedeutung für die Kategorie).

Parallele Kurse: Eine Klasse kann in derselben Stunde mehrere Zeilen haben (z. B. `REV` und `ETHI`
in getrennten Gruppen). Jede Zeile wird als eigener Eintrag mit ihrem Fach gemeldet. Fällt ein Teil
der Stunde aus (ein Kurs, eine Konfession, eine Bili-Gruppe), zählt die Klassenstunde als
ausgefallen, egal wie viele Schülerinnen und Schüler betroffen sind; bei mehreren Kategorien die
schwerste (`ausfall` vor `ausfall_betreuung` vor `ausfall_vertretung`). Der Tracker führt diese
Stunden zusätzlich als „davon teilweise“. Gleiche Einträge (Stunde und Fach) zählen einmal.

## Fächer

Kanonische Schlüssel statt Schulkürzel. Die Instanz bildet ab (`E`, `071E04` → `englisch`).

`deutsch, englisch, franzoesisch, latein, spanisch, weitere_sprache, mathematik, physik, chemie,
biologie, nawi, informatik, geschichte, erdkunde, politik_wirtschaft, religion, ethik, kunst,
musik, darstellendes_spiel, sport, wahlpflicht, klassenlehrerstunde, foerderung, ag, sonstiges`

Nicht zuordenbar → `sonstiges`. Der Originalcode wird nicht übertragen.

## Schule und Klasse

- `schule.kennung`: amtliche Schulnummer (Hessen: die Lanis-Schulkennung). Bundesland + Kennung
  sind zusammen eindeutig.
- `schule.bundesland`: ISO 3166-2, z. B. `DE-HE`.
- `schule.kreis`: Amtlicher Gemeindeschlüssel des Kreises (5 Ziffern), z. B. `06611` für Kassel.
- `schule.schulform`: `grundschule, hauptschule, realschule, gymnasium, gesamtschule,
  oberschule, foerderschule, berufliche_schule, sonstige`.
- `klasse.stufe`: Zahl 1–13. Oberstufe Hessen: E1/E2 = 11, Q1/Q2 = 12, Q3/Q4 = 13.
- `klasse.name`: Bezeichnung der Schule (`07d`, `Q1`). Oberstufe wird als Jahrgang gemeldet.
- `klasse.schuljahr`: `2026/27`.

## Nachricht

`POST /api/v2/meldung`, Header `Authorization: Bearer <instanz-token>`, JSON:

```json
{
  "schema": 2,
  "instanz": "3f2c…",
  "erfassung": "plan",
  "schule": {"kennung": "9999", "name": "Musterschule", "bundesland": "DE-HE",
             "kreis": "06999", "schulform": "gymnasium"},
  "klassen": [
    {"name": "07d", "stufe": 7, "schuljahr": "2026/27",
     "tage": [
       {"datum": "2026-12-10", "stunden": [
         {"stunde": 1, "fach": "englisch", "status": "stattgefunden"},
         {"stunde": 2, "fach": "englisch", "status": "ausfall"},
         {"stunde": 3, "fach": "mathematik", "status": "ausfall_vertretung", "fachfremd": true}
       ]},
       {"datum": "2026-12-11", "stunden": []}
     ]}
  ]
}
```

- Eine Nachricht darf mehrere Klassen einer Schule enthalten (`vp` meldet die ganze Schule).
- Bei `vp` enthält jede Nachricht **alle Klassen der Schule** (siehe Klassenverzeichnis), auch
  solche ohne Abweichung: deren Tage stehen mit `[]` drin.
- Doppelstunden werden als zwei Stunden gemeldet.
- Bei `vp` stehen in `stunden` nur Abweichungen; `[]` heißt „Plan geprüft, nichts ausgefallen“.
- Jede Nachricht ersetzt die bisherigen Daten derselben Instanz für genau diese Klasse und
  diese Tage (idempotent, Korrekturen durch erneutes Senden).
- Rückwirkend höchstens 14 Tage; ältere Tage lehnt der Tracker ab.

Antwort: `200 {"angenommen": <Tage>, "abgelehnt": [{"klasse": …, "datum": …, "grund": …}]}`.
Abgelehnte Tage (`Zukunft`, `älter als 14 Tage`, `falsches Schuljahr`, `datum ungültig`) werden
übersprungen, der Rest gespeichert. Formfehler (unbekannte Felder, Werte außerhalb der Listen)
weisen die ganze Nachricht mit `400 {"fehler": [...]}` ab. `403` bei fremder Schule oder fremder
`instanz`, `401` ohne gültiges Token, `413` über 1 MiB, `429` bei zu vielen Nachrichten.

## Klassenverzeichnis (Pflicht bei `vp`)

Ohne Stundenplan sieht die Instanz nur Klassen mit Abweichungen. Eine Klasse ohne jeden Ausfall
(z. B. `10d`) tauchte nie auf, und der Tracker hielte die Stufe für kleiner, als sie ist; die
geschätzte Quote wäre zu hoch. Deshalb führt die Instanz ein Klassenverzeichnis je Schuljahr,
**automatisch, ohne Bestätigung**:

- Jede Klasse, die im Vertretungsplan auftaucht (auch in „Betroffene Klassen“), kommt dazu.
- Lückenschluss: Taucht `08e` auf, werden `08a`–`08d` mit angelegt. Gilt nur für Namen der Form
  Stufe + ein Buchstabe; andere Schemata (`R7`, `05/1`) werden nur so übernommen, wie sie
  erscheinen.
- Eine neu erkannte Klasse gilt rückwirkend für alle bereits gemeldeten Tage des Schuljahres als
  „nichts ausgefallen“, denn der Plan der ganzen Schule wurde an diesen Tagen geprüft. Die Instanz
  sendet diese Tage für die neue Klasse mit `[]` nach (Ausnahme von der 14-Tage-Grenze).
- Gesendet wird `"klassenverzeichnis": {"schuljahr": "2026/27", "klassen": ["05a", "05b", …]}` in
  jeder `vp`-Nachricht; es kann nur wachsen.
- Der Tracker zeigt Quoten aus `vp` während des Halbjahres als **vorläufig** und erst nach dessen
  Ende als belastbar, weil bis dahin praktisch jede Klasse einmal im Plan stand.
- Oberstufe (Kurssystem, Stundenumfang je Schüler verschieden): bei `vp` nur absolute Stunden,
  keine Quote.

## Mehrere Instanzen für dieselbe Klasse

Eine Instanz mit `plan` oder `manuell` sieht nur den Stundenplan eines Kindes, also nur dessen Kurse
(Konfession, Sprache, Wahlpflicht, Bili). Der Tracker führt deshalb die Meldungen aller Instanzen
für eine Klasse und einen Tag zusammen: Er zählt jede Klasse und jeden Tag einmal, die Stunden aus
allen Meldungen nach der Regel oben (ein Ausfall in irgendeiner Meldung → Stunde ausgefallen). Die
Erfassungsart des Klassen-Tags ist die der ranghöchsten Meldung (`plan` vor `manuell` vor `vp`).

Widersprüche werden nur zwischen `vp`-Meldungen protokolliert (sie sehen denselben Plan der ganzen
Schule) und fließen in eine Plausibilitätsprüfung der Instanzen ein.

## Anmeldung einer Instanz

Die Instanz registriert sich einmal beim Tracker und erhält ein Token. Der Betreiber gibt neue
Instanzen frei (Missbrauchsschutz), bevor ihre Daten in öffentliche Auswertungen eingehen.

`POST /api/v2/anmeldung` mit `{"schule": {…wie oben…}, "kontakt": "<höchstens 200 Zeichen>"}` →
`201 {"instanz": "<id>", "token": "<token>", "status": "wartend", "bestaetigung_gesendet": true|false}`. Das Token wird nur dieses eine Mal
übertragen; der Tracker speichert nur seinen Hash. Eine Instanz meldet nur für die Schule, mit der
sie angemeldet ist. `GET /api/v2/status` (mit Token) liefert Status, letzte Meldung und zur
E-Mail-Bestätigung `kontakt_bestaetigt`, `bestaetigung_moeglich` (Mailversand eingerichtet und Kontakt ist
eine Adresse) und `bestaetigung_noetig` (Freigabe nur mit bestätigter Adresse).

Ist beim Tracker Mailversand eingerichtet und der Kontakt eine E-Mail-Adresse, geht bei der Anmeldung ein
Bestätigungslink dorthin (7 Tage gültig; der Link zeigt einen Knopf, erst der bestätigt).
`POST /api/v2/bestaetigung` (mit Token) sendet ihn erneut (frühestens nach 10 Minuten; je Adresse
höchstens 3 Mails am Tag, insgesamt 30 je Stunde) →
`200 {"gesendet": true}` oder `409 {"fehler": "<Grund>"}`.

## Doppelt genutzte Lanis-Zugänge

Richten zwei Instanzen denselben Lanis-Zugang ein (z. B. beide Elternteile), rufen sie Lanis doppelt
ab und melden dieselben Kurse zweimal. Die Instanz gleicht deshalb ihre Zugänge ab, ohne sie zu verraten:

`POST /api/v2/zugang` (mit Token) mit `{"zugaenge": ["<sha256-hex>", …]}`, je Lanis-Zugang
`sha256("<schulnummer>:<benutzer in Kleinbuchstaben>")`, höchstens 10 Werte →
`200 {"doppelt": [<die gesendeten Werte, die auch eine andere freigegebene Instanz gemeldet hat>]}`.
Nur freigegebene Instanzen dürfen abgleichen (sonst `409`), höchstens 24-mal am Tag: Wer sich nur
anmeldet, kann so keine erratenen Benutzernamen prüfen.

- Jeder Abgleich ersetzt die Liste der Instanz; eine leere Liste löscht sie.
- Der Tracker speichert nur `HMAC(secret_key, wert)`, nie Namen oder den gesendeten Wert.
- Nur freigegebene Instanzen zählen; beim Löschen einer Instanz wird ihre Liste gelöscht.
- Die Instanz sendet nur, solange das Senden eingeschaltet ist, und zeigt bei „doppelt“ einen Hinweis.

## Offene Punkte

- Stundentafeln je Bundesland/Schulform/Stufe für die Schätzung bei `vp` (Quelle, Pflege).
- Kreis-Zuordnung: aus Schulverzeichnis des Landes ableiten statt Eingabe in der Instanz?
- Zustimmung: Soll die Instanz vor dem ersten Senden ausdrücklich bestätigen, welche Daten
  übertragen werden? (Vorschlag: ja, mit Vorschau der ersten Nachricht.)
- Nutzungsbedingungen von DSBmobile/WebUntis prüfen, bevor die Instanz dort automatisch abruft.
