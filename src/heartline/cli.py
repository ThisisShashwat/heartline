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

# `--help` lists the boxes in the order they first appear here, and in a box the commands before the
# groups, each in the order it is registered: the way in (`synth`, `import`) first, then reading the
# hours, then what a person hands on, then the rest.
START = "Start here"
READ = "Read the hours"
SHARE = "Report, serve and compare"
DATA = "Data, privacy and schemas"
AGENTS = "AI agents and detection"

app = make_app(no_args_is_help=True, add_completion=False, cls=UserErrorGroup)
app.command(name="synth", rich_help_panel=START)(synth.synth)
app.command(name="import", rich_help_panel=START)(importing.import_files)
app.command(name="days", rich_help_panel=READ)(days.days)
app.command(name="sessions", rich_help_panel=READ)(sessions.sessions)
app.command(name="breakdown", rich_help_panel=READ)(breakdown.breakdown)
app.command(name="gaps", rich_help_panel=READ)(gaps.gaps)
app.command(name="flags", rich_help_panel=READ)(flags.flags)
app.command(name="verify", rich_help_panel=READ)(verify.verify)
app.command(name="report", rich_help_panel=SHARE)(report.report)
app.command(name="serve", rich_help_panel=SHARE)(serve.serve)
app.command(name="schema", rich_help_panel=DATA)(schema.schema)
app.add_typer(durations.app, name="durations", rich_help_panel=READ)
app.add_typer(inspect.app, name="inspect", rich_help_panel=READ)
app.add_typer(cohort.app, name="cohort", rich_help_panel=SHARE)
app.add_typer(demo.app, name="demo", rich_help_panel=SHARE)
app.add_typer(subjects.app, name="subjects", rich_help_panel=DATA)
app.add_typer(privacy.app, name="privacy", rich_help_panel=DATA)
app.add_typer(db.app, name="db", rich_help_panel=DATA)
app.add_typer(transcripts.app, name="transcripts", rich_help_panel=AGENTS)
app.add_typer(runs.app, name="runs", rich_help_panel=AGENTS)
app.add_typer(features.app, name="features", rich_help_panel=AGENTS)
app.add_typer(detect.app, name="detect", rich_help_panel=AGENTS)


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
