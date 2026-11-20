"""A subject whose data names a person, for the tests of the redacted report (T072).

The subject is `alice-smith`, whose work is a project called `secret-thing` in
`/home/alice/secret-thing`, on the machine `alice-laptop`, on the branch `feature-x`.

The credits (Hackatime's rule per project, worked out by hand):
  secret-thing  day 1: 41 beats 60 s apart (40 gaps, 2,400 s), day 2: 11 beats 45 s apart (450 s),
                and the gap between the two days, which the 120 s cap credits as 120 s: 2,970 s
  side-quest    day 1: 41 beats 30 s apart (1,200 s)
  tiny-one      day 5: 3 beats 10 s apart (20 s)
No two projects tie, so the order of a table does not depend on the names.
"""

import duckdb

from factories import heartbeat
from heartline.report import redact
from heartline.report.model import Evidence
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

SALT = bytes(range(32))
SUBJECT = "alice-smith"
BASE = 1_700_006_400.0  # 2023-11-15 00:00:00 UTC, a Wednesday
DAY_S = 86_400
REAL_NAMES = [
    "secret-thing",
    "side-quest",
    "tiny-one",
    SUBJECT,
    "alice-laptop",
    "feature-x",
    "alice",
]


def run(project, start, step, count, **fixed):
    """`count` heartbeats `step` seconds apart from `start`, in a folder named after the project."""
    return [
        heartbeat(
            time=start + n * step,
            entity=f"/home/alice/{project}/src/file{n % 3}.py",
            project=project,
            machine="alice-laptop",
            branch="feature-x",
            language="Python",
            **fixed,
        )
        for n in range(count)
    ]


def stored_rows():
    return [
        *run("secret-thing", BASE + 9 * 3600, 60, 41),
        *run("side-quest", BASE + 11 * 3600, 30, 41),
        *run("secret-thing", BASE + DAY_S + 9 * 3600, 45, 11),
        *run("tiny-one", BASE + 4 * DAY_S + 9 * 3600, 10, 3),
    ]


def plant(monkeypatch, text):
    """Make the builder of the redacted report put `text` in a flag's evidence, as a rule that
    quoted a name would."""
    real = redact.build_report

    def planted(*args, **kwargs):
        report = real(*args, **kwargs)
        evidence = Evidence(seq=1, start_time=1.0, end_time=2.0, value=1.0, detail=text)
        first, *rest = report.flags.flags
        first = first.model_copy(update={"evidence": [evidence], "evidence_count": 1})
        flags = report.flags.model_copy(update={"flags": [first, *rest]})
        return report.model_copy(update={"flags": flags})

    monkeypatch.setattr(redact, "build_report", planted)


def stored(rows=None, subject=SUBJECT):
    """An in-memory database holding `rows` (the dataset above by default) under `subject`."""
    con = duckdb.connect()
    migrate(con)
    insert_batch(
        con, create_import(con, subject, "hackatime-export"), subject, rows or stored_rows()
    )
    return con
