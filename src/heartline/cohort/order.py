"""The order of the subjects of a cohort table (backlog T081, docs/cohort.md).

By subject name unless `sort` names exactly one flag id (the subjects with the most sessions of its
evidence first, then the most credit inside them) or exactly one column (numbers largest first, a
subject with no value last). There is no key that combines two flags and no rank: a sort is a way
to put one question first, and the subject's name settles every tie.
"""

from dataclasses import replace

from heartline.cohort.columns import Column, flag_credited_name, flag_sessions_name
from heartline.cohort.table import CohortTable
from heartline.flags.registry import Flag


def check_sort(sort: str | None, flags: list[Flag], columns: list[Column]) -> None:
    """Raises ValueError, saying what can be given, unless `sort` is None, one of the flags' ids
    or one of the columns' names."""
    if sort is None or sort in {f.id for f in flags} or sort in {c.name for c in columns}:
        return
    flag_ids = ", ".join(f.id for f in flags)
    names = ", ".join(c.name for c in columns)
    raise ValueError(
        f"cannot sort by {sort!r}: give one flag id ({flag_ids}) or one column ({names})"
    )


def ordered(table: CohortTable, sort: str | None, flags: list[Flag]) -> CohortTable:
    """`table` with its rows in the order `sort` names (`check_sort` has accepted it)."""
    at = {column.name: place for place, column in enumerate(table.columns)}
    rows = sorted(table.rows, key=_key(sort, at, {flag.id for flag in flags}))
    return replace(table, rows=tuple(rows))


def _key(sort: str | None, at: dict[str, int], flag_ids: set[str]):
    subject, label = at["subject"], at["label"]
    if sort is None or sort == "subject":
        return lambda row: row[subject]
    if sort == "label":
        return lambda row: (row[label] is None, row[label] or "", row[subject])
    if sort in flag_ids:
        sessions, credited = at[flag_sessions_name(sort)], at[flag_credited_name(sort)]
        return lambda row: (-row[sessions], -row[credited], row[subject])
    column = at[sort]
    return lambda row: (row[column] is None, -(row[column] or 0), row[subject])
