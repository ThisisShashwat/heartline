"""Which subject is what, for a cohort (backlog T077, docs/features.md).

`features.labels` gives a session the run it belongs to, from saved run windows. This gives a whole
subject its label, which is what a cohort needs when every person or agent was imported under a
subject of its own. The sources, in order:

1. a CSV with the header `subject,label`, one row per subject, which is what real labelled data
   arrives as;
2. the `synthetic` entry in the header of a file `heartline synth` wrote, which `import` stored in
   `imports.meta` and which names the profile's label;
3. none: the label is NULL. A label is never guessed from a subject's name or its behaviour.

A label from the CSV and one from a header for the same subject must be the same, because two
answers about one subject mean one of them is wrong, and nobody here can say which.
"""

import csv
import io
from pathlib import Path

import duckdb

from heartline.store.queries import subjects

HEADER = ["subject", "label"]
HEADER_LABELS = """
    SELECT subject, json_extract_string(meta, '$.export_info.synthetic.label') AS label
    FROM imports
    GROUP BY subject, label
    HAVING label IS NOT NULL AND label <> ''
    ORDER BY subject, label
"""


def subject_labels(
    con: duckdb.DuckDBPyConnection, labels_csv: Path | None = None
) -> dict[str, str | None]:
    """The label of every subject that has heartbeats, in name order, None for one nothing labels.

    Raises ValueError for a CSV that cannot be read or is not `subject,label` rows, naming the
    line (a subject the database does not have, an empty label, a subject listed twice), for a
    subject whose imports carry two different labels and for a CSV and a header that disagree.
    """
    stored = subjects(con)
    given = {} if labels_csv is None else _read_csv(labels_csv, stored)
    headers = _header_labels(con)
    return {
        subject: _settled(subject, given.get(subject), headers.get(subject)) for subject in stored
    }


def _settled(subject: str, given: str | None, header: str | None) -> str | None:
    if given is not None and header is not None and given != header:
        raise ValueError(
            f"subject {subject!r} is labelled {given!r} by the CSV "
            f"and {header!r} by its file header"
        )
    return given if given is not None else header


def _header_labels(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    found: dict[str, str] = {}
    for subject, label in con.execute(HEADER_LABELS).fetchall():
        if subject in found:
            raise ValueError(
                f"the imports of subject {subject!r} carry two labels: {found[subject]!r} "
                f"and {label!r}"
            )
        found[subject] = label
    return found


def _read_csv(path: Path, stored: list[str]) -> dict[str, str]:
    """The labels of the file at `path`, by subject. Every row is checked against `stored`."""
    try:
        text = path.read_bytes().decode("utf-8-sig")  # not read_text: it turns a lone CR into LF
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"cannot read {path}: {error}") from None
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows = (row for row in reader if row)  # a blank line is no row
    labels: dict[str, str] = {}
    lines: dict[str, int] = {}
    try:
        _check_header(next(rows, None), reader.line_num)
        for row in rows:
            subject, label = _row(row, reader.line_num, stored, lines)
            labels[subject], lines[subject] = label, reader.line_num
    except csv.Error as error:
        raise ValueError(f"{path}, line {reader.line_num}: {error}") from None
    return labels


def _check_header(row: list[str] | None, line: int) -> None:
    if row is None:
        raise ValueError(f"the file is empty: its first line must be the header {','.join(HEADER)}")
    if [cell.strip() for cell in row] != HEADER:
        raise ValueError(f"line {line}: the first line must be the header {','.join(HEADER)}")


def _row(row: list[str], line: int, stored: list[str], lines: dict[str, int]) -> tuple[str, str]:
    if len(row) != len(HEADER):
        raise ValueError(f"line {line}: expected {len(HEADER)} cells, found {len(row)}")
    subject, label = (cell.strip() for cell in row)
    if not subject:
        raise ValueError(f"line {line}: the subject is empty")
    if not label:
        raise ValueError(f"line {line}: the label of subject {subject!r} is empty")
    if subject in lines:
        raise ValueError(
            f"line {line}: subject {subject!r} is listed again (first on line {lines[subject]})"
        )
    if subject not in stored:
        raise ValueError(f"line {line}: subject {subject!r} has no heartbeats in the database")
    return subject, label
