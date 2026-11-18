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


class HeartbeatPoint(BaseModel):
    seq: int
    time: float
    category: str | None
    type: str | None
    entity: str | None
    project: str | None
    language: str | None
    editor: str | None
    is_write: bool | None


class HeartbeatBucket(BaseModel):
    start: float  # a multiple of the window's `bucket_s`
    end: float  # not included
    heartbeats: int
    ai_coding: int  # of them, with the category `ai coding`
    writes: int  # of them, with `is_write` true


class HeartbeatWindow(BaseModel):
    """Either `points` (every heartbeat, `bucket_s` null) or `buckets`, never both."""

    subject: str
    total: int  # heartbeats in the window, whether or not they are all returned
    first: float | None  # the earliest and latest of them
    last: float | None
    limit: int
    bucket_s: float | None
    points: list[HeartbeatPoint]
    buckets: list[HeartbeatBucket]


class Share(BaseModel):
    value: str | None
    heartbeats: int
    share: float  # of the session's heartbeats


class SessionMetrics(BaseModel):
    session: int  # from 0, in time order
    start: float
    end: float
    wall_s: float
    heartbeats: int
    writes: int
    known_writes: int  # the heartbeats that say whether they are writes
    write_ratio: float | None
    credited_s: dict[str, float]  # per engine: the credit of the gaps inside the session
    credit_ratio: dict[str, float | None]  # that over `wall_s`, null for a session of one instant
    projects: list[Share]  # most heartbeats first
    languages: list[Share]


class EngineUsed(BaseModel):
    name: str
    fidelity: str
    timeout_s: float
    inside_s: float  # the credit inside the sessions
    between_s: float  # the credit of the gaps between sessions
    total_s: float


class Sessions(BaseModel):
    subject: str
    threshold_s: float
    tz: str
    engines: list[EngineUsed]
    sessions: list[SessionMetrics]  # oldest first


class Total(BaseModel):
    heartbeats: int
    credited_s: float
    server_s: int  # what a server reports for `credited_s`
    lost_s: float  # seconds of gaps the engine did not credit


class Group(Total):
    group: dict[str, str | None]  # the value of each `group_by` column, as text


class EngineDurations(BaseModel):
    engine: str
    fidelity: str
    description: str
    grouping: str  # what `group_by` means for this engine
    timeout_s: float
    total: Total  # ungrouped, whatever `group_by` says
    group_by: list[str]
    groups: list[Group]  # most credited first


class Durations(BaseModel):
    subject: str
    tz: str
    engines: list[EngineDurations]
