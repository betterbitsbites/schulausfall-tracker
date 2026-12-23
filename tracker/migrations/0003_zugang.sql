-- Abgleich doppelt genutzter Lanis-Zugänge (Issue #9). Gespeichert wird nur HMAC(secret_key, sha256 der Instanz),
-- nie ein Benutzername. Je Instanz ersetzt jeder Abgleich die bisherige Liste.
CREATE TABLE zugang (
  instanz_id TEXT NOT NULL REFERENCES instanz(id) ON DELETE CASCADE,
  schluessel TEXT NOT NULL,
  gemeldet_am TEXT NOT NULL,
  PRIMARY KEY (instanz_id, schluessel)
);
CREATE INDEX zugang_schluessel ON zugang (schluessel)
