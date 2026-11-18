"""The engines heartline knows. The CLI's `--engine` choices come from here."""

from heartline.durations.base import DurationEngine
from heartline.durations.hackatime import Hackatime
from heartline.durations.wakapi import Wakapi
from heartline.durations.wakatime import WakaTime

ENGINES: dict[str, DurationEngine] = {
    engine.name: engine for engine in (Hackatime(), WakaTime(), Wakapi())
}


def get_engine(name: str) -> DurationEngine:
    try:
        return ENGINES[name]
    except KeyError:
        raise ValueError(f"unknown engine {name!r}, available: {', '.join(ENGINES)}") from None
