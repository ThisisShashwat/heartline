import typer

from heartline import __version__
from heartline.commands import (
    breakdown,
    days,
    db,
    durations,
    features,
    flags,
    gaps,
    importing,
    inspect,
    runs,
    sessions,
    transcripts,
    verify,
)

app = typer.Typer(no_args_is_help=True, add_completion=False)
app.add_typer(db.app, name="db")
app.add_typer(durations.app, name="durations")
app.add_typer(features.app, name="features")
app.command(name="days")(days.days)
app.command(name="sessions")(sessions.sessions)
app.command(name="breakdown")(breakdown.breakdown)
app.command(name="gaps")(gaps.gaps)
app.command(name="flags")(flags.flags)
app.add_typer(transcripts.app, name="transcripts")
app.add_typer(runs.app, name="runs")
app.command(name="verify")(verify.verify)
app.add_typer(inspect.app, name="inspect")
app.command(name="import")(importing.import_files)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"heartline {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        callback=_print_version,
        is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """Forensics toolkit for WakaTime-compatible heartbeat data."""
