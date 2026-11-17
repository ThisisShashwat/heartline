"""The executable spec the Hackatime engine is held to (architecture.md section 7.3, layer 1).

Plain Python and obviously correct, so a SQL port that agrees with it on every generated input is
right. It is deliberately not shared with the engine in any way.
"""

from itertools import pairwise

# A table of only `seq` and `time`, all an engine reads from a relation (conftest `load_bare`).
BARE = "bare_heartbeats"


def spec_credits(rows, timeout):
    """`rows` are (seq, time) pairs. Returns (owner_seq, prev_seq, gap, credit, outcome) per row.

    Sort by (time, seq). The first row credits 0. Every later row earns the lesser of its gap to
    the row before it and the timeout, and the gap is `joined` when it fits and `capped` when not.
    """
    ordered = sorted(rows, key=lambda row: (row[1], row[0]))
    table = [(ordered[0][0], None, None, 0.0, "first")] if ordered else []
    for (prev_seq, prev_time), (seq, time) in pairwise(ordered):
        gap = time - prev_time
        table.append(
            (seq, prev_seq, gap, min(gap, timeout), "joined" if gap <= timeout else "capped")
        )
    return table


def spec_wakatime_credits(rows, timeout):
    """The same table for the WakaTime rule: a gap within the timeout earns all of it, else 0."""
    ordered = sorted(rows, key=lambda row: (row[1], row[0]))
    table = [(ordered[0][0], None, None, 0.0, "first")] if ordered else []
    for (prev_seq, prev_time), (seq, time) in pairwise(ordered):
        gap = time - prev_time
        table.append(
            (seq, prev_seq, gap, gap, "joined")
            if gap <= timeout
            else (seq, prev_seq, gap, 0.0, "dropped")
        )
    return table


def spec_grouped_credits(rows, timeout):
    """`rows` are (seq, time, group) triples. The spec above inside each group, by `owner_seq`.

    A gap between two groups belongs to neither, so it earns nothing, and a gap inside a group
    may span another group's heartbeats. A group value of None is a group like any other.
    """
    table = []
    for group in {row[2] for row in rows}:
        members = [(seq, time) for seq, time, member in rows if member == group]
        table += [(group, *credit) for credit in spec_credits(members, timeout)]
    return sorted(table, key=lambda row: row[1])


def grouped_rows(credits, *columns):
    """A grouped credit table as (*columns, owner_seq, prev_seq, gap_s, credit_s, outcome)."""
    shown = ", ".join([*columns, "owner_seq", "prev_seq", "gap_s", "credit_s", "outcome"])
    return credits.order("owner_seq").project(shown).fetchall()


def credit_rows(credits):
    """A credit table as (owner_seq, prev_seq, gap_s, credit_s, outcome) in (time, seq) order."""
    ordered = credits.order("time, owner_seq")
    return ordered.project("owner_seq, prev_seq, gap_s, credit_s, outcome").fetchall()
