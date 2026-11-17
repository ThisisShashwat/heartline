"""The canonical heartbeat (architecture.md section 3).

One field per `heartbeats` column that a source can carry. The store sets `seq`, `subject`,
`import_id` and `dedupe_key` itself, so they are not here. A field is None when the source did not
carry it: parsers never invent a value. Integer fields are range-checked against the DuckDB
column type, so one oversized value becomes a reject instead of failing a whole batch insert.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from heartline.model.time import normalize_time

Int32 = Annotated[int, Field(ge=-(2**31), le=2**31 - 1)]  # DuckDB INTEGER
Int64 = Annotated[int, Field(ge=-(2**63), le=2**63 - 1)]  # DuckDB BIGINT

EPOCH_FIELDS = frozenset({"time", "created_at"})
BOOLEAN_FIELDS = frozenset({"is_write"})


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

    @field_validator("*", mode="before")
    @classmethod
    def _clean_input(cls, value: object, info: ValidationInfo) -> object:
        if isinstance(value, bool) and info.field_name not in BOOLEAN_FIELDS:
            raise ValueError("expected a number or text, not a boolean")
        value = _clean(value)
        if info.field_name in EPOCH_FIELDS and value is not None:
            return normalize_time(value)
        return value


def _clean(value: object) -> object:
    if isinstance(value, str):
        return _strip_nul(value) or None
    if isinstance(value, list):
        return [_strip_nul(item) if isinstance(item, str) else item for item in value]
    return value


def _strip_nul(text: str) -> str:
    return text.replace("\x00", "")
