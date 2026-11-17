"""Builders for test data. Everything here is synthetic."""

from heartline.model.heartbeat import Heartbeat

DEFAULTS = {
    "source_format": "hackatime-export",
    "time": 1_700_000_000.0,
    "entity": "/src/app.py",
    "type": "file",
    "category": "coding",
    "project": "demo",
    "language": "Python",
    "is_write": False,
}


def heartbeat(**overrides) -> Heartbeat:
    """A valid heartbeat. Override any field, and pass None to drop a default."""
    return Heartbeat(**{**DEFAULTS, **overrides})
