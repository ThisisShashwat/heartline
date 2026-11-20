"""The Parquet export, read back with a separate DuckDB connection.

Two sessions for the subject `me`, from 09:00:00 UTC on Tuesday 14 November 2023 (the default
threshold of 900 s):

    session 0:  0 /a.py p1 (a 20 character prompt on an app heartbeat), 30 /b.py p1, 90 /a.py p1
    session 1:  3600 /c.py p1, one heartbeat

Session 0, three heartbeats and two gaps of 30 and 60 s:
  wall 90 s; Hackatime, WakaTime and Wakapi credit both gaps in full: 90 s each; the 50th percentile
  of 30 and 60 is 45; one prompt of 20 characters; 2 switches (a to b, b to a) in 90 s is 2 x 60 /
  90 = 4/3 per minute, and 1 of the 2 goes back to an entity already seen; 2 entities; starts at
  09:00 UTC on a Tuesday, no night, one clock hour of 24.
Session 1: one instant at 10:00, so wall 0, no gaps, no switches.
"""

import json
from contextlib import closing

import duckdb
import pytest

from factories import heartbeat
from features.evaluation import NINE
from heartline import __version__
from heartline.durations.base import EngineParams
from heartline.features import assemble
from heartline.features.assemble import META_COLUMNS
from heartline.features.export import export_features
from heartline.features.groups import all_columns, all_features, timing
from heartline.features.registry import fingerprint

META_TYPES = ["VARCHAR", "BIGINT", "DOUBLE", "DOUBLE", "VARCHAR", "VARCHAR"]


@pytest.fixture
def stored(con, store):
    store(
        [
            heartbeat(
                time=NINE, entity="/a.py", type="app", category="coding", ai_prompt_length=20
            ),
            heartbeat(time=NINE + 30, entity="/b.py"),
            heartbeat(time=NINE + 90, entity="/a.py"),
            heartbeat(time=NINE + 3600, entity="/c.py"),
        ]
    )
    return con


def read(path):
    """The names, types, rows (as dicts) and key-value metadata of a Parquet file."""
    source = f"read_parquet('{path}')"
    with closing(duckdb.connect()) as con:
        columns = con.sql(f"DESCRIBE SELECT * FROM {source}").fetchall()
        rows = con.sql(f"SELECT * FROM {source} ORDER BY session_id").fetchall()
        pairs = f"SELECT decode(key), decode(value) FROM parquet_kv_metadata('{path}')"
        meta = dict(con.sql(pairs).fetchall())
    names = [name for name, *_ in columns]
    return (
        names,
        [kind for _, kind, *_ in columns],
        [dict(zip(names, r, strict=True)) for r in rows],
        meta,
    )


@pytest.fixture
def exported(stored, tmp_path):
    path = tmp_path / "features.parquet"
    done = export_features(stored, "me", path, EngineParams())
    return done, *read(path.as_posix())


def test_the_columns_are_the_meta_columns_and_then_every_feature_with_its_type(exported):
    _, names, types, _, _ = exported
    features = all_features()
    assert names == [*META_COLUMNS, *(f.name for f in features)]
    assert types == [*META_TYPES, *(f.dtype for f in features)]


def test_one_row_per_session_with_the_identity_columns(exported):
    done, _, _, rows, _ = exported
    assert (done.sessions, done.subject, done.features) == (2, "me", len(all_features()))
    version = fingerprint(all_features(), all_columns())
    assert [r["subject"] for r in rows] == ["me", "me"]
    assert [r["session_id"] for r in rows] == [0, 1]
    assert [(r["start_time"], r["end_time"]) for r in rows] == [
        (NINE, NINE + 90),
        (NINE + 3600, NINE + 3600),
    ]
    assert {r["feature_version"] for r in rows} == {version} == {done.feature_version}
    assert {r["heartline_version"] for r in rows} == {__version__}


def test_the_values_are_the_ones_worked_out_by_hand(exported):
    _, _, _, rows, _ = exported
    first, second = rows
    assert first["heartbeats"] == 3
    assert first["wall_s"] == 90.0
    assert [first[f"credited_s_{e}"] for e in ("hackatime", "wakatime", "wakapi")] == [90.0] * 3
    assert first["gap_p50_s"] == 45.0
    assert (first["prompt_count"], first["prompt_length_max"]) == (1, 20)
    assert first["entity_switches_per_min"] == pytest.approx(4 / 3)
    assert (first["revisit_rate"], first["distinct_entities"]) == (0.5, 2)
    assert (first["start_hour_local"], first["start_weekday_local"]) == (9.0, 2)
    assert (first["night_share"], first["active_hours_fraction"]) == (0.0, 1 / 24)
    assert (second["heartbeats"], second["wall_s"], second["gap_p50_s"]) == (1, 0.0, None)
    assert second["start_hour_local"] == 10.0


def test_the_file_says_which_definitions_made_it(exported):
    done, _, _, _, meta = exported
    assert meta["feature_version"] == done.feature_version
    assert meta["heartline_version"] == __version__
    assert (meta["session_threshold_s"], meta["tz"], meta["scope"]) == ("900.0", "UTC", "all")
    described = json.loads(meta["features"])
    assert [d["name"] for d in described] == [f.name for f in all_features()]
    assert described[0] == {
        "name": "heartbeats",
        "version": 1,
        "dtype": "BIGINT",
        "definition": "The number of heartbeats in the session.",
    }


def test_a_feature_list_narrows_the_columns(stored, tmp_path):
    path = tmp_path / "one.parquet"
    export_features(stored, "me", path, EngineParams(), features=timing.FEATURES[:1])
    names, _, rows, meta = read(path.as_posix())
    assert names == [*META_COLUMNS, "heartbeats"]
    assert [r["heartbeats"] for r in rows] == [3, 1]
    assert [d["name"] for d in json.loads(meta["features"])] == ["heartbeats"]


def test_the_zone_and_the_threshold_are_in_the_numbers_and_in_the_metadata(stored, tmp_path):
    path = tmp_path / "kolkata.parquet"
    params = EngineParams(tz="Asia/Kolkata")
    export_features(stored, "me", path, params, threshold_s=30.0)
    _, _, rows, meta = read(path.as_posix())
    # At 30 s the gap of 60 splits session 0 in two (0 and 30 stay together), and 09:00 UTC is
    # 14:30 in Kolkata.
    assert [r["heartbeats"] for r in rows] == [2, 1, 1]
    assert rows[0]["start_hour_local"] == 14.5
    assert (meta["tz"], meta["session_threshold_s"]) == ("Asia/Kolkata", "30.0")


def test_a_file_that_exists_is_not_replaced_unless_asked(stored, tmp_path):
    path = tmp_path / "features.parquet"
    path.write_bytes(b"not parquet")
    with pytest.raises(ValueError, match="exists; pass --overwrite"):
        export_features(stored, "me", path, EngineParams())
    assert path.read_bytes() == b"not parquet"
    export_features(stored, "me", path, EngineParams(), overwrite=True)
    assert read(path.as_posix())[2][0]["heartbeats"] == 3


@pytest.mark.parametrize(
    ("subject", "params", "threshold", "message"),
    [
        ("nobody", EngineParams(), 900.0, "no heartbeats for subject 'nobody'"),
        ("me", EngineParams(scope="nope"), 900.0, "unknown scope 'nope'"),
        ("me", EngineParams(tz="Mars/Olympus"), 900.0, "unknown time zone 'Mars/Olympus'"),
        ("me", EngineParams(), 0.0, "session threshold must be a positive number"),
    ],
)
def test_a_wrong_choice_is_refused_and_nothing_is_written(
    stored, tmp_path, subject, params, threshold, message
):
    path = tmp_path / "features.parquet"
    with pytest.raises(ValueError, match=message):
        export_features(stored, subject, path, params, threshold)
    assert not path.exists()


def test_a_missing_directory_is_refused(stored, tmp_path):
    with pytest.raises(ValueError, match="no directory"):
        export_features(stored, "me", tmp_path / "nope" / "f.parquet", EngineParams())


def test_the_only_subject_is_used_when_none_is_named(stored, tmp_path):
    done = export_features(stored, None, tmp_path / "f.parquet", EngineParams())
    assert done.subject == "me"


def test_a_file_written_in_slices_of_one_session_is_the_same_file(
    stored, tmp_path, monkeypatch, exported
):
    # The export computes a subject's sessions a slice at a time (T076); a slice of one heartbeat
    # puts each of the two sessions in a slice of its own.
    monkeypatch.setattr(assemble, "SLICE_HEARTBEATS", 1)
    cut, real = [], assemble._slices
    monkeypatch.setattr(assemble, "_slices", lambda *args: cut.append(real(*args)) or cut[-1])
    path = tmp_path / "sliced.parquet"
    export_features(stored, "me", path, EngineParams())
    assert cut == [[(0, 0), (1, 1)]]
    _, names, types, rows, meta = exported
    assert read(path.as_posix()) == (names, types, rows, meta)
    assert stored.execute("SELECT count(*) FROM duckdb_tables() WHERE temporary").fetchone() == (0,)
