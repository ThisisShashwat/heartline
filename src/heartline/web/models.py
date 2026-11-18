"""The shapes the API returns. They become the OpenAPI schema the frontend's types come from."""

from typing import Literal

from pydantic import BaseModel


class Health(BaseModel):
    status: Literal["ok"]
    heartline_version: str
    duckdb_version: str
    schema_version: int


class Subject(BaseModel):
    subject: str
    heartbeats: int
    first: float  # epoch seconds, the earliest and the latest heartbeat
    last: float


class Count(BaseModel):
    value: str | None  # None is the heartbeats that have no value
    heartbeats: int


class Summary(BaseModel):
    subject: str | None  # None is every subject
    heartbeats: int
    first: float | None  # None when there are no heartbeats
    last: float | None
    imports: int  # import runs, including ones that kept no heartbeat
    rejects: int  # rows those imports could not read
    # Per category, type, source_format and editor, the most common value first.
    counts: dict[str, list[Count]]
