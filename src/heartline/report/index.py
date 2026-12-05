"""The index of a folder of reports: the page to start from (backlog T081, docs/cohort.md).

A `Document` made from the cohort table, so the two renderers that write a report write it, with
the same escaping and the same policy, and a name from the data reaches it only as the text of a
table cell. A row links to the subject's report beside the index. The link is a file name made by
`slugs.file_stems` and checked by `Link`, never the name itself.

The index says what the table is and that a flag is evidence and not a verdict, and it lists each
flag with the ordinary reasons that would produce the same evidence. It has no score and no rank:
no column combines two flags, and `--sort` puts one question first.
"""

import math
from collections.abc import Collection, Mapping

from heartline.cohort.columns import credited_name, flag_sessions_name
from heartline.cohort.table import CohortTable
from heartline.durations.registry import ENGINES
from heartline.flags.registry import NOT_A_VERDICT, Flag
from heartline.report.document import (
    Banner,
    Block,
    Bullets,
    Document,
    Link,
    Paragraph,
    Section,
    Sub,
    Table,
)
from heartline.report.format import count, duration, moment
from heartline.report.prose import GROUPS

TITLE = "Reports for"


def index_document(
    table: CohortTable,
    flags: list[Flag],
    stems: Mapping[str, str],
    suffix: str,
    sort: str | None,
    banners: Collection[Banner],
) -> Document:
    """The index of `table` (a row per subject, in the order to show them in, built with no
    features) with a link to `stems[subject] + suffix` in each row, under `banners`. `flags` are the
    columns' flags."""
    n = len(table.rows)
    return Document(
        f"{TITLE} {count(n, 'subject')}",
        tuple(banners),
        (_summary(table, sort),),
        (_subjects(table, flags, stems, suffix), _flags(flags)),
    )


def _summary(table: CohortTable, sort: str | None) -> str:
    params = table.params
    window = ""
    if params.window is not None:
        start, end = params.window
        window = f", window {_bound(start, params.tz)} to {_bound(end, params.tz)}"
    return (
        f"{count(len(table.rows), 'subject')}, {_order(sort)}. A session ends after "
        f"{table.threshold_s:g} s without a heartbeat. Days are in {params.tz}, scope "
        f"{params.scope}{window}. {NOT_A_VERDICT}"
    )


def _bound(seconds: float, tz: str) -> str:
    """An end of the window that was left out is infinite in the engines' parameters."""
    return "open" if math.isinf(seconds) else moment(seconds, tz)


def _order(sort: str | None) -> str:
    """How the subjects are ordered, in words."""
    if sort is None or sort == "subject":
        return "in name order"
    if sort == "label":
        return "by label, a subject without one last"
    return f"by {sort}, the most first"


def _subjects(
    table: CohortTable, flags: list[Flag], stems: Mapping[str, str], suffix: str
) -> Section:
    at = {column.name: place for place, column in enumerate(table.columns)}
    header = ("subject", "label", "heartbeats", "active days", "sessions")
    header += tuple(f"{engine} credit" for engine in ENGINES) + tuple(f.id for f in flags)
    rows = tuple(_row(row, at, flags, stems, suffix) for row in table.rows)
    blocks: list[Block] = [
        Paragraph(
            (
                "One row for each subject. Follow its name to the subject's report: it opens "
                "with a summary and every section says what it shows.",
            )
        ),
        Table("Subjects, with the flags that found evidence in each", header, rows),
        Bullets(
            (
                (
                    "Heartbeats, active days and sessions are counted over the scope and window "
                    "above.",
                ),
                (
                    "A credit is what that engine credits for all of the subject's heartbeats, the "
                    "gaps between sessions included.",
                ),
                (
                    "A flag's column is the number of sessions that hold at least one piece of its "
                    "evidence. Nothing adds the flags up.",
                ),
            )
        ),
    ]
    return Section("subjects", "Subjects", tuple(blocks))


def _row(
    row: tuple, at: Mapping[str, int], flags: list[Flag], stems: Mapping[str, str], suffix: str
) -> tuple:
    subject = row[at["subject"]]
    credits = tuple(duration(row[at[credited_name(engine)]]) for engine in ENGINES)
    found = tuple(row[at[flag_sessions_name(flag.id)]] for flag in flags)
    link = Link(subject, stems[subject] + suffix)
    facts = tuple(row[at[name]] for name in ("label", "heartbeats", "active_days", "sessions"))
    return (link, *facts, *credits, *found)


def _flags(flags: list[Flag]) -> Section:
    blocks: list[Block] = [
        Paragraph(
            (
                f"{NOT_A_VERDICT} Each flag is listed with what else could explain it, in two "
                "groups: signs that nobody was attending first, then what produced the heartbeats.",
            )
        )
    ]
    for role, title, what in GROUPS:
        group = [flag for flag in flags if flag.role == role]
        if group:
            blocks.append(Sub(title, (Paragraph((what,)), *(_flag(flag) for flag in group))))
    return Section("flags", "Flags", tuple(blocks))


def _flag(flag: Flag) -> Sub:
    inner = (
        Paragraph((flag.description,)),
        Paragraph(("Innocent explanations: ", flag.caveat)),
        Paragraph((f"Counted in {flag.unit}s.",)),
    )
    return Sub(flag.id, inner)
