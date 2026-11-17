"""The Hackatime API listing, `GET /api/v1/my/heartbeats` (docs/formats.md).

`Api::V1::My::HeartbeatsController#index` renders
`{start_time, end_time, total_seconds, heartbeats}` with the heartbeats serialised by Rails'
default `to_json`, so a row has every column of the `heartbeats` table. Read from the controller
and `db/schema.rb` at Hackatime commit 64955ee0, not from a captured response. `total_seconds` is
the server's own `duration_seconds` for the window, which makes it an oracle for the duration
engines (T022).

Dropped on purpose: `fields_hash`, `user_id` and `updated_at` (server bookkeeping), and
`ip_address`, `ja4_id` and `ysws_program`, which are not canonical columns. The IP address is also
removed from the raw copy of a rejected row, so it is never stored. A row with `deleted_at` set was
deleted on the server and is rejected, not counted.
"""

from collections.abc import Iterator
from typing import Any, BinaryIO

from heartline.ingest.rows import Rejected, map_row
from heartline.ingest.stream import iter_items
from heartline.ingest.stream import read_header as read_top_level
from heartline.model.heartbeat import Heartbeat

SOURCE_FORMAT = "hackatime-api"
PREFIX = "heartbeats.item"
HEADER_KEYS = ("start_time", "end_time", "total_seconds")

# The columns of `create_table "heartbeats"`, plus `id`.
COLUMNS = frozenset(
    {
        "id",
        "ai_input_tokens",
        "ai_line_changes",
        "ai_model",
        "ai_output_tokens",
        "ai_prompt_length",
        "ai_session",
        "ai_subscription_plan",
        "branch",
        "category",
        "created_at",
        "cursorpos",
        "deleted_at",
        "dependencies",
        "editor",
        "entity",
        "fields_hash",
        "human_line_changes",
        "ip_address",
        "is_write",
        "ja4_id",
        "language",
        "line_additions",
        "line_deletions",
        "lineno",
        "lines",
        "machine",
        "operating_system",
        "project",
        "project_root_count",
        "source_type",
        "time",
        "type",
        "updated_at",
        "user_agent",
        "user_id",
        "ysws_program",
    }
)
RENAMES = {"id": "source_row_id", "source_type": "origin"}
IGNORED = frozenset(
    {"fields_hash", "user_id", "updated_at", "ip_address", "ja4_id", "ysws_program", "deleted_at"}
)
NEVER_STORED = frozenset({"ip_address"})


def read_header(stream: BinaryIO) -> dict[str, Any]:
    """`start_time`, `end_time` and `total_seconds`, for `imports.meta`, without reading the rows.

    Only the keys the file has before `heartbeats` are returned. Rails writes them in that order.
    """
    return read_top_level(stream, HEADER_KEYS, stop_before="heartbeats")


def read(stream: BinaryIO) -> Iterator[Heartbeat | Rejected]:
    """Yield a `Heartbeat` or a `Rejected` for each row of the listing, in file order."""
    for index, raw in enumerate(iter_items(stream, PREFIX)):
        yield parse_row(index, raw)


def parse_row(index: int, raw: object) -> Heartbeat | Rejected:
    if isinstance(raw, dict) and raw.get("deleted_at") is not None:
        result = Rejected(index, f"deleted on the server at {raw['deleted_at']}", raw)
    else:
        result = map_row(index, raw, SOURCE_FORMAT, COLUMNS, RENAMES, IGNORED)
    return _without_secrets(result)


def _without_secrets(result: Heartbeat | Rejected) -> Heartbeat | Rejected:
    if isinstance(result, Rejected) and isinstance(result.raw, dict):
        kept = {key: value for key, value in result.raw.items() if key not in NEVER_STORED}
        return result._replace(raw=kept)
    return result
