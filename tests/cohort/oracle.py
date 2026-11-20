"""What a subject's row of the cohort table must be, worked out through the per-subject builders
(`durations.report.build_report`, `sessions.metrics.build_session_report`, `feature_table`,
`build_flag_report`) and plain Python, never through `heartline.cohort`."""

from bisect import bisect_right
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from heartline.durations.registry import ENGINES
from heartline.durations.report import build_report, subject_relation
from heartline.durations.scoped import scoped_rows
from heartline.features.assemble import feature_table
from heartline.flags.evaluate import build_flag_report
from heartline.sessions.metrics import build_session_report

EVERYTHING = 10**9  # a flag limit that shows all the evidence


def quantile(values: list[float], share: float) -> float | None:
    """The linear interpolation between closest ranks that DuckDB's `quantile_cont` uses, None for
    no values."""
    ranked = sorted(values)
    if not ranked:
        return None
    position = share * (len(ranked) - 1)
    low = int(position)
    high = min(low + 1, len(ranked) - 1)
    return ranked[low] + (ranked[high] - ranked[low]) * (position - low)


def facts(con, subject, params):
    with subject_relation(con, subject) as relation:
        times = [
            time
            for (time,) in con.sql(f"SELECT time FROM ({scoped_rows(relation, params)})").fetchall()
        ]
    zone = ZoneInfo(params.tz)
    days = {datetime.fromtimestamp(time, zone).date() for time in times}
    return {
        "heartbeats": len(times),
        "first_time": min(times, default=None),
        "last_time": max(times, default=None),
        "active_days": len(days),
    }


def feature_values(con, subject, params, features, threshold_s):
    with subject_relation(con, subject) as relation:
        found = feature_table(con, relation, subject, params, features, threshold_s)
        names = found.columns
        rows = [dict(zip(names, row, strict=True)) for row in found.fetchall()]
    values = {}
    for feature in features:
        present = [row[feature.name] for row in rows if row[feature.name] is not None]
        values[f"{feature.name}_p50"] = quantile(present, 0.5)
        values[f"{feature.name}_p90"] = quantile(present, 0.9)
    return values


def flag_values(con, subject, params, threshold_s):
    """Per flag, by the start time of each piece of evidence: the sessions it falls in and the
    Hackatime credit inside them."""
    report = build_session_report(con, subject, ["hackatime"], params, threshold_s)
    starts = [session.start for session in report.sessions]
    flags = build_flag_report(con, subject, None, params, EVERYTHING, threshold_s=threshold_s)
    values = {}
    for result in flags.results:
        assert result.count == len(result.evidence)
        hit = {bisect_right(starts, row.start_time) - 1 for row in result.evidence}
        assert all(0 <= session < len(starts) for session in hit)
        values[f"flag_{result.flag.id}_sessions"] = len(hit)
        values[f"flag_{result.flag.id}_credited_s"] = sum(
            report.sessions[session].credited_s["hackatime"] for session in hit
        )
    return values


def expected_values(con, subject, params, features, threshold_s):
    """Every column of the row but `subject` and `label`."""
    report = build_session_report(con, subject, None, params, threshold_s)
    values = facts(con, subject, params)
    values["sessions"] = len(report.sessions)
    for name in ENGINES:
        values[f"credited_s_{name}"] = build_report(con, subject, name, params).total.credited_s
    values |= feature_values(con, subject, params, features, threshold_s)
    values |= flag_values(con, subject, params, threshold_s)
    return values


def same(actual, expected):
    if expected is None or actual is None:
        return actual is expected
    return actual == pytest.approx(expected, rel=1e-9, abs=1e-9)


def assert_row(actual: dict, expected: dict):
    """Every expected column is in `actual` with the same value (floats to a billionth, because
    a sum is added in another order), and `actual` has no column more."""
    assert set(actual) == set(expected)
    wrong = {k: (actual[k], v) for k, v in expected.items() if not same(actual[k], v)}
    assert not wrong, f"(actual, expected) differ for {wrong}"
