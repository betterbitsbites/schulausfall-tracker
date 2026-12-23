-- Klassennamen vereinheitlichen (schulausfall #5): „9a“, „9A“, „09A“ → „09a“. Gibt es für dieselbe Instanz
-- und denselben Tag beide Schreibweisen, bleibt die zuletzt empfangene Meldung.
PRAGMA defer_foreign_keys = ON;
CREATE TEMP TABLE kn AS
  SELECT DISTINCT klasse alt,
    CASE WHEN klasse GLOB '[1-9][a-zA-Z]' THEN '0' || lower(klasse)
         WHEN klasse GLOB '0[1-9][a-zA-Z]' OR klasse GLOB '1[0-3][a-zA-Z]' THEN lower(klasse)
         ELSE klasse END neu
  FROM (SELECT klasse FROM meldung_tag UNION SELECT name FROM klasse UNION SELECT klasse FROM widerspruch);
DELETE FROM kn WHERE alt = neu;
-- doppelte Tage: je Instanz, Schule, Klasse (neue Schreibweise) und Tag bleibt die zuletzt empfangene Meldung
CREATE TEMP TABLE rang AS
  SELECT t.instanz_id, t.bundesland, t.kennung, t.klasse, t.datum,
         row_number() OVER (PARTITION BY t.instanz_id, t.bundesland, t.kennung, coalesce(kn.neu, t.klasse), t.datum
                            ORDER BY t.empfangen_am DESC, kn.neu IS NULL DESC) nr
  FROM meldung_tag t LEFT JOIN kn ON kn.alt = t.klasse;
CREATE TEMP TABLE weg AS SELECT instanz_id, bundesland, kennung, klasse, datum FROM rang WHERE nr > 1;
DROP TABLE rang;
DELETE FROM meldung_stunde WHERE (instanz_id, bundesland, kennung, klasse, datum) IN (SELECT * FROM weg);
DELETE FROM meldung_tag WHERE (instanz_id, bundesland, kennung, klasse, datum) IN (SELECT * FROM weg);
UPDATE meldung_stunde SET klasse = (SELECT neu FROM kn WHERE alt = klasse) WHERE klasse IN (SELECT alt FROM kn);
UPDATE meldung_tag SET klasse = (SELECT neu FROM kn WHERE alt = klasse) WHERE klasse IN (SELECT alt FROM kn);
UPDATE widerspruch SET klasse = (SELECT neu FROM kn WHERE alt = klasse) WHERE klasse IN (SELECT alt FROM kn);
INSERT OR IGNORE INTO klasse(bundesland, kennung, schuljahr, name, stufe)
  SELECT bundesland, kennung, schuljahr, (SELECT neu FROM kn WHERE alt = name), stufe FROM klasse
  WHERE name IN (SELECT alt FROM kn);
DELETE FROM klasse WHERE name IN (SELECT alt FROM kn);
DROP TABLE weg;
DROP TABLE kn
