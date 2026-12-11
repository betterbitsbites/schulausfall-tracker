"""Einfache Anfragebegrenzung im Speicher (gleitendes Fenster, je Prozess)."""
import threading
import time
from collections import defaultdict, deque

_lock = threading.Lock()
_treffer: dict[str, deque] = defaultdict(deque)


def erlaubt(schluessel: str, max_anzahl: int, fenster_s: int, jetzt: float | None = None) -> bool:
    jetzt = time.monotonic() if jetzt is None else jetzt
    with _lock:
        q = _treffer[schluessel]
        while q and q[0] <= jetzt - fenster_s:
            q.popleft()
        if len(q) >= max_anzahl:
            return False
        q.append(jetzt)
        return True


def leeren() -> None:
    with _lock:
        _treffer.clear()
