"""Where the time between heartbeats goes: a histogram of the gaps, the longest ones, and for each
engine how many gaps it did not credit in full and how many seconds that cost (backlog T027).

A gap is the time between two consecutive heartbeats of the scope and window (the chain every
engine measures). Bins are upper-inclusive, so a gap of exactly 120 s is in `(60, 120]`: the last
bin Hackatime credits in full. The engine figures come from each engine's own credit table, so for
Wakapi, which leaves some heartbeats out before measuring, its chain and its gap count are its own.
"""

from dataclasses import dataclass, replace
from importlib.resources import files

import duckdb

from heartline.durations.base import EngineParams, timeout_of
from heartline.durations.registry import ENGINES, get_engine
from heartline.durations.report import resolve_subject, subject_relation
from heartline.durations.scoped import double, scoped_rows

# Upper edges of the bins in seconds. The engines' timeouts (120, 600 and 900 s) are edges.
EDGES = (0, 1, 5, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 10_800)
DEFAULT_TOP = 10


@dataclass(frozen=True)
class Bin:
    low: float | None  # exclusive; None for the first bin, which is exactly 0 s
    high: float | None  # inclusive; None for the last, which is everything above the last edge
    gaps: int
    seconds: float  # the gaps' own total
    share: float  # of all gaps


@dataclass(frozen=True)
class LongGap:
    start: float  # the heartbeat before
    end: float  # the heartbeat that ends the gap
    gap_s: float
    project_before: str | None
    project_after: str | None


@dataclass(frozen=True)
class EngineGaps:
    name: str
    fidelity: str
    timeout_s: float
    gaps: int  # in this engine's chain
    at_or_above: int  # gaps of at least the timeout
    short_of_full: int  # gaps the engine credits less than all of
    lost_s: float  # what those gaps are short by, together

    @property
    def at_or_above_share(self) -> float | None:
        return self.at_or_above / self.gaps if self.gaps else None


@dataclass(frozen=True)
class GapReport:
    subject: str
    gaps: int
    bins: list[Bin]
    longest: list[LongGap]  # longest first
    engines: list[EngineGaps]


def build_gap_report(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    engine_names: list[str] | None,
    params: EngineParams,
    top: int = DEFAULT_TOP,
) -> GapReport:
    """Every engine of `engine_names` (all when None) over the same heartbeats.

    Raises ValueError for anything the user chose wrongly: engine, scope, subject.
    """
    engines = [get_engine(name) for name in dict.fromkeys(engine_names or ENGINES)]
    ungrouped = replace(params, group_by=())
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        template = files("heartline.sessions").joinpath("sql/gaps.sql").read_text("utf-8")
        gaps = con.sql(template.format(scoped=scoped_rows(relation, ungrouped)))
        counts = _bins(gaps)
        longest = _longest(gaps, top)
        per_engine = [_engine(con, relation, engine, ungrouped) for engine in engines]
    total = sum(count for count, _ in counts.values())
    return GapReport(subject, total, _fill(counts, total), longest, per_engine)


def _bins(gaps: duckdb.DuckDBPyRelation) -> dict[int, tuple[int, float]]:
    """Per bin number: gaps and their seconds. Bin 0 is a gap of 0 s, bin n is
    `(EDGES[n - 1], EDGES[n]]` and the last is above the last edge. A bin with no gap is absent."""
    branches = " ".join(f"WHEN gap_s <= {edge} THEN {n}" for n, edge in enumerate(EDGES))
    expression = f"CASE {branches} ELSE {len(EDGES)} END"
    rows = gaps.aggregate(f"{expression} AS bin, count(*), sum(gap_s)", "bin").fetchall()
    return {bin_: (count, seconds) for bin_, count, seconds in rows}


def _fill(counts: dict[int, tuple[int, float]], total: int) -> list[Bin]:
    """Every bin in order, the empty ones too, so reports of different subjects line up."""
    bins = []
    for n in range(len(EDGES) + 1):
        gaps, seconds = counts.get(n, (0, 0.0))
        low = None if n == 0 else EDGES[n - 1]
        high = EDGES[n] if n < len(EDGES) else None
        bins.append(Bin(low, high, gaps, seconds, gaps / total if total else 0.0))
    return bins


def _longest(gaps: duckdb.DuckDBPyRelation, top: int) -> list[LongGap]:
    ordered = gaps.order('gap_s DESC, "end" DESC, seq DESC').limit(top)
    return [
        LongGap(start, end, gap_s, *projects)
        for start, end, gap_s, *projects, _ in ordered.fetchall()
    ]


def _engine(con, relation: str, engine, params: EngineParams) -> EngineGaps:
    timeout = timeout_of(engine, params)
    credits = engine.credits(con, relation, params).filter("gap_s IS NOT NULL")
    ((count, above, short, lost),) = credits.aggregate(
        "count(*), "
        f"count(*) FILTER (WHERE gap_s >= {double(timeout)}), "
        "count(*) FILTER (WHERE credit_s < gap_s), "
        "coalesce(sum(gap_s - credit_s), 0.0)"
    ).fetchall()
    return EngineGaps(engine.name, engine.fidelity, timeout, count, above, short, lost)


def as_dict(report: GapReport) -> dict:
    """The JSON of `heartline gaps --json`."""
    return {
        "subject": report.subject,
        "gaps": report.gaps,
        "bins": [_bin_dict(bin_) for bin_ in report.bins],
        "longest": [_long_dict(gap) for gap in report.longest],
        "engines": [_engine_dict(used) for used in report.engines],
    }


def _bin_dict(bin_: Bin) -> dict:
    return {
        "low_s": bin_.low,
        "high_s": bin_.high,
        "gaps": bin_.gaps,
        "seconds": bin_.seconds,
        "share": bin_.share,
    }


def _long_dict(gap: LongGap) -> dict:
    return {
        "start": gap.start,
        "end": gap.end,
        "gap_s": gap.gap_s,
        "project_before": gap.project_before,
        "project_after": gap.project_after,
    }


def _engine_dict(used: EngineGaps) -> dict:
    return {
        "engine": used.name,
        "fidelity": used.fidelity,
        "timeout_s": used.timeout_s,
        "gaps": used.gaps,
        "at_or_above": used.at_or_above,
        "at_or_above_share": used.at_or_above_share,
        "short_of_full": used.short_of_full,
        "lost_s": used.lost_s,
    }
