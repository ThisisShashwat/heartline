"""`flag_evidence` hands out each flag's evidence as a relation, so that a caller can count and join
it in SQL (T078). `build_flag_report` is made of it, so what it shows is what the report counts.

The subject is the two sessions of `test_shared_rows`: 60 heartbeats 10 s apart, then 40 of them
130 s apart after a gap of 2,000 s.
"""

import pytest

from flags.test_shared_rows import put_two_sessions, temp_tables
from heartline.durations.base import EngineParams
from heartline.durations.report import subject_relation
from heartline.flags.evaluate import build_flag_report, flag_evidence
from heartline.flags.registry import Flag
from heartline.flags.rules import all_flags, get_flag


def evidence_of(con, flags, params=None, threshold_s=900.0):
    """Every flag's evidence rows, fetched while the block is open."""
    settings = [flag.settings() for flag in flags]
    with (
        subject_relation(con, "me") as relation,
        flag_evidence(
            con, relation, flags, settings, params or EngineParams(), threshold_s
        ) as found,
    ):
        return [relation_rows.fetchall() for relation_rows in found]


def test_each_relation_has_the_rows_the_report_counts(con, store):
    put_two_sessions(store)
    flags = all_flags()
    rows = evidence_of(con, flags)
    report = build_flag_report(con, "me", None, EngineParams(), limit=1000)
    assert [len(found) for found in rows] == [result.count for result in report.results]
    assert any(rows), "the comparison would be empty"


def test_the_rows_are_the_reports_evidence(con, store):
    put_two_sessions(store)
    flags = [get_flag("metronomic_cadence"), get_flag("gaps_just_above_cap")]
    rows = evidence_of(con, flags)
    report = build_flag_report(con, "me", [flag.id for flag in flags], EngineParams(), limit=50)
    for found, result in zip(rows, report.results, strict=True):
        shown = [(e.seq, e.start_time, e.end_time, e.value, e.detail) for e in result.evidence]
        assert sorted(found) == sorted(shown)


def test_the_shared_table_is_gone_when_the_block_ends(con, store):
    put_two_sessions(store)
    evidence_of(con, all_flags())
    assert temp_tables(con) == []


def test_a_threshold_that_is_not_positive_is_refused(con, store):
    put_two_sessions(store)
    with pytest.raises(ValueError, match="session threshold must be a positive number"):
        evidence_of(con, all_flags(), threshold_s=0.0)


def test_a_flag_that_returns_other_columns_is_refused_by_name(con, store):
    put_two_sessions(store)
    odd = Flag(
        "odd_columns",
        "Heartbeats that are odd.",
        "Heartbeats are odd for many innocent reasons.",
        (),
        "SELECT seq FROM {rows}",
    )
    with pytest.raises(ValueError, match="flag odd_columns returns"):
        evidence_of(con, [odd])
