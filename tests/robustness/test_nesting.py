"""A value nested a thousand levels deep, where a person's file has none (docs/robustness.md).

Python's JSON encoder and decoder, and `tomllib`, stop with a `RecursionError` at a depth a hostile
file reaches in a few kilobytes. It is not a `ValueError`, so nothing that catches the errors of a
bad file caught it. Each reader below meets the nesting in a different place: a rejected row that
is stored as JSON, an `export_info` that is kept in `imports.meta`, a line of `runs.jsonl`, the
report beside an export, the user agents file and `heartline.toml`.

The depths are the ones Python's own limits make a difference at, and 20,000 for a file that is
nested far beyond them. ijson stops being a fair test far above that, see docs/robustness.md.
"""

import json

import pytest

from heartline.flags.thresholds import load_thresholds
from heartline.ingest.formats.heartline_export import read_meta
from heartline.ingest.formats.wakatime_dump import UserAgentFileError, load_user_agents
from heartline.store.imports import UNSTORABLE
from heartline.transcripts.runs import read_runs
from robustness.imports import check_import

DEPTHS = [100, 900, 1_100, 2_000, 5_000, 20_000]

by_depth = pytest.mark.parametrize("depth", DEPTHS)


def nested_array(depth: int) -> str:
    return "[" * depth + "]" * depth


def nested_object(depth: int) -> str:
    return '{"a":' * depth + "1" + "}" * depth


@by_depth
def test_a_rejected_row_with_a_deep_value_is_stored_and_counted(database, tmp_path, depth):
    path = tmp_path / "deep.json"
    row = '{"time": 1700000000, "entity": "a", "type": "file", "dependencies": '
    path.write_text(f"[{row}{nested_array(depth)}}}]", encoding="utf-8")
    assert check_import(database, path, format="wakatime-cli-json") == "summary"


@by_depth
def test_an_export_info_with_a_deep_value_is_kept_as_far_as_it_can_be(database, tmp_path, depth):
    path = tmp_path / "deep-info.json"
    info = f'{{"total_heartbeats": 0, "deep": {nested_object(depth)}}}'
    path.write_text(f'{{"export_info": {info}, "heartbeats": []}}', encoding="utf-8")
    assert check_import(database, path) == "summary"
    (meta,) = database.execute("SELECT meta FROM imports ORDER BY id DESC LIMIT 1").fetchone()
    info = json.loads(meta)["export_info"]
    assert info == UNSTORABLE or info["total_heartbeats"] == 0


@by_depth
@pytest.mark.parametrize("nested", [nested_array, nested_object])
def test_a_line_of_runs_jsonl_with_a_deep_value_is_a_skipped_line(tmp_path, depth, nested):
    path = tmp_path / "runs.jsonl"
    path.write_text(nested(depth) + "\n", encoding="utf-8")
    found = read_runs(path)
    assert (found.runs, found.skipped) == ([], 1)


@by_depth
@pytest.mark.parametrize("nested", [nested_array, nested_object])
def test_a_report_with_a_deep_value_is_no_reason_to_refuse_the_export(tmp_path, depth, nested):
    export = tmp_path / "out.parquet"
    export.write_bytes(b"PAR1")
    (tmp_path / "out.parquet.report.json").write_text(nested(depth), encoding="utf-8")
    assert isinstance(read_meta(export), dict)


@by_depth
@pytest.mark.parametrize("nested", [nested_array, nested_object])
def test_a_user_agents_file_with_a_deep_value_is_the_documented_error(tmp_path, depth, nested):
    path = tmp_path / "agents.json"
    path.write_text(nested(depth), encoding="utf-8")
    with pytest.raises(UserAgentFileError, match=r"not valid JSON|expected a list"):
        load_user_agents(path)


def test_a_user_agents_file_with_an_integer_of_5000_digits_names_the_file(tmp_path):
    path = tmp_path / "agents.json"
    path.write_text('[{"id": 1' + "0" * 5000 + "}]", encoding="utf-8")
    with pytest.raises(UserAgentFileError, match="not valid JSON"):
        load_user_agents(path)


@by_depth
@pytest.mark.parametrize("nested", [nested_array, nested_object])
def test_a_config_file_with_a_deep_value_is_a_value_error_naming_the_file(tmp_path, depth, nested):
    path = tmp_path / "heartline.toml"
    path.write_text("a = " + nested(depth).replace(":", "=").replace('"a"', "a"), encoding="utf-8")
    with pytest.raises(ValueError, match=r"heartline\.toml"):
        load_thresholds(path)
