"""Why two engines disagree: their credit tables joined by heartbeat (architecture.md section 7.3).

For each pair of outcomes (Hackatime `capped`, WakaTime `joined`) it counts the heartbeats and adds
up what each engine credited, so the difference in the totals is traced to the rule that causes it.
Runs ungrouped: grouped Hackatime pairs gaps differently from the global order.
"""

from typing import NamedTuple

import duckdb

from heartline.durations.base import DurationEngine, EngineParams, server_integer, timeout_of
from heartline.durations.registry import get_engine

ABSENT = None  # an outcome of None means the engine has no row for that heartbeat
WHAT_HAPPENED = {
    "first": "started a chain",
    "joined": "credited the whole gap",
    "capped": "credited the timeout instead of the longer gap",
    "dropped": "credited nothing for the long gap",
    "split": "cut the duration here",
    ABSENT: "left the heartbeat out",
}
AGGREGATES = (
    "a.outcome AS outcome_a, b.outcome AS outcome_b, count(*) AS heartbeats, "
    "coalesce(sum(a.credit_s), 0.0) AS credit_a_s, coalesce(sum(b.credit_s), 0.0) AS credit_b_s"
)


class Pair(NamedTuple):
    outcome_a: str | None
    outcome_b: str | None
    heartbeats: int
    credit_a_s: float
    credit_b_s: float

    @property
    def difference_s(self) -> float:
        """What B credited minus what A credited, for these heartbeats."""
        return self.credit_b_s - self.credit_a_s


class Side(NamedTuple):
    engine: str
    fidelity: str
    timeout_s: float
    credited_s: float


class Comparison(NamedTuple):
    a: Side
    b: Side
    pairs: list[Pair]  # the biggest difference first


def compare(
    con: duckdb.DuckDBPyConnection, relation: str, name_a: str, name_b: str, params: EngineParams
) -> Comparison:
    """`relation` holds one subject's heartbeats. A `timeout_s` in `params` applies to both."""
    if params.group_by:
        raise ValueError("compare runs ungrouped, drop group_by")
    engines = get_engine(name_a), get_engine(name_b)
    credits = [engine.credits(con, relation, params) for engine in engines]
    return compare_credits(engines, credits, params)


def compare_credits(
    engines: tuple[DurationEngine, DurationEngine],
    credits: list[duckdb.DuckDBPyRelation],
    params: EngineParams,
) -> Comparison:
    """`compare` over credit tables that are built already, `credits[0]` of `engines[0]` and so on.
    A caller that compares one engine with several others builds each table once (T076a). Only the
    columns `seq`, `credit_s` and `outcome` are read."""
    tables = [table.set_alias(alias) for table, alias in zip(credits, "ab", strict=True)]
    joined = tables[0].join(tables[1], "a.seq = b.seq", how="outer")
    pairs = [Pair(*row) for row in joined.aggregate(AGGREGATES).fetchall()]
    pairs.sort(
        key=lambda pair: (
            -abs(pair.difference_s),
            -pair.heartbeats,
            str(pair.outcome_a),
            str(pair.outcome_b),
        )
    )
    credited = [
        sum(getattr(pair, field) for pair in pairs) for field in ("credit_a_s", "credit_b_s")
    ]
    sides = [
        Side(engine.name, engine.fidelity, timeout_of(engine, params), total)
        for engine, total in zip(engines, credited, strict=True)
    ]
    return Comparison(*sides, pairs)


def explain(comparison: Comparison, pair: Pair) -> str:
    """One sentence on what each engine did with these heartbeats."""
    a, b = comparison.a.engine, comparison.b.engine
    if pair.outcome_a == pair.outcome_b:
        return f"both {WHAT_HAPPENED[pair.outcome_a]}"
    return f"{a} {WHAT_HAPPENED[pair.outcome_a]}, {b} {WHAT_HAPPENED[pair.outcome_b]}"


def comparison_dict(subject: str, comparison: Comparison) -> dict:
    """The JSON of `heartline durations compare --json`: each engine's total and, for every pair of
    outcomes, the heartbeats, the credit of each side and the sentence that says why."""

    def side(entry: Side) -> dict:
        return {
            "engine": entry.engine,
            "fidelity": entry.fidelity,
            "timeout_s": entry.timeout_s,
            "credited_s": entry.credited_s,
            "server_s": server_integer(entry.credited_s),
        }

    return {
        "subject": subject,
        "a": side(comparison.a),
        "b": side(comparison.b),
        "pairs": [
            {
                "outcome_a": pair.outcome_a,
                "outcome_b": pair.outcome_b,
                "heartbeats": pair.heartbeats,
                "credit_a_s": pair.credit_a_s,
                "credit_b_s": pair.credit_b_s,
                "difference_s": pair.difference_s,
                "explanation": explain(comparison, pair),
            }
            for pair in comparison.pairs
        ],
    }
