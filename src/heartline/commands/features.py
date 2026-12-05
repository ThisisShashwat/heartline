"""`heartline features`: per-session features for a detector, written to Parquet.

The export is redacted unless `--raw` (architecture.md section 9). `features` may not import
`privacy`, so this layer hands the library export a `rewrite` that redacts the table.
"""

from pathlib import Path
from typing import Annotated

import duckdb
import typer

from heartline.commands.group import make_app
from heartline.commands.opening import open_readonly
from heartline.commands.options import (
    DEFAULT_DB,
    DbOption,
    RawOption,
    SaltFileOption,
    ScopeOption,
    ShiftWeeksOption,
    SinceOption,
    SubjectLabelOption,
    SubjectOption,
    UntilOption,
    WholeSecondsOption,
    window,
)
from heartline.commands.redaction import how, refuse_options_with_raw
from heartline.commands.render import console, plain
from heartline.commands.selection import warn_if_nothing_selected
from heartline.durations.base import EngineParams, check_zone
from heartline.features.export import Exported, export_features
from heartline.features.labels import RunWindow
from heartline.privacy.export import Redaction, check_report_free, report_path_of, write_report
from heartline.privacy.salt import default_salt_file, read_salt
from heartline.privacy.sessions import RedactedSessions, redact_sessions
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.transcripts.runs import load_runs, windows

app = make_app(help="Per-session features for a detector.", no_args_is_help=True)


@app.command()
def export(
    out: Annotated[
        Path,
        typer.Argument(
            metavar="OUT",
            dir_okay=False,
            help="The Parquet file to write, one row per session. The report goes beside it.",
        ),
    ],
    threshold: Annotated[
        float, typer.Option(help="Seconds without a heartbeat that end a session.")
    ] = DEFAULT_THRESHOLD_S,
    tz: Annotated[
        str,
        typer.Option(
            help="Time zone of the time-of-day features, and in which a date in --since or "
            "--until is read."
        ),
    ] = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    subject: SubjectOption = None,
    runs: Annotated[
        bool,
        typer.Option(
            "--runs",
            help="Compute the features inside each saved run's window and label the sessions "
            "with the run (`heartline runs load` first).",
        ),
    ] = False,
    raw: RawOption = False,
    subject_label: SubjectLabelOption = None,
    shift_weeks: ShiftWeeksOption = 0,
    whole_seconds: WholeSecondsOption = False,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace OUT and its report when they exist.")
    ] = False,
    salt_file: SaltFileOption = None,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Write the features of one subject's sessions to a Parquet file, redacted.

    The subject becomes a pseudonym (or `--subject-label`), a run id becomes a pseudonym, and the
    two absolute times of each session follow `--shift-weeks` and `--whole-seconds`, with the salt
    `heartline privacy init` made. The features are computed from the stored heartbeats and are not
    changed. `OUT.report.json` beside the file says what was done. `--raw` writes the table as it
    is, with the subject and the absolute times.
    """
    check_zone(tz)
    refuse_options_with_raw(
        raw,
        **{
            "--subject-label": subject_label is not None,
            "--shift-weeks": shift_weeks,
            "--whole-seconds": whole_seconds,
        },
    )
    params = EngineParams(tz=tz, window=window(since, until, tz), scope=scope)
    with open_readonly(db) as con:
        warn_if_nothing_selected(con, subject, params)
        spans = run_windows(con) if runs else None
        if raw:
            done = export_features(
                con, subject, out, params, threshold, overwrite=overwrite, windows=spans
            )
            redacted, redaction = None, None
        else:
            salt = read_salt(salt_file or default_salt_file(db))
            redaction = Redaction(
                salt,
                subject_label=subject_label,
                shift_weeks=shift_weeks,
                whole_seconds=whole_seconds,
            )
            done, redacted = export_redacted(
                con, subject, out, params, threshold, spans, redaction, overwrite
            )
    labelled = "" if spans is None else f", labelled by {len(spans)} saved runs"
    written = done.subject if redacted is None else redacted.subject
    lines = [
        f"wrote {done.sessions} sessions of {written} with {done.features} features to {done.path}",
        f"feature_version {done.feature_version}, {how(redaction)}{labelled}",
    ]
    if redacted is None:
        lines.append("This file is not redacted: it has the subject and absolute times.")
    else:
        lines.append(f"report: {report_path_of(done.path)}")
    for line in lines:
        console().print(plain(line))


def export_redacted(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    out: Path,
    params: EngineParams,
    threshold: float,
    spans: list[RunWindow] | None,
    redaction: Redaction,
    overwrite: bool,
) -> tuple[Exported, RedactedSessions]:
    """The redacted export and its report. Nothing is written when the report's name is taken."""
    check_report_free(out, overwrite)
    held: list[RedactedSessions] = []

    def rewrite(connection: duckdb.DuckDBPyConnection, found: str, query: str) -> str:
        redacted = redact_sessions(connection, found, query, redaction)
        held.append(redacted)
        return f"SELECT * FROM {redacted.table} ORDER BY {redacted.order}"

    done = export_features(
        con, subject, out, params, threshold, overwrite=overwrite, windows=spans, rewrite=rewrite
    )
    (redacted,) = held
    write_report(report_path_of(out), redacted.report(done.sessions, redaction, "parquet"))
    return done, redacted


def run_windows(con: duckdb.DuckDBPyConnection) -> list[RunWindow]:
    """The saved runs as the windows `features` labels sessions with."""
    return [
        RunWindow(run.run_id, run.mode, run.wakatime_cli, start, end)
        for run, start, end in windows(load_runs(con))
    ]
