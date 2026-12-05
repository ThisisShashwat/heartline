"""`heartline verify`: check the Hackatime engine against the server's total in a file it wrote."""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands import outputs
from heartline.commands.render import alert, console, emit_json, fail, plain, reason, span, table
from heartline.durations.verify import EXPORT, Verification, verify_file
from heartline.ingest.runner import IMPORT_ERRORS

LARGER = {True: "heartline", False: "the server"}
SERVER_TOTAL = {True: "server total_duration_seconds", False: "server total_seconds"}


def _refuse_db(value: Path | None) -> None:
    """`--db` is the option of every other command, so it is the first one tried here: say that
    this command reads a file and opens no database, where Click would say `No such option`. It is
    not named `db` in the signature, so that docs/cli.md's table of who takes `--db` stays true."""
    if value is not None:
        raise typer.BadParameter("verify reads the FILE it is given and opens no database")


def verify(
    source: Annotated[
        Path,
        typer.Argument(
            exists=True,
            dir_okay=False,
            metavar="FILE",
            help="A saved `/api/v1/my/heartbeats` listing, or a Hackatime export (.json or .zip).",
        ),
    ],
    timeout: Annotated[
        float | None,
        typer.Option(help="Timeout in seconds to try. The engine's own when left out."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    no_db: Annotated[Path | None, typer.Option("--db", hidden=True, callback=_refuse_db)] = None,
) -> None:
    """Does heartline reach the server's own total for the file? Exit status 1 if not.

    A listing has `total_seconds`, an export has `export_info.total_duration_seconds`. An export's
    times are whole seconds, so a difference up to a stated bound counts as a match. Reads only the
    file. Nothing is stored and nothing is sent anywhere.
    """
    try:
        result = verify_file(source, timeout)
    except IMPORT_ERRORS as error:
        fail(reason(error))
    if as_json:
        emit_json(outputs.Verify, _as_dict(result))
    else:
        _print(result)
    if not result.matches:
        raise typer.Exit(1)


def _print(result: Verification) -> None:
    export = result.kind == EXPORT
    console().print(plain(_verdict(result)))
    summary = table(None, SERVER_TOTAL[export], "heartline s", "heartline whole s", "difference")
    summary.add_row(
        str(result.server_s),
        f"{result.computed_s:.3f}",
        str(result.computed_whole_s),
        f"{result.difference_s:+d}",
    )
    console().print(summary)
    if result.window is not None:
        console().print(plain(f"window {span(*result.window)} (both ends included)"))
    console().print(plain(_rows_line(result)))
    console().print(plain(f"engine hackatime ({result.fidelity}), timeout {result.timeout_s:g} s"))
    for warning in result.warnings:
        alert(f"warning: {warning}")
    if export:
        console().print(plain(_bound_line(result)))
    if not result.matches:
        for line in _causes(result):
            console().print(plain(line))


def _verdict(result: Verification) -> str:
    if result.exact:
        return "MATCH: heartline reaches the server's total."
    larger = LARGER[result.difference_s > 0]
    size = f"{larger} is larger by {abs(result.difference_s)} s"
    if result.matches:
        return f"MATCH within the bound: {size}, and the export's whole-second times allow that."
    if result.kind == EXPORT:
        return f"DIFFERENT: {size}, more than the {result.tolerance_s} s the times allow."
    return f"DIFFERENT: {size}."


def _bound_line(result: Verification) -> str:
    return (
        f"An export's times are whole seconds and the server summed the full ones, so the totals "
        f"can differ by up to {result.tolerance_s} s here: 1 s, and 1 s more for each gap above "
        f"{result.timeout_s - 1:g} s, the timeout less 1 s (docs/durations.md)."
    )


def _rows_line(result: Verification) -> str:
    line = f"{result.heartbeats} heartbeats counted"
    if result.deleted:
        line += f", {result.deleted} deleted on the server (it does not count them either)"
    if result.rejected:
        line += f", {result.rejected} rejected (see `heartline import` on this file)"
    return line


def _causes(result: Verification) -> list[str]:
    """What can make the two disagree. Hidden heartbeats are not one: they are absent from both."""
    causes = []
    if result.rejected:
        causes.append("Rows were rejected on import, so they are missing from heartline's total.")
    if result.kind == EXPORT:
        causes.append(
            "The server computed the total over exactly the rows it exported, so look at whether "
            "the file was cut short (see any warning above) and at the timeout (try --timeout)."
        )
    else:
        causes.append(
            "The server computes the rows and the total from one query, so look at the window, "
            "whether the file was cut short, and the timeout (try --timeout)."
        )
    return [f"  - {cause}" for cause in causes]


def _as_dict(result: Verification) -> dict:
    return {
        "matches": result.matches,
        "exact": result.exact,
        "kind": result.kind,
        "server_s": result.server_s,
        "computed_s": result.computed_s,
        "computed_whole_s": result.computed_whole_s,
        "difference_s": result.difference_s,
        "tolerance_s": result.tolerance_s,
        "window": None if result.window is None else list(result.window),
        "heartbeats": result.heartbeats,
        "deleted": result.deleted,
        "rejected": result.rejected,
        "warnings": list(result.warnings),
        "engine": "hackatime",
        "fidelity": result.fidelity,
        "timeout_s": result.timeout_s,
    }
