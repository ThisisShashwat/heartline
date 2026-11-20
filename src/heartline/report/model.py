"""The typed data of a reviewer's report (backlog T069).

One object holds everything a rendering shows, so the Markdown and the HTML cannot disagree. Each
part has the keys of the `--json` mapping of the command that shows the same thing (`as_dict` of
its builder), and is made by validating that mapping: a number is never worked out a second time
here, and a mapping that drifts from its model fails the build of the report.
"""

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


class Report(Model):
    schema_: str = Field(SCHEMA, alias="schema")
    subject: str
    source: Source
    window: Window
    limits: list[str]  # what this report cannot tell you


def as_dict(report: Report) -> dict:
    """The report as JSON carries it: the schema key under its own name."""
    return report.model_dump(mode="json", by_alias=True)
