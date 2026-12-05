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
from heartline.commands.report_all import Asked, refuse_with_all, scan_summary, write_all
from heartline.commands.report_files import FORMATS, RENDERERS, STEM, destinations
from heartline.commands.selection import warn_if_nothing_selected
from heartline.durations.base import EngineParams, check_zone
from heartline.flags.thresholds import thresholds_for
from heartline.privacy.export import Redaction
from heartline.privacy.pseudonymize import DEFAULT_BRANCHES
from heartline.privacy.salt import default_salt_file, read_salt
from heartline.report.build import DEFAULT_LIMIT, build_report
from heartline.report.model import as_dict
from heartline.report.prose import RAW
from heartline.report.redact import notice, redacted_report


def report(
    out: Annotated[
        Path | None,
        typer.Option(
            help=f"Where to write the report: an existing folder ({STEM}.md and {STEM}.html go "
            "in it) or a file, whose name the other file shares. Needed unless --json is given. "
            "With --all, the folder to write every report and the index into (made when it "
            "does not exist)."
        ),
    ] = None,
    all_subjects: Annotated[
        bool,
        typer.Option(
            "--all",
            help="Write the report of every subject in the database, and an index (index.html "
            "and index.md) that lists them with a link to each. Takes no --subject and no --json.",
        ),
    ] = False,
    sort: Annotated[
        str | None,
        typer.Option(
            help="With --all: the order of the index. One flag id (the most sessions of its "
            "evidence first) or one column of `heartline cohort table`. By subject name when "
            "left out."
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
    refuse_options_without("--all", all_subjects, **{"--sort": sort is not None})
    if all_subjects:
        refuse_with_all(
            **{"--json": as_json, "--subject": subject, "--subject-label": subject_label}
        )
        if out is None:
            raise ValueError("pass --out DIR to write the reports and the index into a folder")
    elif out is None and not as_json:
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
    threshold = settings.threshold(threshold)
    targets = {} if out is None or all_subjects else destinations(out, fmt, overwrite)
    params = EngineParams(tz=tz, window=window(since, until, tz), scope=scope)
    moment = None if as_of is None else bound(as_of, tz, "--as-of")
    named = tuple(project or ())
    asked = (params, named, moment, limit, threshold, settings.flags)
    with open_readonly(db) as con:
        redaction = None
        if redact:
            salt = read_salt(salt_file or default_salt_file(db))
            branches = DEFAULT_BRANCHES | set(keep_branch or ())
            redaction = Redaction(salt, branches, subject_label, shift_weeks, whole_seconds)
        if all_subjects:
            write_all(con, out, fmt, overwrite, sort, Asked(*asked), redaction)
            return
        warn_if_nothing_selected(con, subject, params)
        if redaction is not None:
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
        console().print(plain(scan_summary([made.scan])))
