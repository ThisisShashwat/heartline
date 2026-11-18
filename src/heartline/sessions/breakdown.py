"""Credited time split by project, language, category, editor, operating system or machine (T025).

Two ways to split a number that engines do not agree on, and the output says which one it is:

- `group`: the engine's own `group_by`. For Hackatime that is R2, `duration_seconds` with a group:
  a gap is measured between two heartbeats of the same group, so a gap that crosses groups belongs
  to nobody and the groups add up to less than the total (or more, when a group's gap spans another
  group's heartbeats). `Breakdown.lost_s` is that difference.
- `owner`: the engine's ungrouped credit table, summed by the column of the heartbeat that is given
  the credit (`owner_seq`). For Hackatime that is `attributed_durations_by`, the later heartbeat of
  each pair, which the tests hold to the vendored query
  (durations/reference/hackatime_attributed.sql). Every gap is credited once, so the rows add up
  to the total.
"""

from dataclasses import dataclass, replace

import duckdb

from heartline.durations.base import EngineParams, server_integer, timeout_of
from heartline.durations.registry import get_engine
from heartline.durations.report import build_report, resolve_subject, subject_relation
from heartline.durations.scoped import quote_identifier

BREAKDOWN_COLUMNS = ("project", "language", "category", "editor", "operating_system", "machine")
GROUP = "group"
OWNER = "owner"
ATTRIBUTIONS = (GROUP, OWNER)

OWNER_RULE = [
    "Each gap goes to the heartbeat the engine gives it to, so the rows add up to the total.",
    "heartbeats is how many heartbeats carry the value.",
]


@dataclass(frozen=True)
class Row:
    value: str | None  # None is the heartbeats that have no value
    heartbeats: int
    credited_s: float
    share: float | None  # of the ungrouped total, None when that is 0

    @property
    def server_s(self) -> int:
        return server_integer(self.credited_s)


@dataclass(frozen=True)
class Breakdown:
    subject: str
    engine: str
    fidelity: str
    timeout_s: float
    by: str
    attribution: str
    rule: list[str]  # what a number means under this attribution, a short sentence a line
    total_s: float  # the engine's credit over all heartbeats, ungrouped
    rows: list[Row]  # most credited first

    @property
    def grouped_s(self) -> float:
        return sum(row.credited_s for row in self.rows)

    @property
    def lost_s(self) -> float:
        """What the split lost: the total less the rows. Negative when the rows add up to more."""
        return self.total_s - self.grouped_s


def build_breakdown(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    engine_name: str,
    by: str,
    attribution: str,
    params: EngineParams,
) -> Breakdown:
    """Raises ValueError for a wrong engine, column, attribution or subject."""
    if by not in BREAKDOWN_COLUMNS:
        raise ValueError(f"cannot break down by {by!r}, available: {', '.join(BREAKDOWN_COLUMNS)}")
    if attribution not in ATTRIBUTIONS:
        raise ValueError(
            f"unknown attribution {attribution!r}, available: {', '.join(ATTRIBUTIONS)}"
        )
    if attribution == GROUP:
        return _grouped(con, subject, engine_name, by, params)
    return _owned(con, subject, engine_name, by, params)


def _grouped(con, subject, engine_name: str, by: str, params: EngineParams) -> Breakdown:
    report = build_report(con, subject, engine_name, replace(params, group_by=(by,)))
    rows = [
        Row(
            values[0],
            total.heartbeats,
            total.credited_s,
            _ratio(total.credited_s, report.total.credited_s),
        )
        for values, total in report.groups
    ]
    return Breakdown(
        report.subject,
        report.engine,
        report.fidelity,
        report.timeout_s,
        by,
        GROUP,
        [report.grouping],
        report.total.credited_s,
        rows,
    )


def _owned(con, subject, engine_name: str, by: str, params: EngineParams) -> Breakdown:
    engine = get_engine(engine_name)
    ungrouped = replace(params, group_by=())
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        credits = engine.credits(con, relation, ungrouped)
        # The total is the credit table's own sum and not the rows', so `lost_s` is a check.
        ((total,),) = credits.aggregate("coalesce(sum(credit_s), 0.0)").fetchall()
        values = con.sql(f"SELECT seq, {quote_identifier(by)} AS value FROM {relation}")
        # Heartbeats are counted under their own value, and credit goes to the owner's value.
        carried = credits.set_alias("c").join(values.set_alias("v"), "c.seq = v.seq")
        counts = dict(carried.aggregate("v.value, count(*)", "v.value").fetchall())
        owned = credits.set_alias("c").join(values.set_alias("o"), "c.owner_seq = o.seq")
        earned = dict(owned.aggregate("o.value, sum(c.credit_s)", "o.value").fetchall())
    rows = [
        Row(value, count, earned.get(value, 0.0), _ratio(earned.get(value, 0.0), total))
        for value, count in counts.items()
    ]
    rows.sort(key=lambda row: (-row.credited_s, row.value is None, row.value or ""))
    return Breakdown(
        subject,
        engine.name,
        engine.fidelity,
        timeout_of(engine, ungrouped),
        by,
        OWNER,
        OWNER_RULE,
        total,
        rows,
    )


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def as_dict(result: Breakdown) -> dict:
    """The JSON of `heartline breakdown --json`."""
    return {
        "subject": result.subject,
        "engine": result.engine,
        "fidelity": result.fidelity,
        "timeout_s": result.timeout_s,
        "by": result.by,
        "attribution": result.attribution,
        "attributions": list(ATTRIBUTIONS),
        "rule": result.rule,
        "total_s": result.total_s,
        "grouped_s": result.grouped_s,
        "lost_s": result.lost_s,
        "rows": [
            {
                "value": row.value,
                "heartbeats": row.heartbeats,
                "credited_s": row.credited_s,
                "server_s": row.server_s,
                "share": row.share,
            }
            for row in result.rows
        ],
    }
