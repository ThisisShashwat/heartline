"""`heartline report --all`: a report for every subject and the page that links them (T081).

Each subject gets the report `heartline report` writes for it, as `report-<name>.html` and `.md` in
the folder, and `index.html` and `index.md` list the subjects (the cohort table, in the order
`--sort` names) with a link to each. No file is written on an error: the sort, the folder and every
file name are checked first, every report is built (and scanned, when redacted), and the files are
written last.

With `--redact` one salt makes every pseudonym, so a subject has the same one in the index, in its
report and in a `privacy export` with that salt. The index is built from the subjects' redacted
exports read back, as each report is, and never from the stored table with its names replaced: that
table would show the times `--shift-weeks` moves. It has no labels, for a label is something its
author wrote about a stored subject, and the export does not carry it.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

import duckdb

from heartline.cohort.columns import cohort_columns
from heartline.cohort.order import check_sort, ordered
from heartline.cohort.table import CohortTable, build_cohort_table, combine
from heartline.commands.render import console, fail, plain
from heartline.commands.report_files import (
    INDEX,
    RENDERERS,
    SUFFIXES,
    folder_destinations,
)
from heartline.commands.selection import warn_if_cohort_selects_nothing
from heartline.durations.base import EngineParams
from heartline.flags.registry import Flag
from heartline.flags.rules import all_flags
from heartline.privacy.export import Redaction
from heartline.privacy.pseudonymize import Pseudonymizer
from heartline.privacy.scan import LeakFound, Scan
from heartline.report.build import build_report
from heartline.report.document import Banner, Document
from heartline.report.html import render_document as html_document
from heartline.report.index import index_document
from heartline.report.markdown import render_document as markdown_document
from heartline.report.model import Report
from heartline.report.prose import RAW, SYNTHETIC
from heartline.report.redact import Redacted, notice, redacted_report
from heartline.report.slugs import file_stems
from heartline.store.queries import subjects

DOCUMENTS = {"md": markdown_document, "html": html_document}


class Asked(NamedTuple):
    """What every subject's report is built with: the arguments of `build_report` after the
    subject, in its order (`redacted_report` takes the same ones)."""

    params: EngineParams
    projects: tuple[str, ...]
    as_of: float | None
    limit: int
    threshold: float
    overrides: dict[str, dict[str, float]]


class Built(NamedTuple):
    reports: dict[str, Report]  # by the name the files carry: the pseudonym when redacted
    table: CohortTable  # one row per subject, with no features
    banner: Banner
    scans: list[Scan]  # what each redacted report's own scan checked; none for a raw one


def write_all(
    con: duckdb.DuckDBPyConnection,
    out: Path,
    fmt: str,
    overwrite: bool,
    sort: str | None,
    asked: Asked,
    redaction: Redaction | None,
) -> None:
    """Build and write every subject's report and the index, and say what was written. Raises
    ValueError for a sort that does not exist, a folder that does not, a file that is there (unless
    `overwrite`), a database with no subject and anything a report refuses, and `LeakFound` when a
    redacted report's scan finds a name. Nothing is written then."""
    flags = all_flags()
    check_sort(sort, flags, cohort_columns([], flags))
    names = subjects(con)
    if not names:
        raise ValueError("no subject has heartbeats in this database")
    stems = file_stems(written_names(names, redaction).values())
    targets = folder_destinations(out, fmt, stems, overwrite)
    warn_if_cohort_selects_nothing(con, asked.params)
    built = redacted_set(con, names, asked, redaction) if redaction else raw_set(con, names, asked)
    table = ordered(built.table, sort, flags)
    files = rendered(built, table, stems, targets, sort, flags)
    out.mkdir(exist_ok=True)
    for path, text in files.items():
        path.write_text(text, encoding="utf-8", newline="\n")
    console().print(plain(f"wrote {len(built.reports)} reports and the index to {out}"))
    if redaction is not None:
        console().print(plain(scan_summary(built.scans)))


def refuse_with_all(**given: object) -> None:
    """An error when an option that is about one subject, or about printing, comes with `--all`,
    which would ignore it without a word. `given` maps each option's spelling to its value."""
    names = [name for name, value in given.items() if value]
    if names:
        fail(
            f"{' and '.join(names)} cannot be used with --all, which writes every subject to files"
        )


def written_names(names: list[str], redaction: Redaction | None) -> dict[str, str]:
    """The name each stored subject has in the files: its own, or its pseudonym."""
    if redaction is None:
        return {name: name for name in names}
    pseudonyms = Pseudonymizer(redaction.salt, redaction.branches)
    return {name: pseudonyms.whole("subject", name) or name for name in names}


def raw_set(con: duckdb.DuckDBPyConnection, names: list[str], asked: Asked) -> Built:
    reports = {name: build_report(con, name, *asked) for name in names}
    table = build_cohort_table(con, asked.params, [], None, asked.threshold, asked.overrides)
    return Built(reports, table, RAW, [])


def redacted_set(
    con: duckdb.DuckDBPyConnection, names: list[str], asked: Asked, redaction: Redaction
) -> Built:
    written = written_names(names, redaction)
    made = [redacted_one(con, name, written[name], asked, redaction) for name in names]
    reports = {item.report.subject: item.report for item in made}
    table = combine([item.row for item in made])
    return Built(reports, table, notice(redaction), [item.scan for item in made])


def redacted_one(
    con: duckdb.DuckDBPyConnection, name: str, written: str, asked: Asked, redaction: Redaction
) -> Redacted:
    """One subject's redacted report and row. A scan that finds a name stops the whole folder, and
    the error says whose report it was by the pseudonym, which the stored name is not."""
    try:
        return redacted_report(con, name, redaction, *asked, with_row=True)
    except LeakFound as found:
        raise ValueError(f"the report of {written}: {found}") from found


def rendered(
    built: Built,
    table: CohortTable,
    stems: dict[str, str],
    targets: dict[str, dict[str, Path]],
    sort: str | None,
    flags: list[Flag],
) -> dict[Path, str]:
    """The text of every file, by path: each subject's reports and the index."""
    files = {}
    for name, report in built.reports.items():
        for kind, path in targets[stems[name]].items():
            files[path] = RENDERERS[kind](report, built.banner)
    for kind, path in targets[INDEX].items():
        document = index_page(built, table, stems, SUFFIXES[kind], sort, flags)
        files[path] = DOCUMENTS[kind](document)
    return files


def index_page(
    built: Built,
    table: CohortTable,
    stems: dict[str, str],
    suffix: str,
    sort: str | None,
    flags: list[Flag],
) -> Document:
    """The index, under the notice of the reports and, when every one is of generated data, that
    of the generated data."""
    banners = [built.banner]
    if all(report.source.synthetic for report in built.reports.values()):
        banners.append(SYNTHETIC)
    return index_document(table, flags, stems, suffix, sort, banners)


def scan_summary(scans: Sequence[Scan]) -> str:
    """What the leak scans of redacted reports checked, in the line printed after the files: the
    strings and the stored names are sums over the subjects, and every scan looks for the same
    patterns and for this computer's user and host names. Those are said in words and not counted:
    how many there are depends on the machine (a Mac's host name has two forms), and the line is
    the same for the same data wherever it runs."""
    values = sum(scan.values for scan in scans)
    stored = sum(scan.stored for scan in scans)
    patterns = max(scan.patterns for scan in scans)
    return (
        f"leak scan: clean, {values} strings against {stored} stored names, "
        f"this computer's user and host names and {patterns} patterns"
    )
