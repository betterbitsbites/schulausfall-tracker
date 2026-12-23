"""Einfache Anfragebegrenzung im Speicher (gleitendes Fenster, je Prozess).

Höchstens MAX_SCHLUESSEL Schlüssel: Abgelaufene werden zuerst entfernt, danach die am längsten
unbenutzten. So wächst der Speicher bei vielen Absendern (Adressen, Instanzen) nicht unbegrenzt."""
import threading
import time
from collections import OrderedDict, deque

MAX_SCHLUESSEL = 10_000
_lock = threading.Lock()
_treffer: "OrderedDict[str, tuple[deque, int]]" = OrderedDict()  # Schlüssel -> (Zeitpunkte, Fenster)


def _aufraeumen(jetzt: float) -> None:
    for k in [k for k, (q, f) in _treffer.items() if not q or q[-1] <= jetzt - f]:
        del _treffer[k]
    while len(_treffer) > MAX_SCHLUESSEL:
        _treffer.popitem(last=False)


def erlaubt(schluessel: str, max_anzahl: int, fenster_s: int, jetzt: float | None = None) -> bool:
    jetzt = time.monotonic() if jetzt is None else jetzt
    with _lock:
        q, _ = _treffer.get(schluessel, (deque(), fenster_s))
        _treffer[schluessel] = (q, fenster_s)
        _treffer.move_to_end(schluessel)
        while q and q[0] <= jetzt - fenster_s:
            q.popleft()
        if len(q) >= max_anzahl:
            return False
        q.append(jetzt)
        if len(_treffer) > MAX_SCHLUESSEL:
            _aufraeumen(jetzt)
        return True


def anzahl_schluessel() -> int:
    with _lock:
        return len(_treffer)


def leeren() -> None:
    with _lock:
        _treffer.clear()
