"""Heartbeats as wakatime-cli writes them: a top-level JSON array (docs/formats.md).

This is the shape of `wakatime-cli --print-offline-heartbeats N`, of the `--extra-heartbeats`
stdin array, and of a `heartbeats.bulk` request body. Every element is the JSON of
`heartbeat.Heartbeat` in `pkg/heartbeat/heartbeat.go`, read at wakatime-cli v2.28.4. Fields tagged
`omitempty` are absent when empty, and absent means NULL here.

`editor`, `operating_system` and `ai_model` are not in the JSON. Hackatime derives them from
`user_agent`, so this reader does too, with a port of its parser (`ingest/useragent.py`). A user
agent that does not parse leaves all three NULL.
"""

from collections.abc import Iterator
from typing import BinaryIO

from heartline.ingest.rows import Rejected, map_row
from heartline.ingest.stream import iter_items
from heartline.ingest.useragent import derived_columns
from heartline.model.heartbeat import Heartbeat

SOURCE_FORMAT = "wakatime-cli-json"
PREFIX = "item"

# The `json` tags of `Heartbeat` that are not `"-"`. All of them are canonical column names.
ACCEPTED = frozenset(
    {
        "ai_cached_input_tokens",
        "ai_input_tokens",
        "ai_line_changes",
        "ai_output_tokens",
        "ai_prompt_length",
        "ai_session",
        "ai_subscription_plan",
        "branch",
        "category",
        "cursorpos",
        "dependencies",
        "entity",
        "human_line_changes",
        "is_write",
        "language",
        "lineno",
        "lines",
        "project",
        "project_root_count",
        "time",
        "type",
        "user_agent",
    }
)


def read(stream: BinaryIO) -> Iterator[Heartbeat | Rejected]:
    """Yield a `Heartbeat` or a `Rejected` for each element of the array, in order."""
    for index, raw in enumerate(iter_items(stream, PREFIX)):
        yield parse_row(index, raw)


def parse_row(index: int, raw: object) -> Heartbeat | Rejected:
    return map_row(index, raw, SOURCE_FORMAT, ACCEPTED, derive=derive_from_user_agent)


def derive_from_user_agent(raw: dict) -> dict:
    return derived_columns(raw.get("user_agent"), raw.get("category"))
