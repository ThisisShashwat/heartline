"""The small files a person points a command at: the user agents lookup, the thresholds, the salt,
`runs.jsonl` and the file the leak scan loads (docs/robustness.md).

Each reader answers what it was made to read, or raises the one error it documents and that
names the file, whatever the bytes are.
"""

import json
from contextlib import closing

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from heartline.flags.thresholds import load_thresholds
from heartline.ingest.formats.wakatime_dump import UserAgent, UserAgentFileError, load_user_agents
from heartline.ingest.runner import IMPORT_ERRORS
from heartline.privacy.salt import read_salt
from heartline.privacy.scan import load_file
from heartline.transcripts.runs import read_runs
from robustness.sources import JSON_VALUES


def refused(call, *arguments) -> ValueError | None:
    """The `ValueError` a reader raised for the file, or None when it read it."""
    try:
        call(*arguments)
    except ValueError as error:
        return error
    return None


@pytest.fixture(scope="module")
def file(tmp_path_factory):
    """`file(data, name)` writes the bytes to a file of the module's folder, which every example
    of a property rewrites (Hypothesis cannot take a function-scoped fixture)."""
    folder = tmp_path_factory.mktemp("files")

    def write(data: bytes, name: str):
        path = folder / name
        path.write_bytes(data)
        return path

    return write


# --- heartline.toml -----------------------------------------------------------------------------

HEADERS = st.sampled_from(
    ["[sessions]", "[flags]", "[flags.future_time]", "[flags.x]", "[nothing]", "[[flags]]", "[]"]
)
ASSIGNMENTS = st.builds(
    "{} = {}".format,
    st.sampled_from(["threshold_s", "tolerance_s", "x", "flags", "sessions", '"a b"', "a.b"]),
    st.sampled_from(
        [
            "1",
            "-1",
            "0",
            "1.5",
            "1e400",
            "inf",
            "-inf",
            "nan",
            "true",
            '"x"',
            "[]",
            "[1]",
            "{a = 1}",
        ]
    ),
)


@settings(max_examples=300)
@given(st.lists(HEADERS | ASSIGNMENTS, max_size=8))
def test_a_toml_file_of_the_right_names_and_any_values_is_thresholds_or_an_error_naming_it(
    file, lines
):
    path = file("\n".join(lines).encode(), "heartline.toml")
    error = refused(load_thresholds, path)
    assert error is None or str(path) in str(error)


@settings(max_examples=300)
@given(st.binary(max_size=200))
def test_any_bytes_are_thresholds_or_an_error_naming_the_file(file, data):
    path = file(data, "heartline.toml")
    error = refused(load_thresholds, path)
    assert error is None or str(path) in str(error)


# --- the user agents lookup ---------------------------------------------------------------------


@settings(max_examples=300)
@given(JSON_VALUES)
def test_any_json_document_is_a_lookup_or_the_documented_error(file, value):
    path = file(json.dumps(value).encode(), "agents.json")
    try:
        found = load_user_agents(path)
    except UserAgentFileError:
        return
    assert all(
        isinstance(key, str) and isinstance(agent, UserAgent) for key, agent in found.items()
    )


@settings(max_examples=300)
@given(st.binary(max_size=200))
def test_any_bytes_are_a_lookup_or_an_error_the_commands_report(file, data):
    path = file(data, "agents.json")
    try:
        load_user_agents(path)
    except (UserAgentFileError, *IMPORT_ERRORS):
        pass


# --- the salt -----------------------------------------------------------------------------------


@settings(max_examples=300)
@given(st.binary(max_size=100))
def test_any_bytes_are_a_salt_or_a_value_error_naming_the_file(file, data):
    path = file(data, "heartline.salt")
    error = refused(read_salt, path)
    assert error is None or str(path) in str(error)


# --- runs.jsonl ---------------------------------------------------------------------------------

EVENT_FIELDS = ["event", "run_id", "at", "mode", "exit_code", "is_error", "session_id", "x"]


@settings(max_examples=300)
@given(
    st.lists(st.dictionaries(st.sampled_from(EVENT_FIELDS), JSON_VALUES, max_size=8), max_size=6)
)
def test_lines_of_runs_jsonl_with_any_values_are_runs_or_skipped(file, events):
    path = file("\n".join(json.dumps(event) for event in events).encode(), "runs.jsonl")
    found = read_runs(path)
    assert len(found.runs) + found.skipped <= len(events) * 2


@settings(max_examples=200)
@given(st.binary(max_size=300))
def test_any_bytes_are_a_runs_file(file, data):
    found = read_runs(file(data, "runs.jsonl"))
    assert len({run.run_id for run in found.runs}) == len(found.runs)


# --- the file the leak scan loads ---------------------------------------------------------------


@pytest.mark.parametrize("name", ["scan.json", "scan.parquet"])
@settings(max_examples=100)
@given(data=st.binary(max_size=200))
def test_any_bytes_are_a_table_to_scan_or_a_value_error(file, name, data):
    path = file(data, name)
    with closing(duckdb.connect()) as con:
        error = refused(load_file, con, path, "scanned")
    assert error is None or name in str(error)
