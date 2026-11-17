"""The Hackatime heartbeat export (docs/formats.md, architecture.md section 3).

`POST /my/heartbeats/export` runs `HeartbeatExportJob`, which writes
`{"export_info": {...}, "heartbeats": [...]}` into a zip. Each row holds the fields of
`HEARTBEAT_EXPORT_FIELDS` plus `time`, `created_at` and `updated_at` as ISO 8601 text. Read from
`app/jobs/heartbeat_export_job.rb` at Hackatime commit 64955ee0, not from a real export.
"""

from collections.abc import Iterator
from typing import BinaryIO

from heartline.ingest.rows import Rejected, build_heartbeat
from heartline.ingest.stream import iter_items
from heartline.model.heartbeat import Heartbeat

SOURCE_FORMAT = "hackatime-export"
PREFIX = "heartbeats.item"

# `HEARTBEAT_EXPORT_FIELDS` in the job, in its order. `source_type` and `id` are renamed below.
EXPORT_FIELDS = (
    "id",
    "entity",
    "type",
    "category",
    "project",
    "language",
    "editor",
    "operating_system",
    "machine",
    "branch",
    "user_agent",
    "is_write",
    "line_additions",
    "line_deletions",
    "lineno",
    "lines",
    "cursorpos",
    "dependencies",
    "source_type",
    "ai_model",
    "ai_session",
    "ai_subscription_plan",
    "ai_input_tokens",
    "ai_output_tokens",
    "ai_prompt_length",
    "ai_line_changes",
    "human_line_changes",
)
RENAMES = {"id": "source_row_id", "source_type": "origin"}
IGNORED = frozenset({"updated_at"})  # when the server last touched the row, not when it happened
ACCEPTED = frozenset(EXPORT_FIELDS) | {"time", "created_at"} | IGNORED


def read(stream: BinaryIO) -> Iterator[Heartbeat | Rejected]:
    """Yield a `Heartbeat` or a `Rejected` for each row of the export, in file order."""
    for index, raw in enumerate(iter_items(stream, PREFIX)):
        yield parse_row(index, raw)


def parse_row(index: int, raw: object) -> Heartbeat | Rejected:
    if not isinstance(raw, dict):
        return Rejected(index, "row is not a JSON object", raw)
    unknown = raw.keys() - ACCEPTED
    if unknown:
        return Rejected(index, f"unknown field: {', '.join(sorted(unknown))}", raw)
    fields = {RENAMES.get(key, key): value for key, value in raw.items() if key not in IGNORED}
    return build_heartbeat(index, SOURCE_FORMAT, fields, raw)
