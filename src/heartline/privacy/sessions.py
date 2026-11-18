"""Redaction of a table with one row per session: the feature export (backlog T057).

A feature table has no names in it, so four columns are treated and the rest is kept. `subject` is
a label or its pseudonym. `run_id` (the labelled export's, a run's start time) is pseudonymised
whatever the options: left as it was it would give a shifted time away. `start_time` and `end_time`
are shifted and cut as the heartbeat export does its times. The features, the label and the
version columns are what they were.

`privacy` may not import `features`, so the columns are named here, and a test holds the names to
`features.assemble.META_COLUMNS` and `features.labels.LABEL_COLUMNS`.
"""

from dataclasses import dataclass

import duckdb

from heartline import __version__
from heartline.privacy.export import (
    Redaction,
    check_times_in_band,
    scan_redacted,
)
from heartline.privacy.pseudonymize import Pseudonymizer
from heartline.privacy.salt import salt_id
from heartline.privacy.scan import Scan
from heartline.privacy.tables import map_values

SUBJECT = "subject"
RUN = "run_id"
TIMES = ("start_time", "end_time")
UNREDACTED = "hl_session_rows"
REDACTED = "hl_sessions"


@dataclass(frozen=True)
class RedactedSessions:
    """`table` is a temporary table on the connection `redact_sessions` was given, written in
    `order`. `subject` is what it holds. `columns` counts what the treated columns hold, `kept`
    names the others."""

    table: str
    order: str
    subject: str
    columns: dict[str, dict]
    kept: list[str]
    scan: Scan

    def report(self, rows: int, redaction: Redaction, file_format: str) -> dict:
        """The report that goes beside the file. No original value, and the time shift only as a
        yes or a no."""
        return {
            "heartline_version": __version__,
            "redacted": True,
            "kind": "features",
            "format": file_format,
            "rows": rows,
            "subject": self.subject,
            "salt_id": salt_id(redaction.salt),
            "options": {
                "subject_label": redaction.subject_label,
                "times": redaction.time_report,
            },
            "columns": self.columns,
            "kept": self.kept,
            "scan": self.scan.summary(),
        }


def redact_sessions(
    con: duckdb.DuckDBPyConnection, subject: str, query: str, redaction: Redaction
) -> RedactedSessions:
    """Redact the table `query` selects (one row per session of `subject`) into a temporary table.

    It works on `con` itself and not on a cursor, because `query` may name a temporary view of this
    connection, and it leaves its temporary tables there. Raises ValueError for a shift that takes
    a time out of the band heartline reads and `LeakFound` for what the scan finds, before anything
    is written.
    """
    pseudonymizer = Pseudonymizer(redaction.salt, redaction.branches)
    written = redaction.subject_label or pseudonymizer.whole("subject", subject)
    con.execute(f"CREATE OR REPLACE TEMP TABLE {UNREDACTED} AS {query}")
    present = [name for name, *_ in con.execute(f"DESCRIBE {UNREDACTED}").fetchall()]
    expressions = {SUBJECT: _literal(written)}
    expressions |= {column: redaction.time_sql(f"r.{column}") for column in TIMES}
    join = ""
    if RUN in present:
        map_values(
            con,
            RUN,
            f"SELECT DISTINCT {RUN} FROM {UNREDACTED} WHERE {RUN} IS NOT NULL",
            lambda run: pseudonymizer.whole(RUN, run),
        )
        join = f"LEFT JOIN hl_map_{RUN} m ON r.{RUN} = m.k1"
        expressions[RUN] = "m.v"
    select = ", ".join(f"{expressions.get(name, f'r.{name}')} AS {name}" for name in present)
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE {REDACTED} AS SELECT {select} FROM {UNREDACTED} r {join}"
    )
    if redaction.shift_weeks:
        check_times_in_band(con, REDACTED, TIMES, redaction)
    scan = scan_redacted(con, REDACTED, subject, redaction)
    treated = {SUBJECT: "pseudonymised", **dict.fromkeys(TIMES, redaction.time_treatment)}
    if RUN in present:
        treated[RUN] = "pseudonymised"
    columns = _counts(con, [column for column in present if column in treated], treated)
    order = ", ".join(column for column in (TIMES[0], RUN, "session_id") if column in present)
    kept = [column for column in present if column not in treated]
    return RedactedSessions(REDACTED, order, written, columns, kept, scan)


def _counts(
    con: duckdb.DuckDBPyConnection, columns: list[str], treatments: dict[str, str]
) -> dict[str, dict]:
    """For each treated column its treatment, how many rows have a value and how many distinct."""
    aggregates = ", ".join(f"count({c}), count(DISTINCT {c})" for c in columns)
    (row,) = con.execute(f"SELECT {aggregates} FROM {REDACTED}").fetchall()
    return {
        column: {"treatment": treatments[column], "values": row[2 * n], "distinct": row[2 * n + 1]}
        for n, column in enumerate(columns)
    }


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"
