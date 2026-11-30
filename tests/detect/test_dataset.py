"""A labelled table of sessions from a Parquet export or from a database (T084).

`runs` is one subject with eight runs of ten minutes: even runs are `autonomous` and odd ones
`human`. Each holds one session of ten heartbeats 10 s apart, except `r7`, whose single heartbeat
is a session with no gaps (every gap feature is NULL, so NaN here).
"""

import json

import duckdb
import numpy as np
import pytest

from factories import heartbeat
from heartline.detect.dataset import (
    IDENTITY,
    NOT_FEATURES,
    Dataset,
    LeakageError,
    from_database,
    load_parquet,
)
from heartline.detect.split import Group
from heartline.durations.base import EngineParams
from heartline.features.export import export_features
from heartline.features.groups import all_columns, all_features
from heartline.features.labels import RunWindow
from heartline.features.registry import fingerprint
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch

PARAMS = EngineParams()
START = 1_700_000_000.0
RUN = 600.0


def windows(label=lambda n: "autonomous" if n % 2 == 0 else "human"):
    return [
        RunWindow(f"r{n}", label(n), "v1", START + n * RUN, START + (n + 1) * RUN) for n in range(8)
    ]


def put_runs(con, subject="s"):
    rows = []
    for n in range(8):
        beats = 1 if n == 7 else 10
        rows += [heartbeat(time=START + n * RUN + 10 * k) for k in range(beats)]
    insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)


def put_subjects(con, names):
    for subject in names:
        rows = [heartbeat(time=START + 10 * k) for k in range(10)]
        insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)


def write_labels(path, text):
    path.write_text(f"subject,label\n{text}", encoding="utf-8")
    return path


@pytest.fixture
def runs(con, tmp_path):
    put_runs(con)
    path = tmp_path / "runs.parquet"
    export_features(con, "s", path, PARAMS, windows=windows())
    return path


def test_a_run_export_is_loaded_with_its_features_labels_and_groups(runs):
    data = load_parquet(runs)
    features = all_features()
    assert data.names == tuple(f.name for f in features)
    assert data.versions == tuple(f.version for f in features)
    assert data.fingerprint == fingerprint(features, all_columns())
    assert data.sessions == 8
    assert data.values.shape == (8, len(features))
    assert data.labels == ("autonomous", "human") * 4
    assert data.groups["run_id"] == tuple(f"r{n}" for n in range(8))
    assert data.groups["subject"] == ("s",) * 8


def test_a_value_the_table_leaves_empty_is_nan_and_a_number_is_a_number(runs):
    data = load_parquet(runs)
    gap = data.values[:, data.names.index("gap_p50_s")]
    assert gap[:7].tolist() == [10.0] * 7
    assert np.isnan(gap[7])  # one heartbeat has no gap
    assert data.values[0, data.names.index("heartbeats")] == 10


def test_the_runs_are_groups_with_a_label_and_a_number_of_sessions(runs):
    assert load_parquet(runs).by_group("run_id") == {
        f"r{n}": Group("autonomous" if n % 2 == 0 else "human", 1) for n in range(8)
    }


def test_a_group_whose_sessions_have_two_labels_is_refused(runs):
    with pytest.raises(ValueError, match="of subject 's' have two labels"):
        load_parquet(runs).by_group("subject")


def test_a_column_the_table_does_not_have_is_refused():
    data = Dataset(("a",), (1,), "f", np.zeros((2, 1)), ("x", "y"), {})
    with pytest.raises(ValueError, match="no run_id column to group by: it has none"):
        data.by_group("run_id")


def test_an_export_without_runs_has_no_label_and_is_refused(con, tmp_path):
    put_runs(con)
    path = tmp_path / "plain.parquet"
    export_features(con, "s", path, PARAMS)
    with pytest.raises(ValueError, match=r"has no label column.*--runs"):
        load_parquet(path)


def test_sessions_without_a_label_are_refused_and_counted(con, tmp_path):
    put_runs(con)
    path = tmp_path / "some.parquet"
    export_features(con, "s", path, PARAMS, windows=windows(lambda n: None if n < 3 else "human"))
    with pytest.raises(ValueError, match="3 of 8 sessions have no label"):
        load_parquet(path)


def test_one_label_is_refused(con, tmp_path):
    put_runs(con)
    path = tmp_path / "one.parquet"
    export_features(con, "s", path, PARAMS, windows=windows(lambda n: "autonomous"))
    with pytest.raises(ValueError, match="one label, 'autonomous'"):
        load_parquet(path)


def test_a_file_that_is_not_there_or_not_parquet_or_not_heartlines_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no file"):
        load_parquet(tmp_path / "nope.parquet")
    text = tmp_path / "text.parquet"
    text.write_text("not parquet", encoding="utf-8")
    with pytest.raises(ValueError, match="cannot be read as a Parquet file"):
        load_parquet(text)
    foreign = tmp_path / "foreign.parquet"
    duckdb.sql("SELECT 1 AS a, 'x' AS label").write_parquet(str(foreign))
    with pytest.raises(ValueError, match="not a feature table of heartline"):
        load_parquet(foreign)


def test_a_feature_the_metadata_lists_and_the_table_lacks_is_refused(runs, tmp_path):
    cut = tmp_path / "cut.parquet"
    info = json.dumps([{"name": "gone", "version": 1}])
    duckdb.sql(
        f"COPY (SELECT label, run_id FROM read_parquet('{runs.as_posix()}')) TO '{cut.as_posix()}'"
        f" (FORMAT parquet, KV_METADATA {{features: '{info}', feature_version: 'abc'}})"
    )
    with pytest.raises(ValueError, match="lacks the feature columns gone"):
        load_parquet(cut)


def test_a_database_gives_each_subjects_sessions_its_subjects_label(con, tmp_path):
    put_subjects(con, ["a", "b", "c"])
    labels = write_labels(tmp_path / "labels.csv", "a,x\nb,y\nc,x\n")
    data = from_database(con, PARAMS, labels)
    assert data.sessions == 3
    assert data.labels == ("x", "y", "x")
    assert data.groups["subject"] == ("a", "b", "c")
    assert "run_id" not in data.groups
    assert data.by_group("subject") == {"a": Group("x", 1), "b": Group("y", 1), "c": Group("x", 1)}
    assert data.names == tuple(f.name for f in all_features())
    assert data.values[:, data.names.index("heartbeats")].tolist() == [10, 10, 10]


def test_a_database_with_an_unlabelled_subject_is_refused_and_names_it(con, tmp_path):
    put_subjects(con, ["a", "b", "c"])
    labels = write_labels(tmp_path / "labels.csv", "a,x\nb,y\n")
    with pytest.raises(ValueError, match="subjects with no label: 'c'"):
        from_database(con, PARAMS, labels)


def test_a_database_with_one_label_is_refused(con, tmp_path):
    put_subjects(con, ["a", "b"])
    labels = write_labels(tmp_path / "labels.csv", "a,x\nb,x\n")
    with pytest.raises(ValueError, match="one label, 'x'"):
        from_database(con, PARAMS, labels)


def test_the_columns_that_are_not_features_are_who_when_and_which_run():
    assert {"subject", "run_id", "label", "start_time", "end_time"} <= NOT_FEATURES
    assert not {feature.name for feature in all_features()} & NOT_FEATURES


@pytest.mark.parametrize(
    "column", ["subject", "run_id", "ai_session", "wakatime_cli", "start_time"]
)
def test_a_table_that_lists_an_identity_column_as_a_feature_is_refused(runs, tmp_path, column):
    named = tmp_path / "named.parquet"
    info = json.dumps([{"name": column, "version": 1}])
    duckdb.sql(
        f"COPY (SELECT label, 1 AS {column} FROM read_parquet('{runs.as_posix()}')) "
        f"TO '{named.as_posix()}' (FORMAT parquet, KV_METADATA {{features: '{info}', "
        "feature_version: 'abc'})"
    )
    with pytest.raises(LeakageError, match=f"{column} cannot be a feature"):
        load_parquet(named)


def test_no_feature_of_the_registry_is_an_identity_column():
    assert not {feature.name for feature in all_features()} & IDENTITY


def test_a_shifted_database_table_has_the_same_features_four_weeks_later(con, tmp_path):
    put_subjects(con, ["a", "b"])
    labels = write_labels(tmp_path / "labels.csv", "a,x\nb,y\n")
    now = from_database(con, PARAMS, labels)
    later = from_database(con, PARAMS, labels, shift_s=28 * 86_400)
    np.testing.assert_array_equal(now.values, later.values)
    assert now.labels == later.labels


def test_shifting_the_table_moves_the_window_with_it(con, tmp_path):
    put_subjects(con, ["a", "b"])
    labels = write_labels(tmp_path / "labels.csv", "a,x\nb,y\n")
    shift = 7 * 86_400
    window = EngineParams(window=(START - 1, START + 1000))
    assert from_database(con, window, labels).sessions == 2
    # The rows are a week later and so is the window: the same two sessions. A window left where it
    # was would hold none of them.
    assert from_database(con, window, labels, shift_s=shift).sessions == 2
