"""Statischer Export der öffentlichen Seiten (Ansatz B, Issue #3).

Erzeugt aus der laufenden Datenbank HTML und JSON, die ein beliebiger Webserver oder Dienst für statische
Seiten ausliefert; die App selbst muss dann nicht im Internet stehen. Gleiche Seiten wie live, aber ohne
Abfrage-Parameter:

    /                                       Übersicht (laufendes Halbjahr, Vertretung zählt als Ausfall)
    /stattgefunden/                         dasselbe, Vertretung zählt als stattgefunden
    /auswertung/<gruppe>/                   laufendes Halbjahr
    /auswertung/<gruppe>/<zeitraum>/<vertretung>/      zeitraum: JJJJ-MM oder JJJJ-1|2
    /api/v2/auswertung/<gruppe>/<zeitraum>/<vertretung>.json
    /teilnehmer/, /methodik/, /impressum/, /datenschutz/, /static/…

Filter nach Schule und Stufe gibt es nur live; nach Schule und Stufe gruppiert ist alles enthalten.
Die Seiten setzen voraus, dass der Export im Wurzelverzeichnis der Domain liegt."""
import os
import shutil
from datetime import date

from flask import Flask

from . import auswertung as aw

VERTRETUNG = ("ausfall", "stattgefunden")
ENVIRON = {"REMOTE_ADDR": "192.0.2.1", "tracker.statisch": "1"}  # nie im Verwaltungsnetz: kein Menüpunkt


def link(gruppe: str, zeitraum: str | None, vertretung: str = "ausfall") -> str:
    return f"/auswertung/{gruppe}/{zeitraum}/{vertretung}/" if zeitraum else f"/auswertung/{gruppe}/"


def json_link(gruppe: str, zeitraum: str, vertretung: str = "ausfall") -> str:
    return f"/api/v2/auswertung/{gruppe}/{zeitraum}/{vertretung}.json"


def laufendes_halbjahr(heute: date) -> str:
    von, _ = aw.halbjahr(heute)
    return f"{von.year}-1" if von.month == 8 else f"{von.year - 1}-2"


def exportieren(app: Flask, ziel: str, heute: date | None = None) -> int:
    """Export nach `ziel` (wird ersetzt). Rückgabe: Anzahl der Dateien."""
    from .views_public import zeitraeume
    heute = heute or date.today()
    ziel = os.path.abspath(ziel)
    neu = ziel + ".neu"
    shutil.rmtree(neu, ignore_errors=True)
    os.makedirs(neu)
    client = app.test_client()
    anzahl = 0

    def holen(url: str, datei: str) -> None:
        nonlocal anzahl
        r = client.get(url, environ_base=ENVIRON)
        if r.status_code != 200:
            raise RuntimeError(f"{url}: HTTP {r.status_code}")
        pfad = os.path.join(neu, datei.lstrip("/"))
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "wb") as f:
            f.write(r.get_data())
        anzahl += 1

    holen("/", "index.html")
    holen("/?vertretung=stattgefunden", "stattgefunden/index.html")
    for seite in ("teilnehmer", "methodik", "impressum", "datenschutz"):
        holen(f"/{seite}", f"{seite}/index.html")
    aktuell = laufendes_halbjahr(heute)
    for gruppe in aw.GRUPPEN:
        holen(f"/auswertung/{gruppe}?zeitraum={aktuell}", f"{link(gruppe, None)}index.html")
        for z, _text in zeitraeume(heute):
            for v in VERTRETUNG:
                holen(f"/auswertung/{gruppe}?zeitraum={z}&vertretung={v}", f"{link(gruppe, z, v)}index.html")
                holen(f"/api/v2/auswertung/{gruppe}?zeitraum={z}&vertretung={v}", json_link(gruppe, z, v))
    shutil.copytree(app.static_folder, os.path.join(neu, "static"))
    anzahl += len(os.listdir(app.static_folder))
    alt = ziel + ".alt"
    shutil.rmtree(alt, ignore_errors=True)
    if os.path.exists(ziel):
        os.rename(ziel, alt)
    os.rename(neu, ziel)
    shutil.rmtree(alt, ignore_errors=True)
    return anzahl
