"""Subjects read at once give the table of subjects read one after another (T083a).

`per_subject` is held to what its docstring says with plain functions and a fake connection, and
the two builders to the twelve subjects of the cohort fixture: the table and the evidence with four
workers are the ones with one (floats to a billionth: two runs add a session's floats in the order a
join gives them, `closeness.py`).
"""

import threading
import time

import pytest

from closeness import close
from factories import heartbeat
from heartline.cohort.evidence import as_dict, build_evidence_table
from heartline.cohort.parallel import check_workers, per_subject
from heartline.cohort.table import build_cohort_table
from heartline.durations.base import EngineParams
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch

PARAMS = EngineParams()
NAMES = [f"s{n}" for n in range(8)]


class FakeConnection:
    """What `per_subject` needs of a connection: `cursor()` and `close()`, with a record of each."""

    def __init__(self):
        self.cursors = []

    def cursor(self):
        cursor = FakeCursor(self)
        self.cursors.append(cursor)
        return cursor


class FakeCursor:
    def __init__(self, parent):
        self.parent = parent
        self.closed = False

    def close(self):
        self.closed = True


def as_lists(table):
    return [list(row) for row in table.rows]


@pytest.mark.parametrize("workers", [1, 2, 4, 50])
def test_the_results_are_in_the_order_of_the_names_whoever_finishes_first(workers):
    def work(_, name):
        time.sleep(0.02 * (len(NAMES) - NAMES.index(name)))  # the last name finishes first
        return name.upper()

    assert per_subject(FakeConnection(), NAMES, work, workers) == [n.upper() for n in NAMES]


def test_no_subject_is_no_result_and_no_thread():
    assert per_subject(FakeConnection(), [], lambda *_: 1 / 0, 4) == []


def test_one_worker_uses_the_connection_itself():
    con = FakeConnection()
    seen = per_subject(con, NAMES, lambda handed, _: handed, 1)
    assert all(handed is con for handed in seen)
    assert con.cursors == []


def test_each_subject_has_a_cursor_of_its_own_closed_afterwards():
    con = FakeConnection()
    seen = per_subject(con, NAMES, lambda handed, _: handed, 3)
    assert len({id(handed) for handed in seen}) == len(NAMES)
    assert {id(handed) for handed in seen} == {id(cursor) for cursor in con.cursors}
    assert all(cursor.closed for cursor in con.cursors)


def test_a_cursor_is_closed_when_its_subject_fails():
    con = FakeConnection()

    def work(_, name):
        raise ValueError(name)

    with pytest.raises(ValueError, match=r"^a$"):
        per_subject(con, ["a"], work, 2)
    assert all(cursor.closed for cursor in con.cursors)


def test_the_subjects_running_at_once_are_no_more_than_the_workers():
    running = peak = 0
    lock = threading.Lock()

    def work(_, __):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with lock:
            running -= 1

    per_subject(FakeConnection(), NAMES, work, 3)
    assert peak == 3


def test_an_error_stops_the_subjects_that_have_not_started_and_is_raised():
    ran = []
    second_started = threading.Event()

    def work(_, name):
        ran.append(name)
        if name == "s0":
            second_started.wait(5)
            raise ValueError("s0 failed")
        second_started.set()
        time.sleep(0.3)  # still running when s0 has failed

    with pytest.raises(ValueError, match="s0 failed"):
        per_subject(FakeConnection(), NAMES, work, 2)
    assert sorted(ran) == ["s0", "s1"]  # the two that were running, none of the six after them


def test_when_several_fail_the_first_in_name_order_is_raised():
    first_started = threading.Event()

    def work(_, name):
        if name == "s1":
            first_started.set()
            time.sleep(0.1)  # s2 fails while s1 is still running
            raise ValueError("s1 failed")
        if name == "s2":
            first_started.wait(5)
            raise ValueError("s2 failed")

    with pytest.raises(ValueError, match="s1 failed"):
        per_subject(FakeConnection(), NAMES, work, 4)


@pytest.mark.parametrize("workers", [0, -1, 1.5, True, None, "2"])
def test_a_workers_that_is_not_a_whole_number_of_at_least_one_is_refused(workers):
    with pytest.raises(ValueError, match="workers must be"):
        check_workers(workers)
    with pytest.raises(ValueError, match="workers must be"):
        per_subject(FakeConnection(), NAMES, lambda *_: 1, workers)


@pytest.mark.parametrize("workers", [0, -3])
def test_the_builders_refuse_it_before_any_subject_is_read(con, workers):
    with pytest.raises(ValueError, match="workers must be"):
        build_cohort_table(con, PARAMS, [], workers=workers)
    with pytest.raises(ValueError, match="workers must be"):
        build_evidence_table(con, PARAMS, workers=workers)


def test_the_table_of_four_workers_is_the_table_of_one(big, table):
    again = build_cohort_table(big, PARAMS, workers=4)
    assert again.columns == table.columns
    assert close(as_lists(again), as_lists(table))
    assert again.values("subject") == sorted(again.values("subject")) == table.values("subject")


def test_the_evidence_of_four_workers_is_the_evidence_of_one(big):
    one = as_dict(build_evidence_table(big, PARAMS))
    four = as_dict(build_evidence_table(big, PARAMS, workers=4))
    assert close(four, one)
    assert [s["subject"] for s in four["subjects"]] == sorted(s["subject"] for s in one["subjects"])


def test_the_evidence_sorted_by_a_flag_is_in_the_same_order(big):
    one = build_evidence_table(big, PARAMS, sort="late_arrival")
    four = build_evidence_table(big, PARAMS, sort="late_arrival", workers=3)
    assert [s.subject for s in four.subjects] == [s.subject for s in one.subjects]


def test_more_workers_than_subjects_is_fine(con):
    for subject in ("a", "b"):
        rows = [heartbeat(time=1_700_000_000.0 + 10 * n) for n in range(5)]
        insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)
    table = build_cohort_table(con, PARAMS, [], workers=16)
    assert table.values("subject") == ["a", "b"]
    assert table.values("heartbeats") == [5, 5]


def test_an_error_in_a_subject_is_raised_by_the_builder(con, monkeypatch):
    for subject in ("a", "b", "c"):
        rows = [heartbeat(time=1_700_000_000.0 + 10 * n) for n in range(5)]
        insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)

    def broken(cursor, subject, *rest):
        raise RuntimeError(f"cannot read {subject}")

    monkeypatch.setattr("heartline.cohort.table.subject_values", broken)
    with pytest.raises(RuntimeError, match="cannot read a"):
        build_cohort_table(con, PARAMS, [], workers=4)
    monkeypatch.setattr("heartline.cohort.evidence.subject_flag_counts", broken)
    with pytest.raises(RuntimeError, match="cannot read a"):
        build_evidence_table(con, PARAMS, workers=4)
