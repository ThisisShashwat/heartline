"""Whole seconds, strictly increasing: how every profile's times become an export's."""

from collections.abc import Iterable, Iterator


def whole_seconds(beats: Iterable[dict], floor: int) -> Iterator[dict]:
    """`beats` with each `time` cut to a whole second and moved to at least one second after the
    one before (the first to at least `floor`), so that no two rows share a time and an import
    keeps every row. A beat is changed in place."""
    last = floor - 1
    for beat in beats:
        beat["time"] = last = max(int(beat["time"]), last + 1)
        yield beat
