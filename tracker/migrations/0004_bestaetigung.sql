-- Bestätigung des Kontakts einer Instanz per E-Mail (Issue #8). Gespeichert wird nur der Hash des Links.
ALTER TABLE instanz ADD COLUMN kontakt_bestaetigt TEXT;
ALTER TABLE instanz ADD COLUMN bestaetigung_hash TEXT;
ALTER TABLE instanz ADD COLUMN bestaetigung_bis TEXT;
ALTER TABLE instanz ADD COLUMN bestaetigung_gesendet TEXT
