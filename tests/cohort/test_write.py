"""The cohort table written as JSON and as Parquet reads back as the table (T078)."""

import json

import duckdb
import pytest

from factories import heartbeat
from heartline import __version__
from heartline.cohort.table import build_cohort_table
from heartline.cohort.write import (
    check_target,
    render_json,
    write_file,
    write_json,
    write_parquet,
)
from heartline.durations.base import EngineParams
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch

START = 1_700_000_000.0


@pytest.fixture
def table(con):
    for subject, offset in (("a", 0), ("b", 86_400 * 3)):
        import_id = create_import(con, subject, "hackatime-export")
        rows = [heartbeat(time=START + offset + 10 * n, is_write=n % 2 == 0) for n in range(40)]
        insert_batch(con, import_id, subject, rows)
    return build_cohort_table(con, EngineParams(tz="Asia/Kolkata"), labels={"a": "x", "b": None})


def test_the_json_reads_back_as_the_table(table):
    loaded = json.loads(render_json(table))
    names = [column["name"] for column in loaded["columns"]]
    assert names == [column.name for column in table.columns]
    assert [column["dtype"] for column in loaded["columns"]] == [c.dtype for c in table.columns]
    assert [column["definition"] for column in loaded["columns"]] == [
        c.definition for c in table.columns
    ]
    assert [[row[name] for name in names] for row in loaded["rows"]] == [
        list(row) for row in table.rows
    ]


def test_the_json_says_what_made_it(table):
    loaded = json.loads(render_json(table))
    assert loaded["tz"] == "Asia/Kolkata"
    assert loaded["scope"] == "all"
    assert loaded["window"] is None
    assert loaded["session_threshold_s"] == 900.0
    assert loaded["heartline_version"] == __version__
    assert loaded["feature_version"] == table.feature_version


def test_an_open_end_of_the_window_is_null_in_the_json(con):
    import_id = create_import(con, "a", "hackatime-export")
    insert_batch(con, import_id, "a", [heartbeat(time=START)])
    window = EngineParams(window=(START - 1, float("inf")))
    loaded = json.loads(render_json(build_cohort_table(con, window)))
    assert loaded["window"] == [START - 1, None]


def test_a_null_is_null_and_not_a_missing_key(table):
    rows = json.loads(render_json(table))["rows"]
    assert rows[1]["label"] is None
    assert all(set(row) == set(rows[0]) for row in rows)


def read_back(path):
    with duckdb.connect() as con:
        described = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{path.as_posix()}')")
        types = [(name, kind) for name, kind, *_ in described.fetchall()]
        rows = con.execute(f"SELECT * FROM read_parquet('{path.as_posix()}')").fetchall()
        meta = dict(
            con.execute(
                f"SELECT decode(key), decode(value) FROM parquet_kv_metadata('{path.as_posix()}')"
            ).fetchall()
        )
    return types, rows, meta


def test_the_parquet_reads_back_as_the_table(table, tmp_path):
    path = tmp_path / "cohort.parquet"
    write_parquet(table, path)
    types, rows, _ = read_back(path)
    assert types == [(column.name, column.dtype) for column in table.columns]
    assert [list(row) for row in rows] == [list(row) for row in table.rows]


def test_the_parquet_says_what_made_it(table, tmp_path):
    path = tmp_path / "cohort.parquet"
    write_parquet(table, path)
    meta = read_back(path)[2]
    assert meta["tz"] == "Asia/Kolkata"
    assert meta["scope"] == "all"
    assert meta["session_threshold_s"] == "900.0"
    assert meta["heartline_version"] == __version__
    assert meta["feature_version"] == table.feature_version
    described = json.loads(meta["columns"])
    assert [column["name"] for column in described] == [c.name for c in table.columns]


def test_a_file_that_exists_is_not_replaced_unless_asked(table, tmp_path):
    path = tmp_path / "cohort.parquet"
    path.write_bytes(b"mine")
    with pytest.raises(ValueError, match="exists; pass --overwrite"):
        write_parquet(table, path)
    assert path.read_bytes() == b"mine"
    write_parquet(table, path, overwrite=True)
    assert read_back(path)[1]


def test_a_missing_directory_is_refused_before_anything_is_written(table, tmp_path):
    with pytest.raises(ValueError, match="no directory"):
        write_parquet(table, tmp_path / "nowhere" / "cohort.parquet")
    assert list(tmp_path.iterdir()) == []


def test_a_json_file_is_the_rendered_table_and_a_newline_as_utf_8(table, tmp_path):
    path = tmp_path / "cohort.json"
    write_json(table, path)
    assert path.read_bytes() == (render_json(table) + "\n").encode("utf-8")


def test_a_json_file_that_exists_is_not_replaced_unless_asked(table, tmp_path):
    path = tmp_path / "cohort.json"
    path.write_bytes(b"mine")
    with pytest.raises(ValueError, match="exists; pass --overwrite"):
        write_json(table, path)
    assert path.read_bytes() == b"mine"
    write_json(table, path, overwrite=True)
    assert json.loads(path.read_text(encoding="utf-8"))["rows"]


def test_a_missing_directory_is_refused_for_json_too(table, tmp_path):
    with pytest.raises(ValueError, match="no directory"):
        write_json(table, tmp_path / "nowhere" / "cohort.json")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name", ["cohort.json", "cohort.JSON", "cohort.parquet", "c.Parquet"])
def test_the_name_picks_the_format(table, tmp_path, name):
    path = tmp_path / name
    write_file(table, path)
    if path.suffix.lower() == ".json":
        assert json.loads(path.read_text(encoding="utf-8"))["rows"]
    else:
        assert read_back(path)[1]


@pytest.mark.parametrize("name", ["cohort", "cohort.csv", "cohort.json.bak", "json", ".json"])
def test_a_name_that_is_neither_is_refused_and_nothing_is_written(table, tmp_path, name):
    with pytest.raises(ValueError, match=r"end its name in \.json or \.parquet"):
        write_file(table, tmp_path / name)
    assert list(tmp_path.iterdir()) == []


def test_check_target_gives_every_refusal_before_a_table_exists(tmp_path):
    check_target(tmp_path / "a.json")
    check_target(tmp_path / "a.parquet")
    (tmp_path / "taken.json").write_bytes(b"mine")
    with pytest.raises(ValueError, match="exists; pass --overwrite"):
        check_target(tmp_path / "taken.json")
    check_target(tmp_path / "taken.json", overwrite=True)
    with pytest.raises(ValueError, match="no directory"):
        check_target(tmp_path / "nowhere" / "a.json")
    with pytest.raises(ValueError, match=r"\.json or \.parquet"):
        check_target(tmp_path / "a.txt")
