"""The entity features on six sessions worked out by hand.

Heartbeats start at 09:00:00 UTC on 14 November 2023 and the session threshold is 900 s. Each line
is the offset, the entity and the project (all `file` heartbeats unless it says otherwise):

    session 0:   0 /src/a.py p1     10 /src/b.py p1     20 /src/a.py p1     30 /src/a.py p1
                40 /lib/c.go p2     50 /src/b.py p2     60 /home/u.x/d p2   120 /src/E.PY p1
    session 1:  5000 /src/a.py p1
    session 2:  10000, 10010 and 10020, all /src/a.py p1
    session 3:  20000 github.com and 20010 docs.python.org, type domain, no project
    session 4:  30000 /x/a.py, 30010 no entity, 30020 /x/b.py, 30030 /x/a.py, all p1
    session 5:  40000 C:\\proj\\main.RS, 40010 C:\\proj\\.gitignore, 40020 /src/Makefile,
                40030 /tmp/archive.tar.gz

Session 0 has 8 heartbeats over 120 s and 5 entities (a.py, b.py, c.go, d, E.PY).
  switches: a to b (10), b to a (20), a to c (40), c to b (50), b to d (60), d to E.PY (120). The
    heartbeat at 30 stays on a.py and is not one. 6 switches over 2 minutes is 3 per minute.
  revisits: b to a (a.py was seen at 0) and c to b (b.py was seen at 10) go back; the other four go
    to an entity not seen before (E.PY is not a.py): 2 of 6, one third.
  extensions: a.py three times, b.py twice and E.PY once are `py` (lower case), c.go is `go` and
    `/home/u.x/d` has none because the dot is in a directory. 6 `py` and 1 `go` of 7:
    -(6/7 log2 6/7 + 1/7 log2 1/7) = 0.5917 bits.
  projects: p1, p1, p1, p1, p2 (a switch at 40), p2, p2, p1 (a switch at 120): 2.
Session 1: one heartbeat, no switch to count (NULL, over a wall time of 0), one extension (0 bits).
Session 2: one entity, 0 switches over 20 s is 0.0 per minute, no switch so no revisit rate (NULL).
Session 3: two domains, one switch in 10 s is 6 per minute, not a revisit (0.0). A domain has no
  extension (`docs.python.org` is not `org`), so the entropy is NULL, and no project means no
  project switch.
Session 4: the heartbeat with no entity ends no switch and starts none, so the only switch is b.py
  to a.py at 30 (1 in 30 s is 2 per minute), a revisit (1.0). 2 entities, all `py`: 0 bits.
Session 5: `main.RS` is `rs`, `.gitignore` is `gitignore`, `Makefile` has none, `archive.tar.gz` is
  `gz`: three extensions once each, log2(3) bits. 4 entities, 3 switches in 30 s is 6 per minute.
"""

import math

import pytest

from factories import heartbeat
from features.evaluation import NINE, assert_same, evaluate
from heartline.features.groups import entity

FILE, DOMAIN = "file", "domain"
BEATS = [
    # offset, entity, project, type
    (0, "/src/a.py", "p1", FILE),
    (10, "/src/b.py", "p1", FILE),
    (20, "/src/a.py", "p1", FILE),
    (30, "/src/a.py", "p1", FILE),
    (40, "/lib/c.go", "p2", FILE),
    (50, "/src/b.py", "p2", FILE),
    (60, "/home/u.x/d", "p2", FILE),
    (120, "/src/E.PY", "p1", FILE),
    (5000, "/src/a.py", "p1", FILE),
    (10_000, "/src/a.py", "p1", FILE),
    (10_010, "/src/a.py", "p1", FILE),
    (10_020, "/src/a.py", "p1", FILE),
    (20_000, "github.com", None, DOMAIN),
    (20_010, "docs.python.org", None, DOMAIN),
    (30_000, "/x/a.py", "p1", FILE),
    (30_010, None, "p1", FILE),
    (30_020, "/x/b.py", "p1", FILE),
    (30_030, "/x/a.py", "p1", FILE),
    (40_000, "C:\\proj\\main.RS", None, FILE),
    (40_010, "C:\\proj\\.gitignore", None, FILE),
    (40_020, "/src/Makefile", None, FILE),
    (40_030, "/tmp/archive.tar.gz", None, FILE),
]

GOLDEN = [
    {
        "distinct_entities": 5,
        "entity_switches_per_min": 3.0,
        "revisit_rate": 1 / 3,
        "extension_entropy": -(6 / 7 * math.log2(6 / 7) + 1 / 7 * math.log2(1 / 7)),
        "project_switches": 2,
    },
    {
        "distinct_entities": 1,
        "entity_switches_per_min": None,
        "revisit_rate": None,
        "extension_entropy": 0.0,
        "project_switches": 0,
    },
    {
        "distinct_entities": 1,
        "entity_switches_per_min": 0.0,
        "revisit_rate": None,
        "extension_entropy": 0.0,
        "project_switches": 0,
    },
    {
        "distinct_entities": 2,
        "entity_switches_per_min": 6.0,
        "revisit_rate": 0.0,
        "extension_entropy": None,
        "project_switches": 0,
    },
    {
        "distinct_entities": 2,
        "entity_switches_per_min": 2.0,
        "revisit_rate": 1.0,
        "extension_entropy": 0.0,
        "project_switches": 0,
    },
    {
        "distinct_entities": 4,
        "entity_switches_per_min": 6.0,
        "revisit_rate": 0.0,
        "extension_entropy": math.log2(3),
        "project_switches": 0,
    },
]


@pytest.fixture
def golden(con, store):
    store(
        [
            heartbeat(
                time=NINE + at,
                # Every heartbeat has its own key, so the same entity at two times is two rows.
                entity=name,
                project=project,
                type=kind,
                category="browsing" if kind == DOMAIN else "coding",
            )
            for at, name, project, kind in BEATS
        ]
    )
    return evaluate(con, entity.FEATURES)


def test_there_is_one_row_per_session_in_time_order(golden):
    assert [row["session"] for row in golden] == list(range(6))


@pytest.mark.parametrize("session", range(6))
def test_each_session_has_the_numbers_worked_out_by_hand(golden, session):
    assert_same(golden[session], GOLDEN[session])


def test_every_entity_feature_has_a_golden():
    assert [f.name for f in entity.FEATURES] == list(GOLDEN[0])
    assert all(list(row) == list(GOLDEN[0]) for row in GOLDEN)


def test_the_gap_between_sessions_is_not_a_switch(con, store):
    # Two sessions of one heartbeat each on different entities: no switch in either, and the 4,000 s
    # between them is not counted into the first heartbeat of the second.
    store(
        [
            heartbeat(time=NINE, entity="/a.py"),
            heartbeat(time=NINE + 4000, entity="/b.py"),
        ]
    )
    rows = evaluate(con, entity.FEATURES)
    assert [r["entity_switches_per_min"] for r in rows] == [None, None]
    assert [r["revisit_rate"] for r in rows] == [None, None]


def test_an_entity_seen_in_an_earlier_session_is_not_a_revisit(con, store):
    # a.py, b.py, then a long pause, then a.py, b.py again. The second session's switch (a to b)
    # goes to an entity that the session has not seen, whatever an earlier session did.
    store(
        [
            heartbeat(time=NINE, entity="/a.py"),
            heartbeat(time=NINE + 10, entity="/b.py"),
            heartbeat(time=NINE + 5000, entity="/a.py"),
            heartbeat(time=NINE + 5010, entity="/b.py"),
        ]
    )
    assert [r["revisit_rate"] for r in evaluate(con, entity.FEATURES)] == [0.0, 0.0]


def test_the_columns_a_group_adds_are_per_heartbeat_and_do_not_leak_across_sessions(con, store):
    store(
        [
            heartbeat(time=NINE, entity="/a.py", project="p1"),
            heartbeat(time=NINE + 4000, entity="/b.py", project="p2"),
        ]
    )
    # Different projects, but in different sessions: neither has a project switch.
    assert [r["project_switches"] for r in evaluate(con, entity.FEATURES)] == [0, 0]
