import hashlib

import pytest

from factories import heartbeat
from heartline.store.insert import KEY_COLUMNS, BatchResult, insert_batch

BASE = 1_700_000_000.0

# Architecture.md section 3, rule 5, after `subject`. Copied by hand so a change shows up here.
RULE_5 = [
    "time", "entity", "type", "category", "project", "branch", "language", "editor",
    "operating_system", "machine", "user_agent", "is_write", "lineno", "lines", "cursorpos",
    "line_additions", "line_deletions", "project_root_count", "dependencies",
    "ai_model", "ai_session", "ai_subscription_plan", "ai_input_tokens", "ai_output_tokens",
    "ai_cached_input_tokens", "ai_prompt_length", "ai_line_changes", "human_line_changes",
]  # fmt: skip

TEXT = ("x", "y")
PAIRS = {
    "time": (BASE, BASE + 1),
    "is_write": (True, False),
    "dependencies": (["a"], ["b"]),
    **dict.fromkeys(
        [
            "entity", "type", "category", "project", "branch", "language", "editor",
            "operating_system", "machine", "user_agent", "ai_model", "ai_session",
            "ai_subscription_plan",
        ],
        TEXT,
    ),
    **dict.fromkeys(
        [
            "lineno", "lines", "cursorpos", "line_additions", "line_deletions",
            "project_root_count", "ai_input_tokens", "ai_output_tokens",
            "ai_cached_input_tokens", "ai_prompt_length", "ai_line_changes", "human_line_changes",
        ],
        (1, 2),
    ),
}  # fmt: skip


@pytest.fixture
def migrated(shared):
    """Shadows the conftest fixture: the module's shared database with its heartbeats cleared."""
    shared.execute("DELETE FROM heartbeats")
    return shared


def key(con, parts):
    return con.execute("SELECT dedupe_key(?)", [parts]).fetchone()[0]


def test_key_columns_are_the_ones_rule_5_lists():
    assert list(KEY_COLUMNS) == RULE_5


def test_every_key_column_has_a_test_pair():
    assert set(PAIRS) == set(KEY_COLUMNS)


def test_the_key_is_the_md5_of_the_parts_joined_by_the_unit_separator(migrated):
    expected = hashlib.md5(b"abc\x1fdef").hexdigest()
    assert key(migrated, ["abc", "def"]) == expected


def test_null_is_the_nul_marker(migrated):
    expected = hashlib.md5(b"abc\x1f\x00\x1fdef").hexdigest()
    assert key(migrated, ["abc", None, "def"]) == expected


def test_null_and_empty_string_give_the_same_key(migrated):
    assert key(migrated, ["a", None, "b"]) == key(migrated, ["a", "", "b"])


def test_a_null_in_a_different_position_gives_a_different_key(migrated):
    assert key(migrated, ["a", None]) != key(migrated, [None, "a"])


def test_the_text_zero_is_not_null(migrated):
    assert key(migrated, ["0"]) != key(migrated, [None])


@pytest.mark.parametrize("column", KEY_COLUMNS)
def test_a_different_value_in_a_key_column_is_a_different_heartbeat(migrated, import_id, column):
    first, second = PAIRS[column]
    rows = [heartbeat(**{column: first}), heartbeat(**{column: second})]
    assert insert_batch(migrated, import_id, "me", rows) == BatchResult(inserted=2, duplicate=0)


@pytest.mark.parametrize("column", [column for column in KEY_COLUMNS if column != "time"])
def test_a_missing_value_in_a_key_column_is_a_different_heartbeat(migrated, import_id, column):
    present, _ = PAIRS[column]
    rows = [heartbeat(**{column: present}), heartbeat(**{column: None})]
    assert insert_batch(migrated, import_id, "me", rows) == BatchResult(inserted=2, duplicate=0)


@pytest.mark.parametrize(
    ("column", "other"),
    [
        ("source_format", "wakatime-dump"),
        ("source_row_id", "77"),
        ("created_at", BASE + 5),
        ("origin", "wakapi_import"),
    ],
)
def test_a_value_outside_the_key_does_not_make_a_new_heartbeat(migrated, import_id, column, other):
    rows = [heartbeat(), heartbeat(**{column: other})]
    assert insert_batch(migrated, import_id, "me", rows) == BatchResult(inserted=1, duplicate=1)


def test_a_microsecond_difference_in_time_is_a_different_heartbeat(migrated, import_id):
    rows = [heartbeat(time=BASE), heartbeat(time=BASE + 0.000001)]
    assert insert_batch(migrated, import_id, "me", rows).inserted == 2


def test_an_integer_and_a_float_time_are_the_same_heartbeat(migrated, import_id):
    rows = [heartbeat(time=1_700_000_000), heartbeat(time=1_700_000_000.0)]
    assert insert_batch(migrated, import_id, "me", rows) == BatchResult(inserted=1, duplicate=1)


def test_no_dependencies_and_an_empty_list_are_the_same_heartbeat(migrated, import_id):
    rows = [heartbeat(dependencies=None), heartbeat(dependencies=[])]
    assert insert_batch(migrated, import_id, "me", rows) == BatchResult(inserted=1, duplicate=1)
