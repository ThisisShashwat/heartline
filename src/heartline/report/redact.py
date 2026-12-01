"""A report that can leave the machine (backlog T072, architecture.md section 9).

The redacted report is not the raw one with names replaced afterwards. The subject is exported
through `privacy.export` (the pseudonyms, the options and the leak scan of the export itself),
the file is read back into an in-memory database by the importer that anyone who is sent that file
would use, and the report is built from that database like any other. So what a recipient makes of
the shared export (`import`, then `report`) is this report, by construction, and there is no second
code path that could name something the first one did not.

What is left to check is the text the report adds: a flag's detail, a reason, a note. Every string
of the report that the data can reach is scanned against the names stored for the original subject
(`scan_report`), and one hit stops everything: nothing is written, and the error names the field and
the kind of name, never the value.
"""

import re
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path

import duckdb
from pydantic import BaseModel

from heartline.cohort.table import CohortTable, build_cohort_table
from heartline.durations.base import EngineParams
from heartline.ingest.runner import import_file
from heartline.privacy.export import WEEK_S, Redaction, export_heartbeats
from heartline.privacy.pseudonymize import LAST_PROJECT, Pseudonymizer
from heartline.privacy.salt import salt_id
from heartline.privacy.scan import (
    LeakFound,
    Scan,
    computer_names,
    kept_words,
    scan_relation,
    stored_names,
)
from heartline.privacy.tables import create_table
from heartline.report.build import DEFAULT_LIMIT, build_report
from heartline.report.document import Banner
from heartline.report.model import Report
from heartline.report.prose import redacted_banner
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.store.migrate import migrate
from heartline.store.queries import resolve_subject

WORDS = re.compile(r"[a-z0-9]+")
REPORT_TEXT = "hl_report_text"
EXPORT_NAME = "export.parquet"

# The strings of the report that the code decides and the data cannot reach: the engines' names and
# descriptions, the sentences that explain a difference (they hold engine names and numbers), the
# flags' registered texts, the zone and the scope (both checked against a list before they are
# used), the dates, and the fixed "cannot tell you" section. Every other string field is scanned,
# so a field added to the model is checked until someone decides it is not (the test that lists
# the model's string fields fails until they do). Pairs of the model's class and field name.
FIXED = {
    "Report": ("schema_", "limits"),
    "Window": ("tz", "scope"),
    "Days": ("tz", "as_of_day"),
    "Day": ("day",),
    "Cell": ("day",),
    "Rhythm": ("tz", "engine"),
    "EngineHours": ("tz", "group_by", "engine", "fidelity", "description"),
    "Side": ("engine", "fidelity"),
    "Pair": ("outcome_a", "outcome_b", "explanation"),
    "Breakdown": ("engine", "fidelity", "by", "attribution", "attributions", "rule"),
    "EngineSessions": ("engine", "fidelity"),
    "EngineGaps": ("engine", "fidelity"),
    "FlagResult": ("id", "role", "unit", "description", "caveat", "look_next"),
    "Flags": ("scope", "note"),
}


@dataclass(frozen=True)
class Redacted:
    report: Report
    scan: Scan  # what the report's own scan checked: it found nothing
    row: CohortTable | None = None  # the subject's table of one row, when asked for (`with_row`)


def redacted_report(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    redaction: Redaction,
    params: EngineParams,
    projects: tuple[str, ...] = (),
    as_of: float | None = None,
    limit: int = DEFAULT_LIMIT,
    threshold: float = DEFAULT_THRESHOLD_S,
    overrides: Mapping[str, Mapping[str, float]] | None = None,
    with_row: bool = False,
) -> Redacted:
    """The report of `subject`, built from its redacted export read back. `params`, `projects` and
    `as_of` are in the stored subject's terms (a window in the real times, a project by its real
    name) and are moved into the export's. `with_row` also gives the subject's table of one row,
    with no features and no label, built from the same export read back (the index of
    `report --all` is made of these). Raises ValueError for what the export refuses (an unknown
    subject, a shift that leaves the times heartline reads) and `LeakFound` when the export's scan
    or the report's finds a name. Nothing is written anywhere but a temporary folder that is gone
    when this returns."""
    subject = resolve_subject(con, subject)
    with tempfile.TemporaryDirectory(prefix="heartline-report-") as folder:
        exported = export_heartbeats(con, subject, Path(folder) / EXPORT_NAME, redaction)
        with closing(duckdb.connect()) as memory:
            migrate(memory)
            import_file(memory, exported.path, exported.subject)
            built = build_report(
                memory,
                exported.subject,
                in_export(params, redaction),
                pseudonyms_of(projects, redaction),
                None if as_of is None else as_of + shift_of(redaction),
                limit,
                threshold,
                overrides,
            )
            scan = scan_report(con, subject, memory, built, redaction)
            row = None
            if with_row:
                row = cohort_row(memory, in_export(params, redaction), threshold, overrides)
    return Redacted(built, scan, row)


def cohort_row(
    memory: duckdb.DuckDBPyConnection,
    params: EngineParams,
    threshold: float,
    overrides: Mapping[str, Mapping[str, float]] | None,
) -> CohortTable:
    """The cohort table of what `memory` holds (one subject), with no features. Its labels are
    given as none: a label is what its author wrote about a stored subject, and the export does
    not carry it."""
    return build_cohort_table(memory, params, [], {}, threshold, overrides)


def scan_report(
    con: duckdb.DuckDBPyConnection,
    subject: str,
    memory: duckdb.DuckDBPyConnection,
    report: Report,
    redaction: Redaction,
) -> Scan:
    """The leak scan of every string of `report` that is not `FIXED`, against the names stored for
    `subject` in `con` and this computer's. `memory` holds the export read back, whose structural
    values (editor, language, category) are words of the trade and no leak. Raises LeakFound."""
    columns, rows = text_table(report)
    words = prose_words(report)
    with closing(memory.cursor()) as cursor, closing(con.cursor()) as stored:
        create_table(cursor, REPORT_TEXT, columns, rows)
        kept = {*redaction.branches, LAST_PROJECT}
        if redaction.subject_label is not None:
            kept.add(redaction.subject_label)
        found = stored_names(stored, subject, kept, kept_words(cursor, "heartbeats"))
        names = {
            kind: {n for n in values if n.lower() not in words} for kind, values in found.items()
        }
        result = scan_relation(cursor, REPORT_TEXT, {**names, **computer_names()})
    if not result.clean:
        raise LeakFound(result.hits)
    return result


def text_table(report: Report) -> tuple[list[str], list[list[str | None]]]:
    """The strings to scan as a table with a column per field (a hit then says where it was) and
    a row per string. A field name is a word of the model, so it is safe as a column name."""
    found = [(column, text) for scanned, column, text in strings(report) if scanned]
    columns = sorted({column for column, _ in found}) or ["empty"]
    rows = [[text if column == c else None for c in columns] for column, text in found]
    return columns, rows


def prose_words(report: Report) -> set[str]:
    """The lower case words of the strings that are `FIXED`: the tool's own sentences. A stored name
    that is one of them (a folder called `prompts`) says nothing by appearing in a sentence of the
    flags, so it is not looked for. A name that only contains one is still looked for."""
    return {
        word
        for scanned, _, text in strings(report)
        if not scanned
        for word in WORDS.findall(text.lower())
    }


def strings(node: object, field: str = "", owner: str = "") -> Iterator[tuple[bool, str, str]]:
    """`(scanned, column, text)` for each string under `node`, in model order: `scanned` is False
    for what `FIXED` lists. The column is the name of the model's field, or the key of a mapping
    that holds the strings."""
    match node:
        case BaseModel():
            owner = type(node).__name__
            for name in type(node).model_fields:
                yield from strings(getattr(node, name), name, owner)
        case str():
            yield field not in FIXED.get(owner, ()), column_name(field), node
        case list() | tuple():
            for item in node:
                yield from strings(item, field, owner)
        case dict():
            for key, item in node.items():
                yield from strings(item, str(key), owner)


def column_name(field: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in field) or "text"


def notice(redaction: Redaction) -> Banner:
    """The banner of a report made with `redaction` (`prose.redacted_banner`)."""
    return redacted_banner(
        salt_id(redaction.salt),
        redaction.branches,
        redaction.subject_label is not None,
        bool(redaction.shift_weeks),
        redaction.whole_seconds,
    )


def shift_of(redaction: Redaction) -> int:
    """Seconds the export moved every time by."""
    return redaction.shift_weeks * WEEK_S


def in_export(params: EngineParams, redaction: Redaction) -> EngineParams:
    """`params` with a window given in the stored times moved to where the export put them. An
    open end stays open. A cut to whole seconds needs no change: a bound is read as it is."""
    if params.window is None or not shift_of(redaction):
        return params
    start, end = params.window
    return replace(params, window=tuple(t + shift_of(redaction) for t in (start, end)))


def pseudonyms_of(projects: tuple[str, ...], redaction: Redaction) -> tuple[str, ...]:
    """The project names a caller asked for first, as the export names them: the report is about
    the pseudonyms, and a real name printed in it (as unmatched, say) would be a leak."""
    pseudonymizer = Pseudonymizer(redaction.salt, redaction.branches)
    return tuple(pseudonymizer.whole("project", name) or name for name in projects)
