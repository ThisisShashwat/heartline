"""The canonical heartbeat (architecture.md section 3).

One field per `heartbeats` column that a source can carry. The store sets `seq`, `subject`,
`import_id` and `dedupe_key` itself, so they are not here. A field is None when the source did not
carry it: parsers never invent a value. Integer fields are range-checked against the DuckDB
column type, so one oversized value becomes a reject instead of failing a whole batch insert.
"""

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

from heartline.model.time import normalize_time

NUL = "\x00"
EPOCH_FIELDS = ("time", "created_at")
LIST_FIELDS = ("dependencies",)


def _not_boolean(value: object) -> object:
    """Pydantic would turn True into 1, so integer fields refuse it."""
    if isinstance(value, bool):
        raise ValueError("expected a number, not a boolean")
    return value


Int32 = Annotated[int, Field(ge=-(2**31), le=2**31 - 1), BeforeValidator(_not_boolean)]  # INTEGER
Int64 = Annotated[int, Field(ge=-(2**63), le=2**63 - 1), BeforeValidator(_not_boolean)]  # BIGINT


class Heartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_format: str
    source_row_id: Annotated[str | None, Field(coerce_numbers_to_str=True)] = None
    time: float
    created_at: float | None = None
    origin: str | None = None
    entity: str | None = None
    type: str | None = None
    category: str | None = None
    project: str | None = None
    branch: str | None = None
    language: str | None = None
    editor: str | None = None
    operating_system: str | None = None
    machine: str | None = None
    user_agent: str | None = None
    is_write: bool | None = None
    lineno: Int32 | None = None
    lines: Int32 | None = None
    cursorpos: Int32 | None = None
    line_additions: Int32 | None = None
    line_deletions: Int32 | None = None
    project_root_count: Int32 | None = None
    dependencies: list[str] | None = None
    ai_model: str | None = None
    ai_session: str | None = None
    ai_subscription_plan: str | None = None
    ai_input_tokens: Int64 | None = None
    ai_output_tokens: Int64 | None = None
    ai_cached_input_tokens: Int64 | None = None
    ai_prompt_length: Int32 | None = None
    ai_line_changes: Int32 | None = None
    human_line_changes: Int32 | None = None

    @model_validator(mode="before")
    @classmethod
    def _clean_input(cls, data: object) -> object:
        return clean_row(data) if isinstance(data, dict) else data

    @field_validator(*EPOCH_FIELDS, mode="before")
    @classmethod
    def _normalise_time(cls, value: object) -> object:
        return None if value is None else normalize_time(value)


def clean_row(row: dict) -> dict:
    """Strip NUL bytes and turn empty text into None, in one pass over the keys present.

    One call per row is most of the speed: a validator per field cost about 40 percent of a row's
    time (architecture.md section 5). Only text goes through the comprehension, the list field is
    handled by name afterwards. The two times are normalised by field validators, which cost two
    calls per row and keep pydantic's own reporting of every bad field at once.
    """
    cleaned = {
        field: (value.replace(NUL, "") or None) if isinstance(value, str) else value
        for field, value in row.items()
    }
    _clean_lists(cleaned)
    return cleaned


def _clean_lists(row: dict) -> None:
    for field in LIST_FIELDS:
        items = row.get(field)
        if isinstance(items, list):
            row[field] = [
                item.replace(NUL, "") if isinstance(item, str) else item for item in items
            ]
