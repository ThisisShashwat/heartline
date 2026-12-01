"""Where each flag found evidence, subject by subject (backlog T080, docs/cohort.md).

For every subject and every flag asked for: the pieces of evidence, the sessions that hold at least
one and the seconds of Hackatime credit inside those sessions, which are the numbers the cohort
table has (`subject.subject_flag_counts` is the one place they are made). Each flag comes with the
sentence that says what else could explain its evidence, and the table carries the sentence that a
flag is evidence and not a verdict.

**No column combines two flags and there is no rank.** A subject with evidence of three flags is
not worse than one with evidence of two: the flags ask different questions, each has an innocent
explanation, and a sum would put ten caveats into one number. `sort` takes exactly one flag id
(the subjects with the most sessions of evidence of that flag first) or exactly one column.
"""

from dataclasses import dataclass

import duckdb

from heartline.cohort.columns import (
    IDENTITY,
    Column,
    flag_columns,
    flag_credited_name,
    flag_rows_name,
    flag_sessions_name,
)
from heartline.cohort.order import check_sort
from heartline.cohort.parallel import check_workers, per_subject
from heartline.cohort.subject import FlagCount, Overrides, subject_flag_counts
from heartline.cohort.table import resolve_labels
from heartline.durations.base import EngineParams, check_zone
from heartline.flags.registry import NOT_A_VERDICT, Flag
from heartline.flags.rules import all_flags, get_flag
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, check_threshold
from heartline.store.queries import subjects


@dataclass(frozen=True)
class FlagInfo:
    id: str
    description: str
    caveat: str  # what else could explain the evidence
    settings: dict[str, float]  # every parameter with the value that was used
    role: str = "evidence"  # `evidence` or `context` (flags/registry.py ROLES)
    unit: str = "heartbeat"  # what one piece of evidence is a piece of
    look_next: str = ""


@dataclass(frozen=True)
class SubjectEvidence:
    subject: str
    label: str | None
    counts: dict[str, FlagCount]  # by flag id, in the order of `EvidenceTable.flags`


@dataclass(frozen=True)
class EvidenceTable:
    flags: tuple[FlagInfo, ...]
    columns: tuple[Column, ...]
    subjects: tuple[SubjectEvidence, ...]  # in the order `sort` names
    sort: str | None
    note: str = NOT_A_VERDICT


def evidence_columns(flags: list[Flag]) -> list[Column]:
    """`subject`, `label` and three columns for each flag: its pieces of evidence, the sessions
    that hold one and the credit inside those sessions."""
    columns = list(IDENTITY)
    for flag in flags:
        rows = Column(
            flag_rows_name(flag.id),
            "BIGINT",
            f"The pieces of evidence of {flag.id}.",
        )
        columns += [rows, *flag_columns(flag)]
    return columns


def build_evidence_table(
    con: duckdb.DuckDBPyConnection,
    params: EngineParams,
    flag_ids: list[str] | None = None,
    labels: dict[str, str | None] | None = None,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    overrides: Overrides | None = None,
    sort: str | None = None,
    workers: int = 1,
) -> EvidenceTable:
    """What the flags in `flag_ids` (all when None) found in every subject that has heartbeats.
    `sort` is one flag id or one column (`evidence_columns`); by subject name when None. `workers`
    subjects are read at once (`cohort.parallel`); the table is the same whatever it is.

    Raises ValueError for a flag or a sort that does not exist, a parameter a flag refuses, a time
    zone that does not exist, a threshold that is not positive, a label for an unknown subject and
    `workers` below 1.
    """
    check_workers(workers)
    check_zone(params.tz)
    check_threshold(threshold_s)
    flags = [get_flag(i) for i in dict.fromkeys(flag_ids)] if flag_ids else all_flags()
    for flag_id in overrides or {}:
        get_flag(flag_id)
    infos = tuple(
        FlagInfo(
            f.id,
            f.description,
            f.caveat,
            f.settings((overrides or {}).get(f.id)),
            f.role,
            f.unit,
            f.look_next,
        )
        for f in flags
    )
    columns = evidence_columns(flags)
    check_sort(sort, flags, columns)
    stored = subjects(con)
    labelled = resolve_labels(con, labels, stored)

    def evidence(cursor: duckdb.DuckDBPyConnection, subject: str) -> SubjectEvidence:
        counts = subject_flag_counts(cursor, subject, params, flags, threshold_s, overrides)
        return SubjectEvidence(subject, labelled.get(subject), counts)

    found = per_subject(con, stored, evidence, workers)
    ordered = _ordered(found, sort, {flag.id for flag in flags})
    return EvidenceTable(infos, tuple(columns), tuple(ordered), sort)


def _ordered(
    found: list[SubjectEvidence], sort: str | None, flag_ids: set[str]
) -> list[SubjectEvidence]:
    """By subject name unless `sort` names a flag (most sessions of its evidence first, then most
    pieces), `label` (those without one last) or a column of numbers (largest first)."""
    if sort is None or sort == "subject":
        return sorted(found, key=lambda item: item.subject)
    if sort == "label":
        return sorted(found, key=lambda item: (item.label is None, item.label or "", item.subject))
    if sort in flag_ids:
        return sorted(found, key=lambda item: _by_flag(item, sort))
    return sorted(found, key=lambda item: (-_numbers(item)[sort], item.subject))


def _by_flag(item: SubjectEvidence, flag_id: str) -> tuple:
    count = item.counts[flag_id]
    return (-count.sessions, -count.rows, item.subject)


def _numbers(item: SubjectEvidence) -> dict[str, float]:
    """The number each flag column holds for a subject, by column name."""
    numbers: dict[str, float] = {}
    for flag_id, count in item.counts.items():
        numbers[flag_rows_name(flag_id)] = count.rows
        numbers[flag_sessions_name(flag_id)] = count.sessions
        numbers[flag_credited_name(flag_id)] = count.credited_s
    return numbers


def as_dict(table: EvidenceTable) -> dict:
    """The table as plain data for JSON: the sentence, each flag with its caveat and the settings
    it used, the columns, and for each subject its counts by flag."""
    return {
        "note": table.note,
        "sort": table.sort,
        "flags": [
            {
                "id": info.id,
                "description": info.description,
                "role": info.role,
                "unit": info.unit,
                "caveat": info.caveat,
                "look_next": info.look_next,
                "settings": info.settings,
            }
            for info in table.flags
        ],
        "columns": [
            {"name": c.name, "dtype": c.dtype, "definition": c.definition} for c in table.columns
        ],
        "subjects": [
            {
                "subject": item.subject,
                "label": item.label,
                "flags": {
                    flag_id: {
                        "rows": count.rows,
                        "sessions": count.sessions,
                        "credited_s": count.credited_s,
                    }
                    for flag_id, count in item.counts.items()
                },
            }
            for item in table.subjects
        ],
    }
