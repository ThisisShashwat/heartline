"""The models of what each command prints with `--json` (backlog T090, docs/schemas.md).

Each output names itself with a `schema` string (`heartline.<name>/<major>`, `schemas.registry`) and
has a model here. A command builds its document as it always has (the library's `as_dict`) and
`render.emit_json` checks it against the model, so a mapping that drifts from its model fails where
it is printed, and puts the schema string first. The model is the contract; the printed numbers are
the library's, untouched.

Where a part of the reviewer report or an API answer already has exactly the keys of a command's
JSON, the model here is that one with the schema field added, so there is one description of each
document and not two.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from heartline.report import model as report
from heartline.web import models as web


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


def named(parent: type[BaseModel], name: str, major: int = 1) -> type[BaseModel]:
    """`parent` with a `schema` key (`schema_` in Python) that holds `heartline.<name>/<major>`."""
    text = f"heartline.{name}/{major}"
    return create_model(
        f"{parent.__name__}Output",
        __base__=parent,
        __module__=__name__,
        schema_=(Literal[text], Field(default=text, alias="schema")),
    )


def schema_of(model: type[BaseModel]) -> str:
    """The schema string a model of this module holds."""
    return model.model_fields["schema_"].default


# --- documents that are a reviewer report's part or an API answer, with the schema added ----------

Durations = named(report.EngineHours, "durations")
DurationsCompare = named(report.Comparison, "durations-compare")
Breakdown = named(report.Breakdown, "breakdown")
Gaps = named(report.Gaps, "gaps")
Flags = web.Flags  # the API answer has the keys of `heartline flags --json`, and its own schema
Runs = web.Runs
RunsValidation = web.RunsValidation
CohortOutliers = web.CohortOutliers
CohortFlags = web.CohortFlags


# --- days and sessions ------------------------------------------------------------------------


class _Days(Output):
    subject: str
    tz: str
    as_of_day: str
    streak: int
    days: list[report.Day]


class _Sessions(Output):
    subject: str
    threshold_s: float
    tz: str
    engines: list[report.EngineSessions]
    sessions: list[report.SessionRow]


Days = named(_Days, "days")
Sessions = named(_Sessions, "sessions")


# --- the database ------------------------------------------------------------------------------


class _DatabaseInfo(Output):
    database: str
    duckdb_version: str
    storage_version: str
    schema_version: int
    row_counts: dict[str, int]
    subjects: list[str]  # every subject that has heartbeats, in name order


class _Count(Output):
    value: str | None
    rows: int


class _InspectStats(Output):
    rows: int
    first: float | None
    last: float | None
    counts: dict[str, list[_Count]]


class _HeadRow(Output):
    time: float
    category: str | None
    type: str | None
    entity: str | None
    project: str | None
    editor: str | None
    source_format: str | None


class _InspectHead(Output):
    rows: list[_HeadRow]


class _RejectRow(Output):
    import_id: int
    row_index: int
    error: str
    raw: str | None


class _InspectRejects(Output):
    rows: list[_RejectRow]


class _Imported(Output):
    file: str
    subject: str
    error: str | None
    import_id: int | None
    format: str | None
    read: int | None
    inserted: int | None
    duplicate: int | None
    rejected: int | None
    time_range: list[float] | None
    warnings: list[str]


class _Import(Output):
    files: list[_Imported]


class _SubjectsCopy(Output):
    source: str
    target: str
    project: str
    import_id: int
    read: int
    inserted: int
    duplicate: int
    time_range: list[float]


DatabaseInfo = named(_DatabaseInfo, "database-info")
InspectStats = named(_InspectStats, "inspect-stats")
InspectHead = named(_InspectHead, "inspect-head")
InspectRejects = named(_InspectRejects, "inspect-rejects")
Import = named(_Import, "import")
SubjectsCopy = named(_SubjectsCopy, "subjects-copy")


# --- checking a listing or an export against the server's total ------------------------------


class _Verify(Output):
    matches: bool
    exact: bool
    kind: str
    server_s: int
    computed_s: float
    computed_whole_s: int
    difference_s: int
    tolerance_s: int
    window: list[float] | None
    heartbeats: int
    deleted: int
    rejected: int
    warnings: list[str]
    engine: str
    fidelity: str
    timeout_s: float


Verify = named(_Verify, "verify")


# --- the privacy scan and the cohort table ---------------------------------------------------


class _Hit(Output):
    column: str
    kind: str
    values: int


class _PrivacyScan(Output):
    file: str
    clean: bool
    values_checked: int
    literals: int
    patterns: int
    hits: list[_Hit]


class _Column(Output):
    name: str
    dtype: str
    definition: str


class _CohortTable(Output):
    heartline_version: str
    feature_version: str
    session_threshold_s: float
    tz: str
    scope: str
    window: list[float | None] | None  # [since, until), null on an open side, null for no window
    columns: list[_Column]
    rows: list[dict[str, Any]]  # one per subject, keyed by the column names above


PrivacyScan = named(_PrivacyScan, "privacy-scan")
CohortTable = named(_CohortTable, "cohort-table")
