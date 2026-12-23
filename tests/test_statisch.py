import json
import os
import re
from datetime import date


from tracker import statisch
from tracker.views_public import zeitraeume

from .test_public import client_mit_daten  # noqa: F401  (Fixture)


def _alle_links(ziel):
    for wurzel, _d, dateien in os.walk(ziel):
        for d in dateien:
            if d.endswith(".html"):
                with open(os.path.join(wurzel, d), encoding="utf-8") as f:
                    yield from re.findall(r'href="([^"]+)"', f.read())


def test_export_erzeugt_seiten_ohne_parameter(app, client_mit_daten, tmp_path):  # noqa: F811
    ziel = tmp_path / "www"
    n = statisch.exportieren(app, str(ziel))
    z = zeitraeume(date.today())
    assert n > 8 * len(z) * 2 * 2
    for datei in ("index.html", "stattgefunden/index.html", "teilnehmer/index.html", "methodik/index.html",
                  "impressum/index.html", "auswertung/stufe/index.html", "static/style.css",
                  f"auswertung/schule/{z[0][0]}/stattgefunden/index.html"):
        assert (ziel / datei).is_file(), datei
    # interne Links: keine Abfrage-Parameter, jedes Ziel existiert als Datei
    intern = {h for h in _alle_links(ziel) if h.startswith("/")}
    assert intern and not [h for h in intern if "?" in h]
    for h in intern:
        pfad = ziel / h.split("#")[0].lstrip("/")
        assert pfad.is_file() or (pfad / "index.html").is_file(), h
    # Inhalt wie live: Schule mit Namen, JSON mit Zeilen
    html = (ziel / "auswertung/schule/index.html").read_text()
    assert "Musterschule" in html and "Verwaltung" not in html and "<form" not in html
    d = json.loads((ziel / statisch.json_link("gesamt", statisch.laufendes_halbjahr(date.today()))[1:]).read_text())
    assert d["gruppe"] == "gesamt" and d["zeilen"]
    assert "geheim@example.org" not in "".join(p.read_text(errors="ignore") for p in ziel.rglob("*.html"))


def test_export_ersetzt_altes_ziel(app, tmp_path):
    ziel = tmp_path / "www"
    (ziel / "alt").mkdir(parents=True)
    (ziel / "alt" / "x.html").write_text("alt")
    statisch.exportieren(app, str(ziel))
    assert not (ziel / "alt").exists() and (ziel / "index.html").is_file()
    assert not (tmp_path / "www.neu").exists() and not (tmp_path / "www.alt").exists()


def test_live_seiten_unveraendert(client_mit_daten):  # noqa: F811
    html = client_mit_daten.get("/auswertung/stufe?zeitraum=2026-12").get_data(as_text=True)
    assert '<form method="get" class="auswahl">' in html and "/auswertung/schule?zeitraum=2026-12" in html


def test_cli(app, tmp_path):
    r = app.test_cli_runner().invoke(args=["statisch", str(tmp_path / "w")])
    assert r.exit_code == 0 and "Dateien nach" in r.output
    assert (tmp_path / "w" / "index.html").is_file()


def test_laufendes_halbjahr():
    assert statisch.laufendes_halbjahr(date(2026, 12, 24)) == "2026-1"
    assert statisch.laufendes_halbjahr(date(2027, 3, 1)) == "2026-2"
    assert statisch.laufendes_halbjahr(date(2027, 8, 1)) == "2027-1"
