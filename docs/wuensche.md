# Wünsche und offene Punkte

Liste für die Weiterentwicklung. Erledigtes wird hier gestrichen, nicht als Verlauf geführt.
Gegenstück in der Instanz: [schulausfall/docs/wuensche.md](https://github.com/betterbitsbites/schulausfall/blob/main/docs/wuensche.md).

## Wünsche

### Umschalter „Vertretung zählt als Ausfall“ in den Auswertungen

Über den Tabellen prominent umschaltbar: Vertretung (`ausfall_vertretung`) zählt als **Ausfall**
oder als **stattgefunden**. Hintergrund: Vertretung halten meist fachfremde oder schulfremde
Kräfte, oft ohne Unterricht; für die Schüler ist das faktisch Ausfall.

Umsetzung: Die Kategorien liegen getrennt in `meldung_stunde`; der Umschalter ändert nur
„Ausfall gesamt“, Quote und „je Klasse und Tag“ (Query-Parameter, auch in `/api/v2/auswertung`,
im Cache-Schlüssel berücksichtigen). Methodik-Seite entsprechend ergänzen.

### Öffentlicher Betrieb

- Eigene Domain, öffentlicher Server; Umzug mit `export`/`import` (Datenbank inklusive).
- Statischer Export der öffentlichen Seiten (Ansatz B) als Alternative zum Betrieb der App im Internet.
- Stundentafeln je Schulform/Bundesland, um den Bezug für `vp` (nur Abweichungen) besser zu schätzen.

## Offene Punkte

- Anfragebegrenzung merkt sich Schlüssel ohne Obergrenze (Speicher wächst bei vielen Absendern).
- Verwaltungs-Sitzung läuft nicht ab.
- Widersprüche zwischen vp-Meldungen lassen sich in der Verwaltung nicht als erledigt markieren.
