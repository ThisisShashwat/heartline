"""What the database holds: its state, the subjects in it and a summary of one or all."""

from fastapi import APIRouter, HTTPException

from heartline import __version__
from heartline.store import queries
from heartline.store.info import database_info
from heartline.web.deps import Cursor
from heartline.web.models import Count, Health, Subject, Subjects, Summary

router = APIRouter(prefix="/api")


@router.get("/health")
def health(cur: Cursor) -> Health:
    """The versions of heartline, DuckDB and the database's schema. Answers while it works."""
    report = database_info(cur)
    return Health(
        status="ok",
        heartline_version=__version__,
        duckdb_version=report.duckdb_version,
        schema_version=report.schema_version,
    )


@router.get("/subjects")
def subjects(cur: Cursor) -> Subjects:
    """Every subject that has heartbeats, with its count and time range, in name order."""
    return Subjects(
        subjects=[
            Subject(subject=row.subject, heartbeats=row.rows, first=row.first, last=row.last)
            for row in queries.subject_rows(cur)
        ]
    )


@router.get("/summary")
def summary(cur: Cursor, subject: str | None = None) -> Summary:
    """Counts and time range of one subject's heartbeats, or of every subject's when none is named,
    with what the imports rejected. The same as `heartline inspect stats`."""
    if subject is not None and subject not in queries.subjects(cur):
        raise HTTPException(status_code=404, detail=f"no heartbeats for subject {subject!r}")
    stats, taken = queries.stats(cur, subject), queries.intake(cur, subject)
    return Summary(
        subject=subject,
        heartbeats=stats.rows,
        first=stats.first,
        last=stats.last,
        imports=taken.imports,
        rejects=taken.rejects,
        counts={
            column: [Count(value=value, heartbeats=rows) for value, rows in counts]
            for column, counts in stats.counts.items()
        },
    )
