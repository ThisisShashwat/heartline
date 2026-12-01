from pathlib import Path
from typing import Annotated

import typer

from heartline import __version__
from heartline.commands import (
    breakdown,
    cohort,
    days,
    db,
    demo,
    detect,
    durations,
    features,
    flags,
    gaps,
    importing,
    inspect,
    privacy,
    report,
    runs,
    schema,
    serve,
    sessions,
    subjects,
    synth,
    transcripts,
    verify,
)
from heartline.commands.globals import subcommand_defaults
from heartline.commands.group import UserErrorGroup, make_app

app = make_app(no_args_is_help=True, add_completion=False, cls=UserErrorGroup)
app.add_typer(db.app, name="db")
app.add_typer(demo.app, name="demo")
app.add_typer(durations.app, name="durations")
app.add_typer(features.app, name="features")
app.command(name="days")(days.days)
app.command(name="sessions")(sessions.sessions)
app.command(name="breakdown")(breakdown.breakdown)
app.command(name="gaps")(gaps.gaps)
app.command(name="flags")(flags.flags)
app.command(name="report")(report.report)
app.add_typer(cohort.app, name="cohort")
app.add_typer(detect.app, name="detect")
app.add_typer(transcripts.app, name="transcripts")
app.add_typer(runs.app, name="runs")
app.command(name="verify")(verify.verify)
app.add_typer(inspect.app, name="inspect")
app.add_typer(subjects.app, name="subjects")
app.add_typer(privacy.app, name="privacy")
app.command(name="import")(importing.import_files)
app.command(name="schema")(schema.schema)
app.command(name="serve")(serve.serve)
app.command(name="synth")(synth.synth)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"heartline {__version__}")
        raise typer.Exit


@app.callback()
def main(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_print_version, is_eager=True, help="Show the version and exit."
        ),
    ] = False,
    db: Annotated[
        Path | None,
        typer.Option(
            envvar="HEARTLINE_DB",
            help="DuckDB file for every command. ./heartline.duckdb when left out.",
        ),
    ] = None,
    subject: Annotated[
        str | None,
        typer.Option(help="Whose heartbeats, for every command that takes --subject."),
    ] = None,
    tz: Annotated[
        str | None, typer.Option(help="Time zone for every command that takes --tz.")
    ] = None,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print JSON, for every command that can.")
    ] = False,
) -> None:
    """Understand and audit WakaTime-compatible coding time (Hackatime, WakaTime, Wakapi).

    Reproduce how each server credits time, rebuild sessions, explain gaps, compare people or
    projects, and see how much of the time was driven by an AI coding agent.

    The four options before the command name are defaults for every command that has the same
    option, and the option after the command name wins over them. A command that has no use for
    one ignores it: --json applies to the commands that print a report, not to those that write.

    Exit status: 0 when it worked, 1 for an error (an `error:` line on stderr, or `verify` finding
    a difference) and 2 for a command line that cannot be read.
    """
    values = {"db": db, "subject": subject, "tz": tz, "as_json": as_json or None}
    ctx.default_map = subcommand_defaults(ctx.command, values)
