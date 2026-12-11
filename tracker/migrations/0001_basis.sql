CREATE TABLE setting (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE instanz (
  id TEXT PRIMARY KEY,
  token_hash TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('wartend', 'frei', 'gesperrt', 'geloescht')),
  bundesland TEXT NOT NULL,
  kennung TEXT NOT NULL,
  kontakt TEXT NOT NULL DEFAULT '',
  angemeldet_am TEXT NOT NULL,
  zuletzt_gemeldet_am TEXT,
  fehler INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE schule (
  bundesland TEXT NOT NULL,
  kennung TEXT NOT NULL,
  name TEXT NOT NULL,
  kreis TEXT NOT NULL,
  schulform TEXT NOT NULL,
  PRIMARY KEY (bundesland, kennung)
);

CREATE TABLE klasse (
  bundesland TEXT NOT NULL,
  kennung TEXT NOT NULL,
  schuljahr TEXT NOT NULL,
  name TEXT NOT NULL,
  stufe INTEGER,
  PRIMARY KEY (bundesland, kennung, schuljahr, name)
);

CREATE TABLE meldung_tag (
  instanz_id TEXT NOT NULL REFERENCES instanz(id) ON DELETE CASCADE,
  bundesland TEXT NOT NULL,
  kennung TEXT NOT NULL,
  klasse TEXT NOT NULL,
  datum TEXT NOT NULL,
  erfassung TEXT NOT NULL,
  stufe INTEGER,
  empfangen_am TEXT NOT NULL,
  PRIMARY KEY (instanz_id, bundesland, kennung, klasse, datum)
);
CREATE INDEX meldung_tag_ort ON meldung_tag (bundesland, kennung, klasse, datum);

CREATE TABLE meldung_stunde (
  instanz_id TEXT NOT NULL,
  bundesland TEXT NOT NULL,
  kennung TEXT NOT NULL,
  klasse TEXT NOT NULL,
  datum TEXT NOT NULL,
  stunde INTEGER NOT NULL,
  fach TEXT NOT NULL,
  status TEXT NOT NULL,
  fachfremd INTEGER,
  FOREIGN KEY (instanz_id, bundesland, kennung, klasse, datum)
    REFERENCES meldung_tag (instanz_id, bundesland, kennung, klasse, datum) ON DELETE CASCADE
);
CREATE INDEX meldung_stunde_ort ON meldung_stunde (bundesland, kennung, klasse, datum);
CREATE INDEX meldung_stunde_tag ON meldung_stunde (instanz_id, bundesland, kennung, klasse, datum);

CREATE TABLE widerspruch (
  id INTEGER PRIMARY KEY,
  bundesland TEXT NOT NULL,
  kennung TEXT NOT NULL,
  klasse TEXT NOT NULL,
  datum TEXT NOT NULL,
  instanz_a TEXT NOT NULL,
  instanz_b TEXT NOT NULL,
  erkannt_am TEXT NOT NULL
);

CREATE TABLE protokoll (
  id INTEGER PRIMARY KEY,
  zeit TEXT NOT NULL,
  instanz_id TEXT,
  pfad TEXT NOT NULL,
  code INTEGER NOT NULL,
  bytes INTEGER NOT NULL
)
