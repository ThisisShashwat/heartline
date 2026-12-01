"""`heartline cohort`: the subjects of a database side by side (docs/cohort.md).

`table` is one row per subject, `outliers` says which subjects stand out in which column and
`flags` where each flag found evidence. A subject that stands out or has evidence is a place a
reviewer may look and nothing more: there is no rank here and no number that combines two flags.
"""

import textwrap
from pathlib import Path
from typing import Annotated, NamedTuple

import duckdb
import typer

from heartline.cohort.columns import credited_name
from heartline.cohort.evidence import EvidenceTable, build_evidence_table
from heartline.cohort.evidence import as_dict as evidence_as_dict
from heartline.cohort.outliers import (
    DEFAULT_LIMIT,
    MIN_SUBJECTS,
    Outliers,
    Spread,
    check_request,
    find_outliers,
    refuse_a_cohort_of_fewer_than_two,
)
from heartline.cohort.outliers import as_dict as outliers_as_dict
from heartline.cohort.table import CohortTable, build_cohort_table
from heartline.cohort.write import as_dict as table_as_dict
from heartline.cohort.write import check_target, write_file
from heartline.commands import outputs
from heartline.commands.group import make_app
from heartline.commands.opening import open_readonly
from heartline.commands.options import (
    DEFAULT_DB,
    DbOption,
    ScopeOption,
    SinceOption,
    UntilOption,
    window,
)
from heartline.commands.render import console, emit_json, plain, table
from heartline.durations.base import EngineParams, check_zone
from heartline.durations.registry import ENGINES
from heartline.features.subject_labels import subject_labels
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags
from heartline.flags.thresholds import DEFAULT_FILE, thresholds_for
from heartline.report.prose import GROUPS
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.store.queries import subjects

FLAG_IDS = ", ".join(flag.id for flag in all_flags())
NOTE_WIDTH = 100
SHOWN = ("subject", "label", "heartbeats", "active_days", "sessions")
CREDITED = "credited_s_"

LabelsOption = Annotated[
    Path | None,
    typer.Option(
        dir_okay=False,
        help="A CSV with the header subject,label. A subject's label comes from the header of "
        "its imported file when this does not give one.",
    ),
]
TzOption = Annotated[
    str,
    typer.Option(
        help="Time zone of the active days, and in which a date in --since or --until is read."
    ),
]
ThresholdOption = Annotated[
    float | None,
    typer.Option(
        help="Seconds without a heartbeat that end a session. "
        f"{DEFAULT_THRESHOLD_S:g} when left out and the config does not set it."
    ),
]
ConfigOption = Annotated[
    Path | None,
    typer.Option(
        dir_okay=False,
        help=f"A TOML file of thresholds. ./{DEFAULT_FILE} is read when it exists.",
    ),
]
JsonOption = Annotated[bool, typer.Option("--json", help="Print JSON, every subject.")]
WorkersOption = Annotated[
    int,
    typer.Option(
        min=1,
        help="Subjects to read at once, each on a cursor of its own. 1 reads them one after "
        "another. The result is the same whatever this is, and more finish sooner.",
    ),
]

app = make_app(
    help="The subjects of a database side by side: a row each, who stands out, where the flags "
    "found evidence.",
    no_args_is_help=True,
)


class Setup(NamedTuple):
    params: EngineParams
    threshold_s: float
    overrides: dict[str, dict[str, float]]  # the flags' parameters from --config


def _setup(
    tz: str,
    scope: str,
    since: str | None,
    until: str | None,
    threshold: float | None,
    config: Path | None,
) -> Setup:
    check_zone(tz)
    settings = thresholds_for(config)
    params = EngineParams(tz=tz, window=window(since, until, tz), scope=scope)
    return Setup(params, settings.threshold(threshold), settings.flags)


def _labels(con: duckdb.DuckDBPyConnection, csv: Path | None) -> dict[str, str | None] | None:
    return None if csv is None else subject_labels(con, csv)


@app.command("table")
def table_command(
    labels: LabelsOption = None,
    tz: TzOption = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    threshold: ThresholdOption = None,
    config: ConfigOption = None,
    limit: Annotated[
        int | None,
        typer.Option(min=1, help="Subjects to show. All when left out. --json and --out hold all."),
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option(
            dir_okay=False,
            help="Write every column of every subject to this file: JSON for a name that ends in "
            ".json, Parquet for .parquet. The file is raw: it has the subject names as stored.",
        ),
    ] = None,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace --out when it exists.")
    ] = False,
    workers: WorkersOption = 1,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """One row per subject: heartbeats, days, sessions, what each engine credits and, in --json
    and --out, the median and 90th percentile of every feature and where each flag found evidence.

    Each subject costs about a second or more, so a database of 200 subjects takes minutes;
    --workers 4 reads four at once.
    """
    if out is not None:
        check_target(out, overwrite)
    setup = _setup(tz, scope, since, until, threshold, config)
    with open_readonly(db) as con:
        result = build_cohort_table(
            con,
            setup.params,
            None,
            _labels(con, labels),
            setup.threshold_s,
            setup.overrides,
            workers,
        )
    if out is not None:
        write_file(result, out, overwrite)
    if as_json:
        emit_json(outputs.CohortTable, table_as_dict(result))
    elif out is not None:
        _print_written(result, out)
    else:
        _print_table(result, limit)


def _print_written(result: CohortTable, out: Path) -> None:
    count = len(result.rows)
    wrote = f"wrote {_count(count, 'subject')} with {_count(len(result.columns), 'column')}"
    console().print(plain(f"{wrote} to {out}"))
    console().print(plain("This file is raw: it has the subject names as stored."))


def _print_table(result: CohortTable, limit: int | None) -> None:
    count = len(result.rows)
    if not count:
        console().print(plain("no subject has heartbeats in this database."))
        return
    console().print(
        plain(
            f"{_count(count, 'subject')}, a session ends after {result.threshold_s:g} s without a "
            f"heartbeat, days in {result.params.tz}"
        )
    )
    names = (*SHOWN, *(credited_name(engine) for engine in ENGINES))
    listing = table(None, *(_heading(name) for name in names))
    columns = [result.values(name) for name in names]
    for row in range(count if limit is None else min(limit, count)):
        listing.add_row(*(plain(_cell(column[row])) for column in columns))
    console().print(listing)
    _note(
        "active days: days with a heartbeat. hackatime s, wakatime s and wakapi s: what the engine "
        "credits for all of the subject's heartbeats, the gaps between sessions included."
    )
    _note(f"{len(result.columns)} columns in all: --json or --out FILE has them.")
    if limit is not None and count > limit:
        console().print(plain(f"and {_count(count - limit, 'more subject')}, see --limit"))


def _count(number: int, noun: str) -> str:
    """`1 subject`, `2 subjects`."""
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _have(number: int) -> str:
    return "has" if number == 1 else "have"


def _heading(name: str) -> str:
    """`active days`, and `hackatime s` for the seconds an engine credits."""
    if name in {credited_name(engine) for engine in ENGINES}:
        return f"{name.removeprefix(CREDITED)} s"
    return name.replace("_", " ")


def _cell(value: object) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}" if isinstance(value, float) else str(value)


@app.command("outliers")
def outliers_command(
    column: Annotated[
        list[str] | None,
        typer.Option(help="A numeric column to look at, repeatable. All of them when left out."),
    ] = None,
    z_limit: Annotated[
        float,
        typer.Option(
            "--z-limit",
            help="How far from the median, in robust z (see docs/cohort.md), is an outlier.",
        ),
    ] = DEFAULT_LIMIT,
    labels: LabelsOption = None,
    tz: TzOption = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    threshold: ThresholdOption = None,
    config: ConfigOption = None,
    workers: WorkersOption = 1,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """The subjects that stand out from the others in a column, and how the column is spread.

    An outlier is unusual compared with this cohort and says nothing about why. A cohort of one
    subject has none, and fewer than 8 subjects say nothing about what is usual: the spread of each
    column is shown and no outlier is reported. Each subject costs about a second or more, so a
    database of 200 subjects takes minutes; --workers 4 reads four at once.
    """
    check_request(z_limit, column)
    setup = _setup(tz, scope, since, until, threshold, config)
    with open_readonly(db) as con:
        refuse_a_cohort_of_fewer_than_two(subjects(con))
        result = build_cohort_table(
            con,
            setup.params,
            None,
            _labels(con, labels),
            setup.threshold_s,
            setup.overrides,
            workers,
        )
    found = find_outliers(result, z_limit, column)
    if as_json:
        emit_json(outputs.CohortOutliers, outliers_as_dict(found))
    else:
        labelled = zip(result.values("subject"), result.values("label"), strict=True)
        _print_outliers(found, dict(labelled), column)


def _print_outliers(found: Outliers, labels: dict, asked: list[str] | None) -> None:
    count = len(labels)
    console().print(plain(f"{count} subjects, outliers beyond a robust z of {found.limit:g}"))
    console().print(plain(found.note))
    rows = table(None, "column", "subject", "label", "value", "z", "median")
    outliers = [(s, o) for s in found.columns for o in s.outliers]
    for spread, outlier in outliers:
        rows.add_row(
            plain(spread.column),
            plain(outlier.subject),
            plain(_cell(labels[outlier.subject])),
            _number(outlier.value),
            f"{outlier.z:+.2f}",
            _number(spread.median),
        )
    if outliers:
        console().print(rows)
    elif count >= MIN_SUBJECTS:
        console().print(plain("no subject is beyond that in any column."))
    if count < MIN_SUBJECTS:
        _note(
            f"Fewer than {MIN_SUBJECTS} subjects say nothing about what is usual, so no outlier "
            "is reported. How each column is spread:"
        )
    if count < MIN_SUBJECTS or asked:
        _print_spreads(found.columns)
    untested = sum(spread.note is not None for spread in found.columns)
    if untested and count >= MIN_SUBJECTS:
        _note(
            f"{_count(untested, 'column')} {_have(untested)} no outlier test: fewer than "
            f"{MIN_SUBJECTS} subjects have a value, or the median absolute deviation is 0. "
            "--json says which."
        )


def _print_spreads(spreads: tuple[Spread, ...]) -> None:
    rows = table(None, "column", "subjects", "median", "p10", "p90", "mad")
    for spread in spreads:
        rows.add_row(
            plain(spread.column),
            str(spread.subjects),
            *(_number(v) for v in (spread.median, spread.p10, spread.p90, spread.mad)),
        )
    console().print(rows)


def _number(value: float | None) -> str:
    """Six significant digits, but epoch seconds and other big numbers whole, not `1.7e+09`."""
    if value is None:
        return "-"
    return f"{value:.0f}" if abs(value) >= 1e6 else f"{value:g}"


@app.command("flags")
def flags_command(
    flag: Annotated[
        list[str] | None,
        typer.Option(help=f"A flag to look at, repeatable. All when left out: {FLAG_IDS}."),
    ] = None,
    sort: Annotated[
        str | None,
        typer.Option(
            help="Exactly one flag id (the subjects with the most sessions of its evidence first) "
            "or exactly one column. By subject name when left out. There is no rank."
        ),
    ] = None,
    labels: LabelsOption = None,
    tz: TzOption = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    threshold: ThresholdOption = None,
    config: ConfigOption = None,
    limit: Annotated[
        int | None,
        typer.Option(
            min=1, help="Subjects with evidence to show. All when left out. --json has all."
        ),
    ] = None,
    workers: WorkersOption = 1,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Where each flag found evidence, subject by subject, never a verdict.

    A flag is evidence with innocent explanations beside it. No column combines two flags and no
    order ranks the subjects: --sort takes one flag id or one column. Each subject costs about a
    second or more, so a database of 200 subjects takes minutes; --workers 4 reads four at once.
    """
    setup = _setup(tz, scope, since, until, threshold, config)
    with open_readonly(db) as con:
        result = build_evidence_table(
            con,
            setup.params,
            flag,
            _labels(con, labels),
            setup.threshold_s,
            setup.overrides,
            sort,
            workers,
        )
    if as_json:
        emit_json(outputs.CohortFlags, evidence_as_dict(result))
    else:
        _print_flags(result, limit)


def _print_flags(result: EvidenceTable, limit: int | None) -> None:
    count = len(result.subjects)
    console().print(
        plain(
            f"{_count(count, 'subject')}, {_count(len(result.flags), 'flag')} checked, "
            f"{_order(result.sort, {info.id for info in result.flags})}"
        )
    )
    console().print(plain(NOT_A_VERDICT))
    with_evidence = [s for s in result.subjects if any(c.rows for c in s.counts.values())]
    shown = with_evidence if limit is None else with_evidence[:limit]
    rows = table(None, "subject", "label", "flag", "role", "evidence", "sessions", "credited s")
    roles = {info.id: info.role for info in result.flags}
    seen: set[str] = set()
    for item in shown:
        first = True
        for flag_id, found in item.counts.items():
            if not found.rows:
                continue
            seen.add(flag_id)
            rows.add_row(
                plain(item.subject if first else ""),
                plain(_cell(item.label) if first else ""),
                plain(flag_id),
                plain(roles[flag_id]),
                str(found.rows),
                str(found.sessions),
                _cell(found.credited_s),
            )
            first = False
    if shown:
        console().print(rows)
    hidden = len(with_evidence) - len(shown)
    if hidden:
        console().print(plain(f"and {_count(hidden, 'more subject')} with evidence, see --limit"))
    none = count - len(with_evidence)
    console().print(plain(f"{_count(none, 'subject')} {_have(none)} no evidence of these flags."))
    _note(
        "evidence: the pieces of evidence. sessions: the sessions that hold some. credited s: "
        "what Hackatime credits inside those sessions."
    )
    for role, title, _ in GROUPS:
        group = [info for info in result.flags if info.id in seen and info.role == role]
        if group:
            console().print(plain(f"{title} (role {role}):"))
        for info in group:
            _note(f"{info.id} ({info.unit}): could also be: {info.caveat}")


def _note(text: str) -> None:
    """A sentence wrapped here, not by Rich, which leaves a space at the end of a wrapped line."""
    for line in textwrap.wrap(text, NOTE_WIDTH):
        console().print(plain(line))


def _order(sort: str | None, flag_ids: set[str]) -> str:
    if sort is None or sort in ("subject", "label"):
        return f"in order of {sort or 'subject'}"
    if sort in flag_ids:
        return f"the most sessions with evidence of {sort} first"
    return f"{sort}, largest first"
