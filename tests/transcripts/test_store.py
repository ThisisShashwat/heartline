"""Predicted heartbeats as stored rows, and the bookkeeping of storing them."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from factories import heartbeat
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.transcripts.predict import APP, FILE, Predicted
from heartline.transcripts.store import (
    SOURCE_FORMAT,
    Machine,
    observed_sync_times,
    store_predicted,
    to_heartbeat,
)
from heartline.transcripts.tree import predict_tree

ROOT = Path(__file__).parents[1] / "fixtures" / "claude-transcripts" / "projects"
AGENT = "sonnet/4-5 claude-code/2.0.1 claude-code-wakatime/4.1.0"


READ = Predicted(
    time=1_699_952_405.25,
    entity="/home/demo/app/app.py",
    entity_type=FILE,
    is_write=False,
    ai_line_changes=0,
    ai_prompt_length=0,
    ai_input_tokens=150,
    ai_cached_input_tokens=400,
    ai_output_tokens=60,
    ai_session="sess-1",
    is_unsaved_entity=False,
    project_path="",
    claude_version="2.0.1",
    model="claude-sonnet-4-5",
    effort="",
    ide_session=False,
    user_agent=AGENT,
)


def predicted(**overrides):
    return replace(READ, **overrides)


def test_a_read_becomes_a_file_row_with_the_user_agent_s_editor_and_model():
    row = to_heartbeat(predicted())
    assert (row.source_format, row.type, row.category) == (SOURCE_FORMAT, "file", "ai coding")
    assert (row.time, row.entity, row.is_write) == (
        1_699_952_405.25,
        "/home/demo/app/app.py",
        False,
    )
    assert (row.ai_line_changes, row.ai_prompt_length) == (0, None)  # a Read has 0 changes
    assert (row.ai_input_tokens, row.ai_cached_input_tokens, row.ai_output_tokens) == (150, 400, 60)
    assert (row.editor, row.operating_system, row.ai_model) == ("claude-code", None, "sonnet/4-5")
    assert (row.user_agent, row.ai_session) == (AGENT, "sess-1")
    assert (row.project, row.machine, row.branch, row.language) == (None, None, None, None)


def test_a_prompt_is_an_app_row_with_no_line_changes_and_no_tokens():
    row = to_heartbeat(
        predicted(
            entity="Claude sess-1",
            entity_type=APP,
            ai_line_changes=None,
            ai_prompt_length=32,
            ai_input_tokens=0,
            ai_cached_input_tokens=0,
            ai_output_tokens=0,
        )
    )
    assert (row.type, row.entity, row.ai_prompt_length) == ("app", "Claude sess-1", 32)
    # A zero count is left out of the payload by wakatime-cli, so it is NULL here.
    assert (row.ai_line_changes, row.ai_input_tokens, row.ai_output_tokens) == (None, None, None)
    assert row.ai_cached_input_tokens is None
    assert row.is_write is False


def test_a_model_with_no_token_has_no_ai_model():
    row = to_heartbeat(predicted(user_agent="claude-code/2.0.1 claude-code-wakatime/4.1.0"))
    assert (row.editor, row.ai_model) == ("claude-code", None)


def test_naming_the_machine_adds_the_cli_header_and_so_the_operating_system():
    machine = Machine("2.28.4", "linux", "6.1.0", "x86_64", "go1.25.1")
    row = to_heartbeat(predicted(), machine)
    assert row.user_agent == f"wakatime/2.28.4 (linux-6.1.0-x86_64) go1.25.1 {AGENT}"
    assert (row.editor, row.operating_system, row.ai_model) == (
        "claude-code",
        "linux",
        "sonnet/4-5",
    )


def test_a_darwin_machine_is_macos_to_hackatime():
    row = to_heartbeat(predicted(), Machine("2.28.4", "darwin"))
    assert row.operating_system == "macos"


def test_the_unsaved_flag_and_the_folder_are_not_stored():
    row = to_heartbeat(predicted(is_unsaved_entity=True, project_path="/work"))
    assert row.project is None
    assert "unsaved" not in row.model_dump()


def stored_rows(con):
    return con.execute(
        "SELECT time, type, entity, ai_prompt_length, ai_line_changes, ai_input_tokens, "
        "ai_cached_input_tokens, ai_output_tokens FROM heartbeats ORDER BY time, seq"
    ).fetchall()


def test_storing_the_tree_records_an_import_and_inserts_every_row(con):
    beats = predict_tree(ROOT)
    stored = store_predicted(con, "p", beats, "projects", meta={"root": "x"})
    assert (stored.read, stored.inserted, stored.duplicate) == (5, 5, 0)
    imports = con.execute(
        "SELECT subject, source_format, file_name, file_sha256, rows_read, rows_inserted, "
        "rows_duplicate, rows_rejected, meta FROM imports WHERE id = ?",
        [stored.import_id],
    ).fetchall()
    assert imports == [("p", SOURCE_FORMAT, "projects", None, 5, 5, 0, 0, '{"root": "x"}')]
    base = 1_699_952_400
    assert stored_rows(con) == [
        (base + 0.0, "file", "/home/demo/app/app.py", 32, None, None, None, None),
        (base + 5.25, "file", "/home/demo/app/app.py", None, 0, 150, 400, 60),
        (base + 12.0, "file", "/home/demo/app/app.py", None, 5, 200, 450, 90),
        (base + 21.0, "file", "/home/demo/app/test_health.py", None, 3, 570, 1020, 115),
        (
            base + 3600.0,
            "app",
            "Claude 00000000-0000-4000-8000-0000000000aa",
            18,
            None,
            None,
            None,
            None,
        ),
    ]
    assert {r[0] for r in con.execute("SELECT import_id FROM heartbeats").fetchall()} == {
        stored.import_id
    }


def test_storing_the_same_prediction_again_inserts_nothing(con):
    beats = predict_tree(ROOT)
    store_predicted(con, "p", beats, "projects")
    again = store_predicted(con, "p", beats, "projects")
    assert (again.read, again.inserted, again.duplicate) == (5, 0, 5)
    assert con.execute("SELECT count(*) FROM heartbeats").fetchall() == [(5,)]
    assert con.execute("SELECT count(*) FROM imports").fetchall() == [(2,)]


def test_another_subject_has_its_own_copy(con):
    beats = predict_tree(ROOT)
    store_predicted(con, "p", beats, "projects")
    other = store_predicted(con, "q", beats, "projects")
    assert (other.inserted, other.duplicate) == (5, 0)


def test_nothing_to_store_is_an_empty_import(con):
    stored = store_predicted(con, "p", [], "empty")
    assert (stored.read, stored.inserted, stored.duplicate) == (0, 0, 0)
    assert con.execute("SELECT rows_read, meta FROM imports").fetchall() == [(0, None)]


@pytest.mark.parametrize("meta", [None, {"sync_times": [1.5, 2.5], "os": "linux"}])
def test_the_meta_is_kept_as_json(con, meta):
    stored = store_predicted(con, "p", [], "x", meta=meta)
    (kept,) = con.execute("SELECT meta FROM imports WHERE id = ?", [stored.import_id]).fetchone()
    assert (None if kept is None else json.loads(kept)) == meta


WINDOWS = Machine("2.28.4", "windows")


@pytest.mark.parametrize(
    ("entity", "kind", "machine", "expected"),
    [
        # Seen in a real Hackatime export: a transcript's Windows path is stored with slashes.
        (r"F:\Codes\demo\docs\a.md", FILE, WINDOWS, "F:/Codes/demo/docs/a.md"),
        (r"C:\Users\me\x.py", FILE, Machine("2.28.4", "Windows"), "C:/Users/me/x.py"),
        ("F:/Codes/demo/a.md", FILE, WINDOWS, "F:/Codes/demo/a.md"),  # already slashes
        (r"F:\Codes\demo\a.md", FILE, None, r"F:\Codes\demo\a.md"),  # no machine named
        (r"/home/me/a\b.py", FILE, Machine("2.28.4", "linux"), r"/home/me/a\b.py"),
        (r"/Users/me/a.py", FILE, Machine("2.28.4", "darwin"), "/Users/me/a.py"),
        ("Claude 0a1b-sess", APP, WINDOWS, "Claude 0a1b-sess"),  # a label, not a path
        (r"Claude a\b", APP, WINDOWS, r"Claude a\b"),
    ],
)
def test_a_windows_file_entity_is_stored_with_forward_slashes(entity, kind, machine, expected):
    row = to_heartbeat(predicted(entity=entity, entity_type=kind), machine)
    assert row.entity == expected


def put_observed(con, subject, created):
    rows = [
        heartbeat(time=1_700_000_000.0 + n, entity=f"/f{n}.py", created_at=c) for n, c in created
    ]
    insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)


def test_the_observed_sync_times_are_the_distinct_created_at_in_order(con):
    put_observed(con, "seen", [(0, 1_700_000_300.0), (1, 1_700_000_100.0), (2, 1_700_000_300.0)])
    put_observed(con, "other", [(3, 1_700_000_999.0)])
    assert observed_sync_times(con, "seen") == [1_700_000_100.0, 1_700_000_300.0]


def test_rows_with_no_created_at_give_no_sync_times(con):
    put_observed(con, "seen", [(0, None), (1, None)])
    assert observed_sync_times(con, "seen") == []
    assert observed_sync_times(con, "nobody") == []
