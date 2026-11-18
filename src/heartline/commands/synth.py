"""`heartline synth`: a synthetic export for tests and demos. It is not anybody's data."""

from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.render import fail
from heartline.synth.generator import DEFAULT_START, MAX_DAYS, PROFILES, write_export


def synth(
    out: Annotated[
        Path,
        typer.Option(
            "--out", dir_okay=False, help="The .json file to write. It is never replaced."
        ),
    ],
    profile: Annotated[
        str, typer.Option(help=f"What to generate: {', '.join(PROFILES)}.")
    ] = "human",
    days: Annotated[int, typer.Option(help=f"How many days, 1 to {MAX_DAYS}.")] = 14,
    seed: Annotated[int, typer.Option(help="The same seed gives the same file.")] = 0,
    start: Annotated[
        str, typer.Option(help="The first day, as 2024-01-01. UTC.")
    ] = DEFAULT_START.isoformat(),
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace --out when it exists.")
    ] = False,
) -> None:
    """Write synthetic heartbeats in the shape of a Hackatime export.

    The file says it is synthetic in its `export_info`, so `heartline import` stores it with
    `source_format = synthetic`, and the same profile, days, seed and start give the same bytes.
    Import it under a subject of its own: it is not a person's time.
    """
    try:
        first = date.fromisoformat(start)
    except ValueError:
        fail(f"--start must be a date such as 2024-01-01, not {start!r}")
    if out.exists() and not overwrite:
        fail(f"{out} exists; pass --overwrite to replace it")
    if not out.parent.is_dir():
        fail(f"no directory {out.parent} to write {out.name} in")
    written = write_export(out, profile, days, seed, first)
    typer.echo(
        f"wrote {written.rows} synthetic heartbeats ({written.total_duration_s} s credited by "
        f"Hackatime's rule) of profile {profile} to {out}"
    )
    typer.echo("This file is synthetic. Import it under a subject of its own.")
