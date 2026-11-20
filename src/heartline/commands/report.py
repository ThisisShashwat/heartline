"""`heartline report`: a reviewer's report of one subject, as HTML and Markdown (T070, T071).

The report is built by `heartline.report` and only printed or written here. It is raw unless
`--redact` is given: a raw one names projects, files and machines, and says so in its first lines;
a redacted one is built from the redacted export of the subject (`report/redact.py`) and says which
salt made it. Nothing is written on an error: every destination is checked first, the report is
built (and scanned, when redacted), and the files are written last.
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
    KeepBranchOption,
    SaltFileOption,
    ScopeOption,
    ShiftWeeksOption,
    SinceOption,
    SubjectLabelOption,
    SubjectOption,
    UntilOption,
    WholeSecondsOption,
    bound,
    window,
)
from heartline.commands.redaction import refuse_options_without
from heartline.commands.render import console, plain, print_json
from heartline.durations.base import EngineParams, check_zone
from heartline.flags.thresholds import thresholds_for
from heartline.privacy.export import Redaction
from heartline.privacy.pseudonymize import DEFAULT_BRANCHES
from heartline.privacy.salt import default_salt_file, read_salt
from heartline.report.build import DEFAULT_LIMIT, build_report
from heartline.report.html import render_html
from heartline.report.markdown import render_markdown
from heartline.report.model import as_dict
from heartline.report.prose import RAW
from heartline.report.redact import notice, redacted_report
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

FORMATS = ("html", "md", "both")
STEM = "report"
SUFFIXES = {"md": ".md", "html": ".html"}
RENDERERS = {"md": render_markdown, "html": render_html}


def report(
    out: Annotated[
        Path | None,
        typer.Option(
            help=f"Where to write the report: an existing folder ({STEM}.md and {STEM}.html go "
            "in it) or a file, whose name the other file shares. Needed unless --json is given."
        ),
    ] = None,
    fmt: Annotated[
        str, typer.Option("--format", help="What to write: html, md or both, side by side.")
    ] = "both",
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
    redact: Annotated[
        bool,
        typer.Option(
            "--redact",
            help="Build the report from the subject's redacted export, read back, and check its "
            "text for names. Needs the salt `heartline privacy init` made.",
        ),
    ] = False,
    subject_label: SubjectLabelOption = None,
    keep_branch: KeepBranchOption = None,
    shift_weeks: ShiftWeeksOption = 0,
    whole_seconds: WholeSecondsOption = False,
    salt_file: SaltFileOption = None,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """A report of one subject: hours per engine and why they differ, days, projects, sessions,
    gaps, flags with their evidence, the rhythm of the day and what the report cannot tell you,
    as one HTML page (no script, nothing fetched) and as Markdown. Both name projects and files,
    and say so: do not forward them. `--redact` writes one that does not name them."""
    if fmt not in FORMATS:
        raise ValueError(f"unknown format '{fmt}': choose html, md or both")
    if out is None and not as_json:
        raise ValueError("pass --out PATH to write the report, or --json to print it")
    refuse_options_without(
        "--redact",
        redact,
        **{
            "--subject-label": subject_label is not None,
            "--keep-branch": keep_branch,
            "--shift-weeks": shift_weeks,
            "--whole-seconds": whole_seconds,
        },
    )
    check_zone(tz)
    settings = thresholds_for(config)
    if threshold is None:
        configured = settings.session_threshold_s
        threshold = DEFAULT_THRESHOLD_S if configured is None else configured
    targets = {} if out is None else destinations(out, fmt, overwrite)
    params = EngineParams(tz=tz, window=window(since, until, tz), scope=scope)
    moment = None if as_of is None else bound(as_of, tz, "--as-of")
    named = tuple(project or ())
    asked = (params, named, moment, limit, threshold, settings.flags)
    with open_readonly(db) as con:
        if redact:
            salt = read_salt(salt_file or default_salt_file(db))
            branches = DEFAULT_BRANCHES | set(keep_branch or ())
            redaction = Redaction(salt, branches, subject_label, shift_weeks, whole_seconds)
            made = redacted_report(con, subject, redaction, *asked)
            built, banner = made.report, notice(redaction)
        else:
            built, banner = build_report(con, subject, *asked), RAW
    if as_json:
        print_json(as_dict(built))
    for kind, target in targets.items():
        target.write_text(RENDERERS[kind](built, banner), encoding="utf-8", newline="\n")
        console().print(plain(f"wrote {target}"))
    if redact and targets:
        scan = made.scan
        console().print(
            plain(
                f"leak scan: clean, {scan.values} strings against {scan.needles} names "
                f"and {scan.patterns} patterns"
            )
        )


def destinations(out: Path, fmt: str, overwrite: bool) -> dict[str, Path]:
    """The file to write for each format asked for, by format. A folder gets `report.md` and
    `report.html`; a file names the stem that both share. Raises ValueError for anything that would
    write nowhere useful or over something the user did not agree to replace, before any file is
    written."""
    kinds = ("md", "html") if fmt == "both" else (fmt,)
    if out.is_dir():
        stem = out / STEM
    elif out.suffix in {SUFFIXES[kind] for kind in kinds}:
        stem = out.with_name(out.stem)
    else:
        names = " or ".join(SUFFIXES[kind] for kind in kinds)
        raise ValueError(f"--out must be a {names} file or an existing folder, got {out}")
    if not stem.parent.is_dir():
        raise ValueError(f"the folder {stem.parent} does not exist")
    targets = {kind: stem.with_name(stem.name + SUFFIXES[kind]) for kind in kinds}
    for target in targets.values():
        if target.exists() and not overwrite:
            raise ValueError(f"{target} exists; pass --overwrite to replace it")
    return targets
