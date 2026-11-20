"""`heartline report`: a reviewer's report of one subject, as Markdown (backlog T070).

The report is built by `heartline.report` and only printed or written here. It is raw: it names
projects, files and machines, and says so in its first lines. Nothing is written on an error: the
destination is checked first, the report is built, and the file is written last.
"""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.opening import open_readonly
from heartline.commands.options import (
    BOUND_HELP,
    DEFAULT_DB,
    DbOption,
    JsonOption,
    ScopeOption,
    SinceOption,
    SubjectOption,
    UntilOption,
    bound,
    window,
)
from heartline.commands.render import console, plain, print_json
from heartline.durations.base import EngineParams, check_zone
from heartline.flags.thresholds import thresholds_for
from heartline.report.build import DEFAULT_LIMIT, build_report
from heartline.report.markdown import render_markdown
from heartline.report.model import as_dict
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

FILE_NAME = "report.md"


def report(
    out: Annotated[
        Path | None,
        typer.Option(
            help=f"Where to write the Markdown: a .md file, or an existing folder ({FILE_NAME} "
            "goes in it). Needed unless --json is given."
        ),
    ] = None,
    subject: SubjectOption = None,
    tz: Annotated[str, typer.Option(help="Time zone the times and days are shown in.")] = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    threshold: Annotated[
        float | None,
        typer.Option(help="Seconds without a heartbeat that end a session. 900, or the config's."),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option(dir_okay=False, help="A TOML file of thresholds, as for `heartline flags`."),
    ] = None,
    as_of: Annotated[
        str | None,
        typer.Option(
            metavar="WHEN",
            help="The moment the streak is counted at. The last heartbeat when left out."
            + BOUND_HELP,
        ),
    ] = None,
    project: Annotated[
        list[str] | None,
        typer.Option(help="A project to put first in the project tables, repeatable."),
    ] = None,
    limit: Annotated[
        int, typer.Option(min=1, help="Evidence, longest gaps and sessions and reasons to keep.")
    ] = DEFAULT_LIMIT,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace --out if it exists.")
    ] = False,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """A report of one subject: hours per engine and why they differ, days, projects, sessions,
    gaps, flags with their evidence, the rhythm of the day and what the report cannot tell you.
    The Markdown names projects and files: do not forward it."""
    if out is None and not as_json:
        raise ValueError("pass --out PATH to write the report, or --json to print it")
    check_zone(tz)
    settings = thresholds_for(config)
    if threshold is None:
        configured = settings.session_threshold_s
        threshold = DEFAULT_THRESHOLD_S if configured is None else configured
    target = None if out is None else destination(out, overwrite)
    params = EngineParams(tz=tz, window=window(since, until, tz), scope=scope)
    moment = None if as_of is None else bound(as_of, tz, "--as-of")
    with open_readonly(db) as con:
        built = build_report(
            con, subject, params, tuple(project or ()), moment, limit, threshold, settings.flags
        )
    if as_json:
        print_json(as_dict(built))
    if target is not None:
        target.write_text(render_markdown(built), encoding="utf-8", newline="\n")
        console().print(plain(f"wrote {target}"))


def destination(out: Path, overwrite: bool) -> Path:
    """The file to write for `--out`. Raises ValueError for anything that would write nowhere
    useful or over something the user did not agree to replace."""
    target = out / FILE_NAME if out.is_dir() else out
    if target.suffix != ".md":
        raise ValueError(f"--out must be a .md file or an existing folder, got {out}")
    if not target.parent.is_dir():
        raise ValueError(f"the folder {target.parent} does not exist")
    if target.exists() and not overwrite:
        raise ValueError(f"{target} exists; pass --overwrite to replace it")
    return target
