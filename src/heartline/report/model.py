"""The typed data of a reviewer's report (backlog T069).

One object holds everything a rendering shows, so the Markdown and the HTML cannot disagree. Each
part has the keys of the `--json` mapping of the command that shows the same thing (`as_dict` of
its builder), and is made by validating that mapping: a number is never worked out a second time
here, and a mapping that drifts from its model fails the build of the report.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA = "heartline.report/1"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class Count(Model):
    value: str | None
    rows: int


class Rejection(Model):
    reason: str  # as the import stored it: it can quote the value that failed to parse
    rows: int


class Source(Model):
    """Where the heartbeats came from: how many, in what formats, and what was left out."""

    rows: int  # the subject's stored heartbeats, whatever the report's window
    imports: int
    rows_read: int
    rows_inserted: int
    rows_duplicate: int
    rows_rejected: int
    formats: list[Count]  # heartbeats per `source_format`, most common first
    rejects: list[Rejection]  # the most common reasons for a rejected row
    synthetic: bool  # a heartbeat came from a generated file (`heartline synth`)
    synthetic_notes: list[str]  # what such a file says about itself


class Window(Model):
    first: float | None  # the subject's earliest and latest heartbeat, None with no heartbeat
    last: float | None
    since: float | None  # the window the report was asked for, None where it is open
    until: float | None
    tz: str  # the zone every local day and hour is read in
    scope: str  # the scope of the credit (`all`, `coding_only`...)


class Total(Model):
    heartbeats: int
    credited_s: float
    server_s: int  # what a server reports for `credited_s`
    lost_s: float  # seconds of gaps the engine did not credit


class Group(Total):
    group: dict[str, str | int | float | bool | None]


class EngineHours(Model):
    """What one engine credits (the JSON of `heartline durations --engine NAME`)."""

    subject: str
    engine: str
    fidelity: str  # how the engine was checked: reference-sql, reference-code or documented
    description: str
    timeout_s: float
    total: Total
    group_by: list[str]
    tz: str
    groups: list[Group]


class Side(Model):
    engine: str
    fidelity: str
    timeout_s: float
    credited_s: float
    server_s: int


class Pair(Model):
    """What two engines did with the same heartbeats, and the sentence that says why."""

    outcome_a: str | None
    outcome_b: str | None
    heartbeats: int
    credit_a_s: float
    credit_b_s: float
    difference_s: float  # B minus A
    explanation: str


class Comparison(Model):
    """The JSON of `heartline durations compare A B`."""

    subject: str
    a: Side
    b: Side
    pairs: list[Pair]


class Hours(Model):
    engines: list[EngineHours]  # every engine, ungrouped
    comparisons: list[Comparison]  # every pair of engines, in the engines' order


class Day(Model):
    day: str  # a local calendar day, YYYY-MM-DD
    heartbeats: int
    credited_s: float  # capped gaps inside the day; the first heartbeat of the day earns 0
    counts: bool  # whether the day reaches the streak's 900 s


class Days(Model):
    """The JSON of `heartline days`, with the days that count tallied. Hackatime's own streak
    rule: the report's scope and window do not narrow it."""

    subject: str
    tz: str
    as_of_day: str  # the local day the streak is counted at
    streak: int  # counting days in a row ending that day or the day before
    active_days: int  # days that count, which is not every day with a heartbeat
    days: list[Day]  # every local day with a heartbeat the streak looks at, oldest first


class Row(Model):
    value: str | None  # None is the heartbeats that have no value
    heartbeats: int
    credited_s: float
    server_s: int
    share: float | None  # of the ungrouped total, None when that is 0


class Breakdown(Model):
    """The JSON of `heartline breakdown --by COLUMN --attribution A --engine hackatime`."""

    subject: str
    engine: str
    fidelity: str
    timeout_s: float
    by: str
    attribution: str  # `group` or `owner`: they split a gap between two groups differently
    attributions: list[str]
    rule: list[str]  # what a number means under this attribution
    total_s: float  # the engine's credit over all heartbeats, ungrouped
    grouped_s: float  # what the rows add up to
    lost_s: float  # `total_s` less `grouped_s`: what the split lost
    rows: list[Row]  # most credited first, with the projects the caller named in front


class Projects(Model):
    """Where the time went, by Hackatime's rule: projects under both attributions, then languages
    and categories."""

    named: list[str]  # the project names the caller asked to see first
    unmatched: list[str]  # named projects that no heartbeat has
    project: dict[str, Breakdown]  # keyed by attribution
    language: Breakdown
    category: Breakdown


class Share(Model):
    value: str | None
    heartbeats: int
    share: float


class SessionCredit(Model):
    credited_s: float  # the gaps inside the session, by one engine
    ratio: float | None  # over the session's wall time, None for a one-instant session


class SessionRow(Model):
    """One session (the JSON of an entry of `heartline sessions`)."""

    session: int  # numbered from 0 by time
    start: float
    end: float
    wall_s: float
    heartbeats: int
    write_ratio: float | None
    credit: dict[str, SessionCredit]  # per engine
    projects: list[Share]
    languages: list[Share]


class EngineSessions(Model):
    engine: str
    fidelity: str
    timeout_s: float
    inside_s: float  # the credit inside sessions
    between_s: float  # the credit of the gaps between sessions
    total_s: float


class Quantiles(Model):
    p50: float
    p90: float
    max: float


class Sessions(Model):
    """Sessions split by gaps longer than the threshold; the engines' totals are the command's."""

    threshold_s: float
    count: int
    wall_s: float  # the wall time of all sessions added up
    length_s: Quantiles | None  # of the sessions' wall time, None with no session
    engines: list[EngineSessions]
    longest: list[SessionRow]  # the most credited by Hackatime first, at most the report's limit


class Bin(Model):
    low_s: float | None  # exclusive; None for the first bin, which is exactly 0 s
    high_s: float | None  # inclusive; None for the last, which is everything above
    gaps: int
    seconds: float  # the gaps' own total
    share: float  # of all gaps


class LongGap(Model):
    start: float  # the heartbeat before the gap
    end: float  # the heartbeat that ends it
    gap_s: float
    project_before: str | None
    project_after: str | None


class EngineGaps(Model):
    engine: str
    fidelity: str
    timeout_s: float
    gaps: int  # in this engine's chain
    at_or_above: int  # gaps of at least the timeout
    at_or_above_share: float | None
    short_of_full: int  # gaps the engine credits less than all of
    lost_s: float  # what those gaps are short by, together


class Gaps(Model):
    """The JSON of `heartline gaps`: every gap between heartbeats, binned, and what each engine
    does with the long ones."""

    subject: str
    gaps: int
    bins: list[Bin]
    longest: list[LongGap]  # longest first, at most the report's limit
    engines: list[EngineGaps]


class Evidence(Model):
    seq: int
    start_time: float
    end_time: float
    value: float
    detail: str  # the rule's own sentence about this row; it can name an entity or a project


class FlagResult(Model):
    id: str
    role: Literal["evidence", "context"] = "evidence"  # context: what produced the rows (T108)
    # what one piece of evidence is about: a heartbeat, a session, a Claude session or a day (T117)
    unit: Literal["heartbeat", "session", "Claude session", "day"] = "heartbeat"
    description: str
    caveat: str  # the innocent explanations, always beside the flag
    look_next: str = ""  # where to look next, a column or a view; empty when the flag says none
    settings: dict[str, float]  # every parameter with the value that was used
    evidence_count: int  # all the evidence, whatever the limit
    evidence: list[Evidence]  # the first ones in time order, at most the report's limit


class Flags(Model):
    """The JSON of `heartline flags`: evidence a reviewer may want to look at, never a verdict."""

    subject: str
    note: str  # the fixed sentence that says a flag is not a verdict
    scope: str
    window: list[float | None] | None
    evidence_span: list[float] | None
    session_threshold_s: float
    flags: list[FlagResult]


class Cell(Model):
    day: str  # a local calendar day, YYYY-MM-DD
    hour: int  # the local hour, 0 to 23
    credited_s: float


class Rhythm(Model):
    """When the credited time happened: seconds by local day and hour, only cells that earned
    something. A gap is counted where the heartbeat that ends it is."""

    subject: str
    engine: str
    tz: str
    total_s: float
    cells: list[Cell]  # oldest first


class Report(Model):
    schema_: Literal["heartline.report/1"] = Field(SCHEMA, alias="schema")
    subject: str
    source: Source
    window: Window
    hours: Hours
    days: Days
    projects: Projects
    sessions: Sessions
    gaps: Gaps
    flags: Flags
    rhythm: Rhythm
    limits: list[str]  # what this report cannot tell you


def as_dict(report: Report) -> dict:
    """The report as JSON carries it: the schema key under its own name."""
    return report.model_dump(mode="json", by_alias=True)
