"""`heartline features`: per-session features for a detector, written to Parquet."""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.opening import open_readonly
from heartline.commands.options import (
    DEFAULT_DB,
    DbOption,
    ScopeOption,
    SinceOption,
    SubjectOption,
    UntilOption,
    window,
)
from heartline.commands.render import console, fail, plain
from heartline.durations.base import EngineParams, check_zone
from heartline.features.export import export_features
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

app = typer.Typer(help="Per-session features for a detector.", no_args_is_help=True)


@app.command()
def export(
    out: Annotated[
        Path,
        typer.Argument(
            metavar="OUT",
            dir_okay=False,
            help="The Parquet file to write, one row per session.",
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
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace OUT when it exists.")
    ] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Write the features of one subject's sessions to a Parquet file.

    The file holds the subject and the absolute times, so it is raw: do not share it.
    """
    try:
        check_zone(tz)
        params = EngineParams(tz=tz, window=window(since, until, tz), scope=scope)
        with open_readonly(db) as con:
            done = export_features(con, subject, out, params, threshold, overwrite=overwrite)
    except ValueError as error:
        fail(str(error))
    console().print(
        plain(
            f"wrote {done.sessions} sessions of {done.subject} with {done.features} features "
            f"to {done.path} (feature_version {done.feature_version})"
        )
    )
    console().print(plain("This file is not redacted: it has the subject and absolute times."))
