"""The values of one subject's row of the cohort table (backlog T078, docs/cohort.md).

Everything is computed over the heartbeats the scope and the window of `params` leave, the way the
engines, the sessionizer and the flags narrow them, and each part is the one the per-subject
command uses: the engines' credit tables (`durations.report.credit_tables`), the sessionizer's
table (`sessions.sessionize.sessionized`), a session's credit (`sessions.metrics.session_credit`),
the feature table (`features.assemble.chunked_feature_table`) and each flag's evidence
(`flags.evaluate.flag_evidence`). A subject with no heartbeats there has zeros and NULLs.
"""

from collections.abc import Mapping
from dataclasses import replace
from typing import NamedTuple

import duckdb

from heartline.cohort.columns import (
    FLAG_CREDIT_ENGINE,
    PERCENTILES,
    credited_name,
    flag_credited_name,
    flag_sessions_name,
    percentile_name,
)
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.durations.report import credit_tables, subject_relation
from heartline.durations.scoped import quote_identifier, scoped_rows, text
from heartline.features.assemble import chunked_feature_table
from heartline.features.registry import Feature
from heartline.flags.evaluate import flag_evidence
from heartline.flags.registry import Flag
from heartline.sessions.metrics import session_credit
from heartline.sessions.sessionize import sessionized


class FlagCount(NamedTuple):
    rows: int  # pieces of evidence
    sessions: int  # sessions that hold at least one
    credited_s: float  # the credit of `FLAG_CREDIT_ENGINE` inside those sessions


Overrides = Mapping[str, Mapping[str, float]]
"""A flag id to the parameter values that replace its defaults (`flags.thresholds`)."""


def subject_values(
    con: duckdb.DuckDBPyConnection,
    subject: str,
    params: EngineParams,
    features: list[Feature],
    flags: list[Flag],
    threshold_s: float,
    overrides: Overrides | None = None,
) -> dict[str, object]:
    """The value of every column of the cohort table but `subject` and `label`, by column name.
    `params` must have a time zone that exists (`durations.base.check_zone`)."""
    ungrouped = replace(params, group_by=())
    with subject_relation(con, subject) as relation:
        values = _facts(con, relation, params)
        with (
            sessionized(con, relation, ungrouped, threshold_s) as members,
            credit_tables(con, relation, list(ENGINES), ungrouped) as credits,
        ):
            values["sessions"] = _session_count(con, members)
            values |= _engine_totals(credits)
            counts = _flag_counts(
                con, relation, members, credits, flags, params, threshold_s, overrides
            )
            values |= _flag_columns(counts)
        values |= _percentiles(con, relation, subject, params, features, threshold_s)
    return values


def subject_flag_counts(
    con: duckdb.DuckDBPyConnection,
    subject: str,
    params: EngineParams,
    flags: list[Flag],
    threshold_s: float,
    overrides: Overrides | None = None,
) -> dict[str, FlagCount]:
    """What `flags` found in one subject, by flag id: the same numbers `subject_values` puts in
    the cohort table, from only what they need (the sessions and one engine's credit)."""
    ungrouped = replace(params, group_by=())
    with (
        subject_relation(con, subject) as relation,
        sessionized(con, relation, ungrouped, threshold_s) as members,
        credit_tables(con, relation, [FLAG_CREDIT_ENGINE], ungrouped) as credits,
    ):
        return _flag_counts(con, relation, members, credits, flags, params, threshold_s, overrides)


def _facts(
    con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams
) -> dict[str, object]:
    day = f"CAST(to_timestamp(time) AT TIME ZONE {text(params.tz)} AS DATE)"
    sql = (
        f"SELECT count(*), min(time), max(time), count(DISTINCT {day}) "
        f"FROM ({scoped_rows(relation, params)})"
    )
    keys = ("heartbeats", "first_time", "last_time", "active_days")
    (row,) = con.sql(sql).fetchall()
    return dict(zip(keys, row, strict=True))


def _session_count(con: duckdb.DuckDBPyConnection, members: str) -> int:
    ((count,),) = con.sql(
        f"SELECT count(DISTINCT session) FROM {quote_identifier(members)}"
    ).fetchall()
    return count


def _engine_totals(credits: dict[str, duckdb.DuckDBPyRelation]) -> dict[str, float]:
    totals = {}
    for name, table in credits.items():
        ((total,),) = table.aggregate("coalesce(sum(credit_s), 0.0)").fetchall()
        totals[credited_name(name)] = total
    return totals


def _flag_counts(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    members: str,
    credits: dict[str, duckdb.DuckDBPyRelation],
    flags: list[Flag],
    params: EngineParams,
    threshold_s: float,
    overrides: Overrides | None,
) -> dict[str, FlagCount]:
    """For each flag its pieces of evidence, the sessions that hold one (the evidence's `seq` is a
    heartbeat of the session, or the first of it) and the credit inside those sessions."""
    table = con.table(members)
    inside = {
        n: credit for n, (credit, _) in session_credit(table, credits[FLAG_CREDIT_ENGINE]).items()
    }
    settings = [flag.settings((overrides or {}).get(flag.id)) for flag in flags]
    counts = {}
    with flag_evidence(con, relation, flags, settings, params, threshold_s) as found:
        for flag, evidence in zip(flags, found, strict=True):
            hit = _sessions_with(evidence, table)
            ((rows,),) = evidence.aggregate("count(*)").fetchall()
            counts[flag.id] = FlagCount(rows, len(hit), sum(inside.get(s, 0.0) for s in hit))
    return counts


def _flag_columns(counts: dict[str, FlagCount]) -> dict[str, object]:
    values: dict[str, object] = {}
    for flag_id, count in counts.items():
        values[flag_sessions_name(flag_id)] = count.sessions
        values[flag_credited_name(flag_id)] = count.credited_s
    return values


def _sessions_with(
    evidence: duckdb.DuckDBPyRelation, members: duckdb.DuckDBPyRelation
) -> list[int]:
    joined = evidence.set_alias("e").join(members.set_alias("m"), "e.seq = m.seq")
    return [session for (session,) in joined.aggregate("m.session", "m.session").fetchall()]


def _percentiles(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    subject: str,
    params: EngineParams,
    features: list[Feature],
    threshold_s: float,
) -> dict[str, float | None]:
    """The median and the 90th percentile of each feature over the subject's sessions. A feature
    that is NULL for a session leaves that session out of its own percentile."""
    if not features:
        return {}
    wanted = {
        percentile_name(
            feature.name, suffix
        ): f"quantile_cont({quote_identifier(feature.name)}, {share})"
        for feature in features
        for suffix, share in PERCENTILES
    }
    aggregates = ", ".join(f"{sql} AS {quote_identifier(name)}" for name, sql in wanted.items())
    with chunked_feature_table(con, relation, subject, params, features, threshold_s) as table:
        (row,) = table.aggregate(aggregates).fetchall()
    return dict(zip(wanted, row, strict=True))
