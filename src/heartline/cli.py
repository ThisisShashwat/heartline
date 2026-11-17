import typer

from heartline import __version__
from heartline.commands import db

app = typer.Typer(no_args_is_help=True, add_completion=False)
app.add_typer(db.app, name="db")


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
