"""A heartbeat row as a Hackatime export writes it, built from what a profile decides.

A profile yields a dict of what it chose for each heartbeat (`time` in whole epoch seconds, the
entity, the project and so on) and this fills in the rest: a fixed machine whose name says it is
synthetic, the editor, the user agent and every export field a profile left alone as null. The
key order is the export's. `tests/synth/test_rows.py` holds the keys to the reader's own list.
"""

from datetime import UTC, datetime

MACHINE = "synthetic-machine"
USER_AGENT = "wakatime/v2.28.4 (linux-6.1.0-x86_64) go1.24.0 vscode/1.95.0 vscode-wakatime/25.0.0"
CREATED_AFTER_S = 1  # the server stores a heartbeat a second after the plugin sent it

# The export's fields in its order, with what a heartbeat has unless a profile says otherwise.
DEFAULTS = {
    "entity": None,
    "type": "file",
    "category": "coding",
    "project": None,
    "language": None,
    "editor": "vscode",
    "operating_system": "linux",
    "machine": MACHINE,
    "branch": "main",
    "user_agent": USER_AGENT,
    "is_write": False,
    "line_additions": None,
    "line_deletions": None,
    "lineno": None,
    "lines": None,
    "cursorpos": None,
    "dependencies": (),
    "source_type": "direct_entry",
    "ai_model": None,
    "ai_session": None,
    "ai_subscription_plan": None,
    "ai_input_tokens": None,
    "ai_output_tokens": None,
    "ai_prompt_length": None,
    "ai_line_changes": None,
    "human_line_changes": None,
}


def iso(epoch_s: int) -> str:
    return datetime.fromtimestamp(epoch_s, UTC).isoformat()


def export_row(row_id: int, beat: dict, lag_s: int = CREATED_AFTER_S) -> dict:
    """The export row for `beat`, a dict with at least `time` (whole epoch seconds), stored `lag_s`
    seconds after its time (`synth.source` says how long, by the tool that sent it). A key that is
    not an export field is an error, so a typo in a profile cannot write a column nobody reads."""
    unknown = beat.keys() - DEFAULTS.keys() - {"time"}
    if unknown:
        raise ValueError(f"not an export field: {', '.join(sorted(unknown))}")
    stamp = iso(beat["time"] + lag_s)
    head = {"id": row_id, "time": iso(beat["time"]), "created_at": stamp, "updated_at": stamp}
    return head | DEFAULTS | {k: v for k, v in beat.items() if k != "time"}
