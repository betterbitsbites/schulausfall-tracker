# schulausfall-tracker

Regeln für Menschen und Coding-Agenten. Beschreibung und Betrieb stehen in `README.md`, Weiteres in `docs/`.

## Regeln

- Öffentlich nur Monate und Halbjahre zeigen (auch je Schule, Stufe und Fach), nie einzelne
  Klassen, Tage oder Stunden, weil sich daraus auf einzelne Personen schließen ließe.
- Wünsche und offene Punkte als GitHub-Issues führen, weil sie im Chat verloren gehen.
- Vor dem Abschluss einer Arbeit `python3 harness/gate.py` ausführen, weil eine
  Änderung erst mit bestandenen Prüfungen fertig ist. Es führt die Prüfungen aus
  `harness/gate.json` aus. Gibt es `harness/FAILED`, anhalten und melden, weil dann
  drei Versuche in Folge gescheitert sind und ein Mensch nachsehen muss.
- Regeln nur in `AGENTS.md` und Skills nur in `.agents/skills/` ändern, danach
  `python3 harness/sync.py` ausführen, weil `CLAUDE.md`, `.claude/skills/` und die
  Stop-Hooks in `.claude/settings.json` und `.codex/hooks.json` erzeugt werden und Änderungen dort verloren gehen.

## Entwicklung

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
python3 harness/gate.py    # führt .venv/bin/python -m pytest -q aus
```
