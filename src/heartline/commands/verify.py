"""`heartline verify`: check the Hackatime engine against the server's total in an API listing."""

import json
from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.render import console, fail, plain, span, table
from heartline.durations.verify import Verification, verify_listing
from heartline.ingest.runner import IMPORT_ERRORS

LARGER = {True: "heartline", False: "the server"}


def verify(
    listing: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="A saved `/api/v1/my/heartbeats`.")
    ],
    timeout: Annotated[
        float | None,
        typer.Option(help="Timeout in seconds to try. The engine's own when left out."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
) -> None:
    """Does heartline reach the server's total_seconds for the listing? Exit status 1 if not.

    Reads only the file. Nothing is stored and nothing is sent anywhere.
    """
    try:
        result = verify_listing(listing, timeout)
    except (ValueError, *IMPORT_ERRORS) as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps(_as_dict(result), indent=2))
    else:
        _print(result)
    if not result.matches:
        raise typer.Exit(1)


def _print(result: Verification) -> None:
    console().print(plain(_verdict(result)))
    summary = table(None, "server total_seconds", "heartline s", "heartline whole s", "difference")
    summary.add_row(
        str(result.server_s),
        f"{result.computed_s:.3f}",
        str(result.computed_whole_s),
        f"{result.difference_s:+d}",
    )
    console().print(summary)
    console().print(plain(f"window {span(*result.window)} (both ends included)"))
    console().print(plain(_rows_line(result)))
    console().print(plain(f"engine hackatime ({result.fidelity}), timeout {result.timeout_s:g} s"))
    if not result.matches:
        for line in _causes(result):
            console().print(plain(line))


def _verdict(result: Verification) -> str:
    if result.matches:
        return "MATCH: heartline reaches the server's total."
    larger = LARGER[result.difference_s > 0]
    return f"DIFFERENT: {larger} is larger by {abs(result.difference_s)} s."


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
    causes.append(
        "The server computes the rows and the total from one query, so look at the window, "
        "whether the file was cut short, and the timeout (try --timeout)."
    )
    if result.fidelity == "documented":
        causes.append(
            "The engine is only `documented`: it has not been compared with the upstream query."
        )
    return [f"  - {cause}" for cause in causes]


def _as_dict(result: Verification) -> dict:
    return {
        "matches": result.matches,
        "server_s": result.server_s,
        "computed_s": result.computed_s,
        "computed_whole_s": result.computed_whole_s,
        "difference_s": result.difference_s,
        "window": list(result.window),
        "heartbeats": result.heartbeats,
        "deleted": result.deleted,
        "rejected": result.rejected,
        "engine": "hackatime",
        "fidelity": result.fidelity,
        "timeout_s": result.timeout_s,
    }
