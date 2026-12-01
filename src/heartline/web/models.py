"""The shapes the API returns. They become the OpenAPI schema the frontend's types come from."""

from typing import Literal

from pydantic import BaseModel, Field


class Health(BaseModel):
    schema_: Literal["heartline.api.health/1"] = Field(
        default="heartline.api.health/1", alias="schema"
    )
    status: Literal["ok"]
    heartline_version: str
    duckdb_version: str
    schema_version: int


class Subject(BaseModel):
    subject: str
    heartbeats: int
    first: float  # epoch seconds, the earliest and the latest heartbeat
    last: float


class Subjects(BaseModel):
    schema_: Literal["heartline.api.subjects/1"] = Field(
        default="heartline.api.subjects/1", alias="schema"
    )
    subjects: list[Subject]  # in name order


class Count(BaseModel):
    value: str | None  # None is the heartbeats that have no value
    heartbeats: int


class Summary(BaseModel):
    schema_: Literal["heartline.api.summary/1"] = Field(
        default="heartline.api.summary/1", alias="schema"
    )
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

    schema_: Literal["heartline.api.heartbeats/1"] = Field(
        default="heartline.api.heartbeats/1", alias="schema"
    )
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
    schema_: Literal["heartline.api.sessions/1"] = Field(
        default="heartline.api.sessions/1", alias="schema"
    )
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
    schema_: Literal["heartline.api.durations/1"] = Field(
        default="heartline.api.durations/1", alias="schema"
    )
    subject: str
    tz: str
    engines: list[EngineDurations]


class FlagEvidence(BaseModel):
    seq: int  # of the heartbeat the evidence is about or starts at
    start_time: float
    end_time: float
    value: float  # the measured value the flag compared with its threshold
    detail: str


class FlagResult(BaseModel):
    id: str
    # `evidence` is a sign that nobody was attending, `context` what produced the rows (T108)
    role: Literal["evidence", "context"] = "evidence"
    # what one piece of evidence is about: a heartbeat, a session, a Claude session or a day (T117)
    unit: Literal["heartbeat", "session", "Claude session", "day"] = "heartbeat"
    description: str  # what the evidence rows show
    caveat: str  # what else could explain them
    look_next: str = ""  # where to look next: a column or a view, never what to decide
    settings: dict[str, float]  # every parameter with the value that was used
    evidence_count: int  # all the evidence, whatever the limit
    evidence: list[FlagEvidence]  # the first ones in time order


class Flags(BaseModel):
    """What `heartline flags --json` prints. A flag is evidence for a reviewer, never a verdict."""

    schema_: Literal["heartline.flags/1"] = Field(default="heartline.flags/1", alias="schema")
    subject: str
    note: str  # the fixed sentence saying so
    scope: str
    window: list[float | None] | None  # [since, until), null on an open side, null for no window
    # [first, last], both included, when the evidence was narrowed to one session; the flags were
    # still judged over the whole window. Null for all the evidence.
    evidence_span: list[float] | None
    session_threshold_s: float
    flags: list[FlagResult]  # every flag asked for, those with no evidence too


class FeatureValue(BaseModel):
    name: str
    version: int
    dtype: str  # BIGINT or DOUBLE, the type the Parquet export writes
    definition: str  # one sentence, including what a null means
    value: float | None  # null where the feature is undefined for the session


class SessionFeatures(BaseModel):
    """Every registered feature of one session, in the order docs/features.md lists them."""

    schema_: Literal["heartline.api.features/1"] = Field(
        default="heartline.api.features/1", alias="schema"
    )
    subject: str
    session: int  # as numbered by `/api/sessions` at the same threshold, scope and window
    threshold_s: float
    tz: str  # what the time-of-day features were read in
    feature_version: str  # the registry's fingerprint, the same as in a Parquet export
    features: list[FeatureValue]


class CohortColumn(BaseModel):
    name: str
    dtype: str  # VARCHAR, BIGINT or DOUBLE
    definition: str  # one sentence, including what a null means


class Cohort(BaseModel):
    """The cohort table without its feature columns: a row for every subject that has heartbeats.
    The columns are `heartline cohort table --json`'s, the facts, each engine's credit and, per
    flag, the sessions with evidence and the credit inside them. A flag is evidence for a reviewer,
    never a verdict, and no column combines two of them."""

    schema_: Literal["heartline.api.cohort/1"] = Field(
        default="heartline.api.cohort/1", alias="schema"
    )
    note: str  # the fixed sentence saying so
    session_threshold_s: float
    tz: str  # what the active days were counted in
    scope: str
    window: list[float | None] | None  # [since, until), null on an open side, null for no window
    sort: str | None  # what the rows are in the order of, null for subject name
    columns: list[CohortColumn]
    rows: list[dict[str, str | int | float | None]]  # a value per column name, null for none


class OutlierRow(BaseModel):
    subject: str
    value: float
    z: float  # the robust z, negative below the median


class ColumnSpread(BaseModel):
    column: str
    subjects: int  # how many subjects have a value
    median: float | None  # null when no subject has a value
    p10: float | None
    p90: float | None
    mad: float | None
    note: str | None  # why no outlier is reported, null when the test was made
    outliers: list[OutlierRow]  # the most distant first


class CohortOutliers(BaseModel):
    """What `heartline cohort outliers --json` prints. An outlier is unusual compared with this
    cohort and says nothing about why."""

    schema_: Literal["heartline.cohort-outliers/1"] = Field(
        default="heartline.cohort-outliers/1", alias="schema"
    )
    note: str  # the fixed sentence saying so
    limit: float  # the robust z beyond which a subject is an outlier
    min_subjects: int  # fewer subjects with a value than this say nothing about usual
    columns: list[ColumnSpread]


class CohortFlagInfo(BaseModel):
    id: str
    # as `FlagResult`: optional with a default, so the cohort schema keeps its major version
    role: Literal["evidence", "context"] = "evidence"
    unit: Literal["heartbeat", "session", "Claude session", "day"] = "heartbeat"
    description: str  # what the evidence rows show
    caveat: str  # what else could explain them
    look_next: str = ""  # where to look next: a column or a view, never what to decide
    settings: dict[str, float]  # every parameter with the value that was used


class FlagCount(BaseModel):
    rows: int  # pieces of evidence
    sessions: int  # the sessions that hold at least one
    credited_s: float  # the Hackatime credit inside those sessions


class SubjectFlags(BaseModel):
    subject: str
    label: str | None
    flags: dict[str, FlagCount]  # by flag id, in the order of `CohortFlags.flags`


class CohortFlags(BaseModel):
    """What `heartline cohort flags --json` prints. A flag is evidence for a reviewer with an
    innocent explanation beside it, never a verdict; no column combines two flags."""

    schema_: Literal["heartline.cohort-flags/1"] = Field(
        default="heartline.cohort-flags/1", alias="schema"
    )
    note: str  # the fixed sentence saying so
    sort: str | None
    flags: list[CohortFlagInfo]  # every flag asked for, those with no evidence anywhere too
    columns: list[CohortColumn]
    subjects: list[SubjectFlags]  # every subject that has heartbeats, in the order of `sort`


class RunCredit(BaseModel):
    heartbeats: int  # in the run's window, after the scope
    credited_s: dict[str, float]  # per engine


class Run(BaseModel):
    run_id: str
    task: str | None
    label: str | None  # the run's mode
    model: str | None
    claude: str | None
    wakatime_cli: str | None
    session_id: str | None
    exit_code: int | None
    is_error: bool | None
    status: str  # ok, error, incomplete (no end event) or ?
    start: float  # the window `[start, window_end)` the run owns
    end: float | None  # the end event's time, or the transcript's last line, else null
    end_source: str | None  # `event`, `transcript` (no end event) or null when no end is known
    window_end: float | None  # null for the last run when it has no end at all
    observed: RunCredit | None  # null when no observed subject was named
    predicted: RunCredit | None


class Runs(BaseModel):
    schema_: Literal["heartline.runs/1"] = Field(default="heartline.runs/1", alias="schema")
    runs: list[Run]


class Matching(BaseModel):
    """Predicted heartbeats against the observed `ai coding` ones of the window, paired one to one
    by type and entity and by time within the tolerance."""

    predicted: int
    observed: int
    matched: int
    precision: float | None  # matched over predicted, null when nothing was predicted
    recall: float | None  # matched over observed, null when nothing was observed


class SessionKey(BaseModel):
    """The window's heartbeats by their `ai_session`, against the run's own session id."""

    session_id: str
    window: int  # all the observed heartbeats of the window
    same: int  # `ai_session` is the run's session id
    other: int  # another `ai_session`
    none: int  # no `ai_session`
    unattributed_share: float | None  # (other + none) over window, null for an empty window
    holds: bool | None  # no heartbeat has another session; null when none has any session


class SideCredit(BaseModel):
    heartbeats: int  # in the window
    credited_s: float
    lost_s: dict[
        str, float
    ]  # per outcome of a gap (capped, dropped, split...): seconds not credited


class RunValidation(BaseModel):
    run_id: str
    task: str | None
    label: str | None  # the run's mode
    status: str
    end_source: str | None  # `event`, `transcript` (no end event) or null when no end is known
    start: float  # the window `[start, window_end)` the run owns
    window_end: float | None  # null for the last run when it has no end at all
    tolerance_s: float
    matching: Matching
    session: SessionKey | None  # null when the run has no session id (no end event)
    observed: dict[str, SideCredit]  # per engine
    predicted: dict[str, SideCredit]


class RunsValidation(BaseModel):
    """What `heartline runs validate --json` prints, run by run."""

    schema_: Literal["heartline.runs-validation/1"] = Field(
        default="heartline.runs-validation/1", alias="schema"
    )
    runs: list[RunValidation]
