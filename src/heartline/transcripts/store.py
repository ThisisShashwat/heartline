"""Put predicted heartbeats in the store, the way an import does (backlog T032).

A prediction goes through the same bookkeeping as a file: an `imports` row with its counts, rows
stamped with it, deduplication per subject, so predicting the same tree twice inserts nothing the
second time. There is no file, so the row has a label for `file_name` and no hash, and its `meta`
says what the prediction assumed.

What a predicted row does not have: a `project` (wakatime-cli finds it from the project folder, and
the folder alone does not say which name that gives), a `machine`, `branch` or `language`, and
`ai_subscription_plan`. `editor`, `operating_system` and `ai_model` come from the user agent by
Hackatime's own parser, `ingest/useragent.py`; the operating system only when the caller says which
machine the transcripts came from, since the user agent's header is the CLI's and not the
transcript's.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import batched

import duckdb

from heartline.ingest.runner import BATCH_SIZE
from heartline.ingest.useragent import derived_columns
from heartline.model.heartbeat import Heartbeat
from heartline.store.imports import create_import, finish_import
from heartline.store.insert import insert_batch
from heartline.transcripts.predict import CATEGORY, FILE, Predicted
from heartline.transcripts.useragent import render_user_agent

SOURCE_FORMAT = "claude-predicted"


@dataclass(frozen=True)
class Machine:
    """The pieces of wakatime-cli's user agent header that a transcript does not carry."""

    cli_version: str
    os_name: str
    core: str = "unknown"
    platform: str = "unknown"
    go_version: str = "go1"


@dataclass(frozen=True)
class Stored:
    import_id: int
    read: int
    inserted: int
    duplicate: int


def stored_entity(predicted: Predicted, machine: Machine | None) -> str:
    """The entity as the server stores it. On Windows a `file` entity has its backslashes turned
    into forward slashes (`C:\\x\\y.py` is `C:/x/y.py`), which wakatime-cli's `pkg/windows` does
    and which is not vendored here: the rule is what a real export shows (892 of 892 distinct file
    entities of one project, docs/export-check.md), and nothing else about that package is
    assumed (the case of the drive letter and UNC paths were not seen). An `app` entity is a
    label, never a path. Other systems are not changed: `realpath` needs the machine's disk.
    """
    windows = machine is not None and machine.os_name.lower() == "windows"
    if windows and predicted.entity_type == FILE:
        return predicted.entity.replace("\\", "/")
    return predicted.entity


def to_heartbeat(predicted: Predicted, machine: Machine | None = None) -> Heartbeat:
    """The stored row for a predicted heartbeat.

    A zero token count or prompt length is left out of the payload by wakatime-cli, so it is NULL
    here, while a count of line changes of 0 (a Read) and `is_write` false are kept.
    """
    user_agent = predicted.user_agent
    if machine is not None:
        user_agent = render_user_agent(
            user_agent,
            cli_version=machine.cli_version,
            os_name=machine.os_name,
            core=machine.core,
            platform=machine.platform,
            go_version=machine.go_version,
        )
    derived = derived_columns(user_agent, CATEGORY)
    return Heartbeat(
        source_format=SOURCE_FORMAT,
        time=predicted.time,
        entity=stored_entity(predicted, machine),
        type=predicted.entity_type,
        category=CATEGORY,
        editor=derived.get("editor"),
        operating_system=derived.get("operating_system"),
        user_agent=user_agent,
        is_write=predicted.is_write,
        ai_model=derived.get("ai_model"),
        ai_session=predicted.ai_session,
        ai_input_tokens=predicted.ai_input_tokens or None,
        ai_output_tokens=predicted.ai_output_tokens or None,
        ai_cached_input_tokens=predicted.ai_cached_input_tokens or None,
        ai_prompt_length=predicted.ai_prompt_length or None,
        ai_line_changes=predicted.ai_line_changes,
    )


def observed_sync_times(con: duckdb.DuckDBPyConnection, subject: str) -> list[float]:
    """When the server received each batch of a subject's heartbeats: the distinct `created_at`.

    wakatime-cli sends one request per sync and the server stamps its rows when it stores them, so
    the batches of an observed export are the groups of rows that share a `created_at` (the export
    writes it in whole seconds). On this repository's own export those give a prediction within
    0.1 percent of the heartbeats and about 1,190 of the 1,353 `app` ones, where one batch for the
    whole tree gives 6 (docs/export-check.md). Empty when the subject has no `created_at`.
    """
    rows = con.execute(
        "SELECT DISTINCT created_at FROM heartbeats "
        "WHERE subject = ? AND created_at IS NOT NULL ORDER BY created_at",
        [subject],
    ).fetchall()
    return [row[0] for row in rows]


def store_predicted(
    con: duckdb.DuckDBPyConnection,
    subject: str,
    predicted: Sequence[Predicted],
    label: str,
    machine: Machine | None = None,
    meta: dict | None = None,
) -> Stored:
    """Insert the rows the subject does not have and record the import. `label` is what the
    `imports` row shows as the file name, and `meta` is kept with it."""
    import_id = create_import(con, subject, SOURCE_FORMAT, label)
    inserted = duplicate = 0
    for batch in _batches(predicted, machine):
        result = insert_batch(con, import_id, subject, batch)
        inserted += result.inserted
        duplicate += result.duplicate
    finish_import(con, import_id, inserted, duplicate, 0, meta)
    return Stored(import_id, inserted + duplicate, inserted, duplicate)


def _batches(predicted: Sequence[Predicted], machine: Machine | None) -> Iterator[list[Heartbeat]]:
    rows = (to_heartbeat(item, machine) for item in predicted)
    for group in batched(rows, BATCH_SIZE):
        yield list(group)
