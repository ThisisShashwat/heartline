"""Thresholds from an optional `heartline.toml` (backlog T044).

```toml
[sessions]
threshold_s = 900       # the gap that ends a session, for the session flags

[flags.future_time]     # one table per flag id, one number per parameter
tolerance_s = 600
```

This module checks the shape of the file. Whether a flag or a parameter exists, and whether a value
is in the parameter's range, is checked when the flags run (`Flag.settings`), so the two kinds of
mistake are reported by the code that knows about them.
"""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

DEFAULT_FILE = Path("heartline.toml")


@dataclass(frozen=True)
class Thresholds:
    # flag id -> parameter -> value
    flags: dict[str, dict[str, float]] = field(default_factory=dict)
    session_threshold_s: float | None = None

    def threshold(self, asked: float | None) -> float:
        """The gap that ends a session: the one asked for, else the file's, else the default."""
        if asked is not None:
            return asked
        return DEFAULT_THRESHOLD_S if self.session_threshold_s is None else self.session_threshold_s


def thresholds_for(config: Path | None) -> Thresholds:
    """The thresholds of `config`, or of `./heartline.toml` when it exists, else none."""
    path = config or (DEFAULT_FILE if DEFAULT_FILE.exists() else None)
    return Thresholds() if path is None else load_thresholds(path)


def load_thresholds(path: Path) -> Thresholds:
    """The thresholds in the TOML file `path`. Raises ValueError, naming the file, for text that is
    not TOML, a section or key this version does not know, or a value that is not a number."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"cannot read {path}: {error.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, RecursionError) as error:
        raise ValueError(f"{path} is not valid TOML: {error}") from None
    try:
        return parse_thresholds(data)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None


def parse_thresholds(data: dict) -> Thresholds:
    unknown = sorted(set(data) - {"sessions", "flags"})
    if unknown:
        raise ValueError(f"unknown section {', '.join(unknown)} (known: sessions, flags)")
    sessions = _table(data, "sessions")
    unknown = sorted(set(sessions) - {"threshold_s"})
    if unknown:
        raise ValueError(f"unknown key {', '.join(unknown)} in [sessions] (known: threshold_s)")
    threshold = _number(sessions["threshold_s"], "sessions.threshold_s") if sessions else None
    tables = _table(data, "flags")
    flags = {}
    for flag_id in tables:
        values = _table(tables, flag_id)
        flags[flag_id] = {
            name: _number(value, f"flags.{flag_id}.{name}") for name, value in values.items()
        }
    return Thresholds(flags, threshold)


def _table(parent: dict, key: str) -> dict:
    value = parent.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be a table of its own, got {value!r}")
    return value


def _number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{where} must be a number, got {value!r}")
    return float(value)
