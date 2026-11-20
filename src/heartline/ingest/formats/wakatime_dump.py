"""The WakaTime heartbeat data dump (docs/formats.md).

`POST /users/current/data_dumps` with `{"type": "heartbeats"}` produces a file that the docs do not
describe. The layout read here, `{"range": ..., "days": [{"date": ..., "heartbeats": [...]}]}`, is
what Wakapi's importer parses, not something seen in a real dump. A row carries `machine_name_id`
and `user_agent_id` as opaque ids. The user agent, editor and operating system behind that id come
from an optional lookup built from the `user_agents` endpoint (`load_user_agents`).
"""

import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import BinaryIO, NamedTuple

from heartline.ingest.container import open_dump
from heartline.ingest.rows import Rejected, map_row
from heartline.ingest.stream import iter_items
from heartline.model.heartbeat import Heartbeat

SOURCE_FORMAT = "wakatime-dump"
PREFIX = "days.item.heartbeats.item"

# The fields of the documented `GET /users/current/heartbeats` example, plus `id`, `created_at` and
# `user_agent_id` that a dump row is expected to carry, plus the canonical columns that mapping rows
# in architecture.md section 3 mark `=` for dumps.
ACCEPTED = frozenset(
    {
        "ai_cached_input_tokens",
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
        "dependencies",
        "entity",
        "human_line_changes",
        "id",
        "is_write",
        "language",
        "line_additions",
        "line_deletions",
        "lineno",
        "lines",
        "machine_name_id",
        "project",
        "project_root_count",
        "time",
        "type",
        "user_agent_id",
    }
)
RENAMES = {"id": "source_row_id", "machine_name_id": "machine"}
IGNORED = frozenset({"user_agent_id"})  # opaque, only used to look the user agent up


class UserAgent(NamedTuple):
    value: str | None
    editor: str | None
    os: str | None


UserAgents = Mapping[str, UserAgent]


class UserAgentFileError(ValueError):
    """The user-agents file is not the response of the `user_agents` endpoint."""


def load_user_agents(path: str | Path) -> dict[str, UserAgent]:
    """Read the saved response of `GET /users/current/user_agents`, keyed by user agent id.

    Accepts `{"data": [...]}`, a bare array, and the single object the docs show under `data`.
    """
    with open_dump(path) as stream:
        try:
            document = json.load(stream)
        except (ValueError, RecursionError) as error:  # bad text, an integer of 5,000 digits, a
            raise UserAgentFileError(f"not valid JSON: {error}") from None  # deeply nested value
    items = document.get("data", document) if isinstance(document, dict) else document
    items = [items] if isinstance(items, dict) else items
    if not isinstance(items, list) or not all(isinstance(i, dict) and "id" in i for i in items):
        raise UserAgentFileError("expected a list of user agents that each have an `id`")
    return {
        str(item["id"]): UserAgent(item.get("value"), item.get("editor"), item.get("os"))
        for item in items
    }


def read(stream: BinaryIO, user_agents: UserAgents | None = None) -> Iterator[Heartbeat | Rejected]:
    """Yield a `Heartbeat` or a `Rejected` for each heartbeat of each day, in file order."""
    for index, raw in enumerate(iter_items(stream, PREFIX)):
        yield parse_row(index, raw, user_agents)


def parse_row(
    index: int, raw: object, user_agents: UserAgents | None = None
) -> Heartbeat | Rejected:
    return map_row(
        index,
        raw,
        SOURCE_FORMAT,
        ACCEPTED,
        RENAMES,
        IGNORED,
        derive=lambda row: _derive(row, user_agents or {}),
    )


def _derive(row: dict, user_agents: UserAgents) -> dict:
    fields = {}
    if isinstance(row.get("dependencies"), str):
        fields["dependencies"] = _split_dependencies(row["dependencies"])
    agent_id = row.get("user_agent_id")
    agent = user_agents.get(str(agent_id)) if agent_id is not None else None
    if agent:
        fields |= {"user_agent": agent.value, "editor": agent.editor, "operating_system": agent.os}
    return fields


def _split_dependencies(text: str) -> list[str] | None:
    """The docs show dependencies as one comma-separated string."""
    return [part.strip() for part in text.split(",") if part.strip()] or None
