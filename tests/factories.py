"""Builders for test data. Everything here is synthetic."""

from itertools import accumulate

from hypothesis import strategies as st

from heartline.model.heartbeat import Heartbeat

EPOCH = 1_700_000_000  # a whole second well inside the accepted time band
TICK = 1024  # generated times are multiples of 1/TICK second, see `dyadic_times`

# Gaps that decide outcomes: a tie, one tick, the timeouts of the three engines (120 s, 600 s and
# 900 s) with a tick either side of Hackatime's, and a gap of three hours.
EDGE_GAPS = (0.0, 1 / TICK, 119.0, 120 - 1 / TICK, 120.0, 120 + 1 / TICK, 600.0, 900.0, 10_800.0)

# Local midnight in Asia/Kolkata (UTC+5:30, no daylight saving) at the start of 15 November 2023,
# which is 18:30:00 UTC on the 14th: 1,700,000,000 (22:13:20 UTC) less 3 h 43 min 20 s.
KOLKATA = "Asia/Kolkata"
KOLKATA_MIDNIGHT = 1_699_986_600
ZONES = ("UTC", KOLKATA, "America/New_York", "Pacific/Auckland")

# Timeouts that are multiples of 1/1024 s keep every sum exact, so engine tests compare with `==`.
TIMEOUTS = st.sampled_from([1 / TICK, 0.5, 60.0, 120.0, 600.0, 900.0])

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


def literal(text: str | None) -> str:
    """A SQL string literal for test text, or NULL."""
    return "NULL" if text is None else "'" + text.replace("'", "''") + "'"


def heartbeat(**overrides) -> Heartbeat:
    """A valid heartbeat. Override any field, and pass None to drop a default."""
    return Heartbeat(**{**DEFAULTS, **overrides})


def dyadic_times(max_offset_s: int = 30 * 86_400) -> st.SearchStrategy[float]:
    """Epoch times that are multiples of 1/1024 s, from `EPOCH` for up to `max_offset_s` seconds.

    At this magnitude (about 2^31) such a time needs 41 of the 53 mantissa bits, so every
    difference and partial sum of them is exact and an engine's total can be compared with `==`
    whatever order it adds in (architecture.md section 7.3, layer 1).
    """
    return st.integers(0, max_offset_s * TICK).map(lambda ticks: EPOCH + ticks / TICK)


def dyadic_gaps() -> st.SearchStrategy[float]:
    """Gaps between heartbeats: the edge cases above, or a multiple of 1/1024 s up to 10 minutes."""
    return st.one_of(st.sampled_from(EDGE_GAPS), st.integers(0, 600 * TICK).map(lambda n: n / TICK))


@st.composite
def heartbeat_lists(draw, max_size: int = 40, projects: tuple = ("demo",)) -> list[Heartbeat]:
    """Heartbeats at dyadic times, in shuffled order, with ties and gaps at every edge.

    Each has its own entity, so none is a duplicate and a store keeps them all. Loaded in list
    order they get shuffled `seq` values, ties included. Each takes a project drawn from
    `projects`, where None is a heartbeat with no project.
    """
    gaps = draw(st.lists(dyadic_gaps(), max_size=max_size))
    times = list(accumulate(gaps, initial=draw(dyadic_times())))[1:]
    names = draw(st.lists(st.sampled_from(projects), min_size=len(times), max_size=len(times)))
    beats = [
        heartbeat(time=time, entity=f"/src/file{n}.py", project=project)
        for n, (time, project) in enumerate(zip(times, names, strict=True))
    ]
    return draw(st.permutations(beats))
