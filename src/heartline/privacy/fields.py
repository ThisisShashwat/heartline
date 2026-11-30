"""The privacy class of every stored column (architecture.md section 9).

An identifying column is pseudonymised or dropped by an export, a quasi-identifying one is kept
with options, a structural one is kept. `tests/privacy/test_fields.py` fails when a column of the
database has no class here, or a class names a column that is gone, so a new column cannot go out
unclassified.
"""

from enum import StrEnum


class FieldClass(StrEnum):
    IDENTIFYING = "identifying"
    QUASI_IDENTIFYING = "quasi-identifying"
    STRUCTURAL = "structural"


IDENTIFYING = FieldClass.IDENTIFYING
QUASI = FieldClass.QUASI_IDENTIFYING
STRUCTURAL = FieldClass.STRUCTURAL

# `dedupe_key` is an unsalted MD5 over the identifying fields, so a guess at a project or a path
# can be checked against it: identifying. `rejects.error` quotes the value that failed. A run's
# `task` names the work and its `session_id` is the key `ai_session` carries.
CLASSES: dict[str, dict[str, FieldClass]] = {
    "heartbeats": {
        "seq": STRUCTURAL,
        "subject": IDENTIFYING,
        "import_id": STRUCTURAL,
        "dedupe_key": IDENTIFYING,
        "source_format": STRUCTURAL,
        "source_row_id": IDENTIFYING,
        "time": QUASI,
        "created_at": QUASI,
        "origin": STRUCTURAL,
        "entity": IDENTIFYING,
        "type": STRUCTURAL,
        "category": STRUCTURAL,
        "project": IDENTIFYING,
        "branch": IDENTIFYING,
        "language": STRUCTURAL,
        "editor": QUASI,
        "operating_system": QUASI,
        "machine": IDENTIFYING,
        "user_agent": QUASI,
        "is_write": STRUCTURAL,
        "lineno": STRUCTURAL,
        "lines": STRUCTURAL,
        "cursorpos": STRUCTURAL,
        "line_additions": STRUCTURAL,
        "line_deletions": STRUCTURAL,
        "project_root_count": STRUCTURAL,
        "dependencies": IDENTIFYING,
        "ai_model": QUASI,
        "ai_session": IDENTIFYING,
        "ai_subscription_plan": QUASI,
        "ai_input_tokens": STRUCTURAL,
        "ai_output_tokens": STRUCTURAL,
        "ai_cached_input_tokens": STRUCTURAL,
        "ai_prompt_length": STRUCTURAL,
        "ai_line_changes": STRUCTURAL,
        "human_line_changes": STRUCTURAL,
    },
    "imports": {
        "id": STRUCTURAL,
        "subject": IDENTIFYING,
        "source_format": STRUCTURAL,
        "file_name": IDENTIFYING,
        "file_sha256": IDENTIFYING,
        "imported_at": QUASI,
        "rows_read": STRUCTURAL,
        "rows_inserted": STRUCTURAL,
        "rows_duplicate": STRUCTURAL,
        "rows_rejected": STRUCTURAL,
        "meta": IDENTIFYING,
    },
    "rejects": {
        "import_id": STRUCTURAL,
        "row_index": STRUCTURAL,
        "error": IDENTIFYING,
        "raw": IDENTIFYING,
    },
    "runs": {
        "run_id": QUASI,
        "started_at": QUASI,
        "ended_at": QUASI,
        "task": IDENTIFYING,
        "model": QUASI,
        "mode": STRUCTURAL,
        "claude": QUASI,
        "wakatime_cli": QUASI,
        "session_id": IDENTIFYING,
        "exit_code": STRUCTURAL,
        "is_error": STRUCTURAL,
        "end_source": STRUCTURAL,
        "repeats": STRUCTURAL,
    },
}
