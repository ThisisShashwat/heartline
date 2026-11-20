"""`combine`: the tables of one subject each, as the redacted index has them (T081), are the table
of all of them. Three subjects of ten heartbeats 10 s apart, a different start each."""

import duckdb
import pytest

from factories import heartbeat
from heartline.cohort.table import build_cohort_table, combine
from heartline.durations.base import EngineParams
from heartline.features.groups import all_features
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

PARAMS = EngineParams()
STARTS = {"ann": 1_700_000_000.0, "bob": 1_700_100_000.0, "cy": 1_700_200_000.0}


def database(names):
    con = duckdb.connect()
    migrate(con)
    for name in names:
        rows = [heartbeat(time=STARTS[name] + 10 * n) for n in range(10)]
        insert_batch(con, create_import(con, name, "hackatime-export"), name, rows)
    return con


def one_table_each(names):
    return [build_cohort_table(database([name]), PARAMS, []) for name in names]


def test_the_tables_of_one_subject_each_are_the_table_of_all_of_them():
    together = build_cohort_table(database(["ann", "bob", "cy"]), PARAMS, [])
    combined = combine(one_table_each(["ann", "bob", "cy"]))
    assert combined == together


def test_the_rows_are_in_subject_name_order_whatever_the_order_given():
    combined = combine(one_table_each(["cy", "ann", "bob"]))
    assert combined.values("subject") == ["ann", "bob", "cy"]


def test_a_table_alone_is_itself():
    (only,) = one_table_each(["bob"])
    assert combine([only]) == only


def test_no_table_is_refused():
    with pytest.raises(ValueError, match="no table to combine"):
        combine([])


def test_tables_over_different_columns_are_refused():
    plain = build_cohort_table(database(["ann"]), PARAMS, [])
    with_features = build_cohort_table(database(["bob"]), PARAMS, all_features()[:1])
    with pytest.raises(ValueError, match="different columns"):
        combine([plain, with_features])
