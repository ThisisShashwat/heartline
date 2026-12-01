"""Where each flag found evidence, subject by subject (T080).

Three subjects of two sessions each, 3,000 s apart (more than the 900 s threshold), ten heartbeats
10 s apart in a session, so Hackatime credits 9 gaps of 10 s, 90 s, inside each:

- `a`: the first session's heartbeats were all received two days late (`late_arrival`): ten pieces
  of evidence, one session, 90 s.
- `b`: both sessions were: twenty pieces, two sessions, 180 s.
- `c`: neither: nothing.

The numbers of the twelve subjects of the cohort fixture are held to the cohort table and to
`build_flag_report`.
"""

import json

import pytest

from factories import heartbeat
from heartline.cohort.evidence import as_dict, build_evidence_table, evidence_columns
from heartline.cohort.table import build_cohort_table
from heartline.durations.base import EngineParams
from heartline.flags.evaluate import build_flag_report
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags, get_flag
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch

PARAMS = EngineParams()
START = 1_700_000_000.0
LATE = 172_800  # two days, more than late_arrival's default of one


def session(start, late):
    return [
        heartbeat(time=start + 10 * n, created_at=start + 10 * n + LATE if late else None)
        for n in range(10)
    ]


@pytest.fixture
def three(con):
    shapes = {"a": (True, False), "b": (True, True), "c": (False, False)}
    for subject, (first, second) in shapes.items():
        rows = session(START, first) + session(START + 3_000, second)
        insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)
    return con


def counts(table, subject, flag_id="late_arrival"):
    (found,) = [item for item in table.subjects if item.subject == subject]
    return tuple(found.counts[flag_id])


def test_the_counts_worked_out_by_hand(three):
    table = build_evidence_table(three, PARAMS, ["late_arrival"])
    assert counts(table, "a") == (10, 1, 90.0)
    assert counts(table, "b") == (20, 2, 180.0)
    assert counts(table, "c") == (0, 0, 0.0)


def test_by_default_the_subjects_are_in_name_order(three):
    assert [s.subject for s in build_evidence_table(three, PARAMS).subjects] == ["a", "b", "c"]


def test_a_flag_id_sorts_by_the_sessions_with_its_evidence_then_the_pieces(three):
    table = build_evidence_table(three, PARAMS, sort="late_arrival")
    assert [s.subject for s in table.subjects] == ["b", "a", "c"]
    assert table.sort == "late_arrival"


def test_a_column_sorts_numbers_largest_first_and_text_in_order(three):
    def order(sort):
        return [s.subject for s in build_evidence_table(three, PARAMS, sort=sort).subjects]

    assert order("flag_late_arrival_rows") == ["b", "a", "c"]
    assert order("flag_late_arrival_credited_s") == ["b", "a", "c"]
    assert order("flag_late_arrival_sessions") == ["b", "a", "c"]
    assert order("subject") == ["a", "b", "c"]
    assert order("label") == ["a", "b", "c"]  # no subject has one: by name


def test_a_label_sorts_the_subjects_without_one_last(three):
    labels = {"a": None, "b": "x", "c": "w"}
    table = build_evidence_table(three, PARAMS, labels=labels, sort="label")
    assert [s.subject for s in table.subjects] == ["c", "b", "a"]


def test_a_tie_is_broken_by_subject_name(three):
    # future_time has nothing in any subject, so every one ties and the names decide
    table = build_evidence_table(three, PARAMS, sort="future_time")
    assert [s.subject for s in table.subjects] == ["a", "b", "c"]


@pytest.mark.parametrize(
    "sort", ["nope", "late_arrival,future_time", "late_arrival future_time", "rank", "total"]
)
def test_an_unknown_sort_is_refused_and_says_what_can_be_given(three, sort):
    with pytest.raises(ValueError, match=r"cannot sort by .*give one flag id \(.*\) or one column"):
        build_evidence_table(three, PARAMS, sort=sort)


def test_a_flag_that_was_not_asked_for_cannot_be_sorted_by(three):
    with pytest.raises(ValueError, match="cannot sort by 'late_arrival'"):
        build_evidence_table(three, PARAMS, ["future_time"], sort="late_arrival")


def test_no_column_combines_two_flags_and_none_is_a_rank():
    ids = [flag.id for flag in all_flags()]
    for column in evidence_columns(all_flags()):
        named = [i for i in ids if i in column.name or i in column.definition]
        assert len(named) <= 1, (column.name, named)
        assert column.name not in ("rank", "score", "total", "total_flags")


def test_the_columns_are_the_subject_and_label_and_three_for_each_flag():
    flags = [get_flag("late_arrival"), get_flag("future_time")]
    names = [c.name for c in evidence_columns(flags)]
    assert names == [
        "subject",
        "label",
        "flag_late_arrival_rows",
        "flag_late_arrival_sessions",
        "flag_late_arrival_credited_s",
        "flag_future_time_rows",
        "flag_future_time_sessions",
        "flag_future_time_credited_s",
    ]


def test_each_flag_comes_with_its_caveat_and_the_sentence_that_it_is_not_a_verdict(three):
    table = build_evidence_table(three, PARAMS)
    assert table.note == NOT_A_VERDICT
    assert [info.id for info in table.flags] == [flag.id for flag in all_flags()]
    for info, flag in zip(table.flags, all_flags(), strict=True):
        assert (info.description, info.caveat) == (flag.description, flag.caveat)
        assert (info.role, info.unit, info.look_next) == (flag.role, flag.unit, flag.look_next)
        assert info.settings == flag.settings()


def test_a_parameter_that_is_changed_is_used_and_shown(three):
    overrides = {"late_arrival": {"min_lag_s": 10 * LATE}}
    table = build_evidence_table(three, PARAMS, ["late_arrival"], overrides=overrides)
    assert [counts(table, s) for s in "abc"] == [(0, 0, 0.0)] * 3
    assert table.flags[0].settings == {"min_lag_s": 10 * LATE}
    cohort = build_cohort_table(three, PARAMS, [], overrides=overrides)
    assert cohort.values("flag_late_arrival_sessions") == [0, 0, 0]
    assert build_cohort_table(three, PARAMS, []).values("flag_late_arrival_sessions") == [1, 2, 0]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"nope": {}}, "unknown flag 'nope'"),
        ({"late_arrival": {"nope": 1.0}}, "has no parameter nope"),
        ({"late_arrival": {"min_lag_s": -1.0}}, "min_lag_s must be from"),
    ],
)
def test_an_override_a_flag_refuses_is_refused_before_a_subject_is_read(con, overrides, message):
    with pytest.raises(ValueError, match=message):
        build_evidence_table(con, PARAMS, overrides=overrides)
    with pytest.raises(ValueError, match=message):
        build_cohort_table(con, PARAMS, [], overrides=overrides)


def test_a_flag_that_does_not_exist_a_zone_and_a_threshold_are_refused(three):
    with pytest.raises(ValueError, match="unknown flag 'nope'"):
        build_evidence_table(three, PARAMS, ["nope"])
    with pytest.raises(ValueError, match="unknown time zone"):
        build_evidence_table(three, EngineParams(tz="Mars/Base"))
    with pytest.raises(ValueError, match="positive number"):
        build_evidence_table(three, PARAMS, threshold_s=0.0)
    with pytest.raises(ValueError, match="labels for subjects with no heartbeats: 'z'"):
        build_evidence_table(three, PARAMS, labels={"z": "x"})


def test_a_subject_the_window_leaves_nothing_of_has_zeros_for_every_flag(three):
    window = EngineParams(window=(START + 1e8, START + 2e8))
    table = build_evidence_table(three, window)
    assert len(table.subjects) == 3
    for item in table.subjects:
        assert [tuple(c) for c in item.counts.values()] == [(0, 0, 0.0)] * len(all_flags())


def test_the_json_is_plain_data_with_the_sentence_and_the_caveats(three):
    loaded = json.loads(
        json.dumps(as_dict(build_evidence_table(three, PARAMS, sort="late_arrival")))
    )
    assert loaded["note"] == NOT_A_VERDICT
    assert loaded["sort"] == "late_arrival"
    assert [f["id"] for f in loaded["flags"]] == [flag.id for flag in all_flags()]
    assert all(f["caveat"] for f in loaded["flags"])
    assert [(f["role"], f["unit"], f["look_next"]) for f in loaded["flags"]] == [
        (flag.role, flag.unit, flag.look_next) for flag in all_flags()
    ]
    first = loaded["subjects"][0]
    assert first["subject"] == "b"
    assert first["flags"]["late_arrival"] == {"rows": 20, "sessions": 2, "credited_s": 180.0}
    assert [c["name"] for c in loaded["columns"]][:2] == ["subject", "label"]


def test_the_counts_of_the_twelve_subjects_are_the_cohort_tables(big, table):
    evidence = build_evidence_table(big, PARAMS)
    names = table.values("subject")
    assert [s.subject for s in evidence.subjects] == names
    assert [s.label for s in evidence.subjects] == table.values("label")
    for flag in all_flags():
        sessions = {s.subject: s.counts[flag.id].sessions for s in evidence.subjects}
        credit = {s.subject: s.counts[flag.id].credited_s for s in evidence.subjects}
        assert [sessions[n] for n in names] == table.values(f"flag_{flag.id}_sessions")
        assert [credit[n] for n in names] == pytest.approx(
            table.values(f"flag_{flag.id}_credited_s")
        )


def test_the_pieces_of_evidence_are_what_the_flag_report_counts(big, table):
    evidence = build_evidence_table(big, PARAMS)
    seen = 0
    for item in evidence.subjects:
        report = build_flag_report(big, item.subject, None, PARAMS, limit=0)
        for result in report.results:
            assert item.counts[result.flag.id].rows == result.count
            seen += result.count
    assert seen, "the comparison would be empty"
