"""What each session looked like: its span, what each engine credits for it, how much of it was
writing, and which projects and languages it touched (backlog T024).

The credit of a session is the credit of the gaps *inside* it: a credit-table row belongs to the
heartbeat that ends its gap (`seq`), and counts for the session when that heartbeat is not the
session's first. The gap into a session's first heartbeat is between two sessions and belongs to
neither, so for each engine the credit inside every session plus the credit between sessions is the
engine's total over the same heartbeats. The credit ratio is the credit inside a session over its
wall time (last heartbeat minus first), so it needs a session of more than one instant.
"""

from dataclasses import dataclass, replace

import duckdb

from heartline.durations.base import EngineParams, timeout_of
from heartline.durations.registry import ENGINES, get_engine
from heartline.durations.report import resolve_subject, subject_relation
from heartline.durations.scoped import quote_identifier
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, sessionized

MIX_COLUMNS = ("project", "language")


@dataclass(frozen=True)
class Share:
    value: str | None  # None is the heartbeats that have no value
    heartbeats: int
    share: float  # of the session's heartbeats


@dataclass(frozen=True)
class SessionMetrics:
    session: int  # from 0, in time order
    start: float
    end: float
    heartbeats: int
    writes: int  # heartbeats with `is_write` true
    known_writes: int  # heartbeats where `is_write` is known (not NULL)
    credited_s: dict[str, float]  # per engine: the credit of the gaps inside the session
    projects: list[Share]  # most heartbeats first
    languages: list[Share]

    @property
    def wall_s(self) -> float:
        return self.end - self.start

    @property
    def write_ratio(self) -> float | None:
        """Writes over the heartbeats that say whether they are one. None when none does."""
        return self.writes / self.known_writes if self.known_writes else None

    def credit_ratio(self, engine: str) -> float | None:
        """The engine's credit over the wall time. None for a session that is one instant."""
        return self.credited_s[engine] / self.wall_s if self.wall_s > 0 else None


@dataclass(frozen=True)
class EngineUsed:
    name: str
    fidelity: str
    timeout_s: float
    inside_s: float  # the credit inside the sessions, all of them
    between_s: float  # the credit of the gaps between sessions

    @property
    def total_s(self) -> float:
        return self.inside_s + self.between_s


@dataclass(frozen=True)
class SessionReport:
    subject: str
    threshold_s: float
    engines: list[EngineUsed]
    sessions: list[SessionMetrics]  # oldest first


def build_session_report(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    engine_names: list[str] | None,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> SessionReport:
    """Every engine of `engine_names` (all registered ones when None) over the same heartbeats.

    `params` gives the scope, the window, the zone and a timeout for every engine (each engine's
    own when it has none). Raises ValueError for anything the user chose wrongly.
    """
    engines = [get_engine(name) for name in dict.fromkeys(engine_names or ENGINES)]
    ungrouped = replace(params, group_by=())
    subject = resolve_subject(con, subject)
    with (
        subject_relation(con, subject) as relation,
        sessionized(con, relation, ungrouped, threshold_s) as members,
    ):
        core = _core(con, members, relation)
        mixes = [_mix(con, members, relation, column) for column in MIX_COLUMNS]
        table = con.table(members)
        credits = {
            e.name: session_credit(table, e.credits(con, relation, ungrouped)) for e in engines
        }
    sessions = [
        SessionMetrics(
            session,
            start,
            end,
            count,
            writes,
            known,
            {name: credit.get(session, (0.0, 0.0))[0] for name, credit in credits.items()},
            *(mix.get(session, []) for mix in mixes),
        )
        for session, start, end, count, writes, known in core
    ]
    used = [
        EngineUsed(
            engine.name,
            engine.fidelity,
            timeout_of(engine, ungrouped),
            sum(inside for inside, _ in credits[engine.name].values()),
            sum(lead_in for _, lead_in in credits[engine.name].values()),
        )
        for engine in engines
    ]
    return SessionReport(subject, threshold_s, used, sessions)


def _core(con, members: str, relation: str) -> list[tuple]:
    """Per session: number, first and last time, heartbeats, writes and heartbeats that know."""
    sql = f"""
        SELECT m.session, min(m.time), max(m.time), count(*),
               count(*) FILTER (WHERE h.is_write), count(h.is_write)
        FROM {quote_identifier(members)} AS m JOIN {quote_identifier(relation)} AS h USING (seq)
        GROUP BY m.session ORDER BY m.session
    """
    return con.sql(sql).fetchall()


def _mix(con, members: str, relation: str, column: str) -> dict[int, list[Share]]:
    """Per session, the values of `column` with their share of the heartbeats, most common first."""
    sql = f"""
        SELECT m.session, h.{quote_identifier(column)}, count(*)
        FROM {quote_identifier(members)} AS m JOIN {quote_identifier(relation)} AS h USING (seq)
        GROUP BY m.session, h.{quote_identifier(column)}
    """
    counts: dict[int, list[tuple[str | None, int]]] = {}
    for session, value, count in con.sql(sql).fetchall():
        counts.setdefault(session, []).append((value, count))
    return {session: _shares(values) for session, values in counts.items()}


def _shares(values: list[tuple[str | None, int]]) -> list[Share]:
    total = sum(count for _, count in values)
    ranked = sorted(values, key=lambda item: (-item[1], item[0] is None, item[0] or ""))
    return [Share(value, count, count / total) for value, count in ranked]


def session_credit(
    members: duckdb.DuckDBPyRelation, credits: duckdb.DuckDBPyRelation
) -> dict[int, tuple[float, float]]:
    """Per session: the credit inside it and the credit of the gap into its first heartbeat.

    `members` is the sessionizer's rows (`seq`, `starts`, `session`) and `credits` an engine's
    credit table over the same heartbeats. A heartbeat the engine has no row for (Wakapi drops
    some) earns nothing here.
    """
    joined = members.set_alias("m").join(credits.set_alias("c"), "m.seq = c.seq", how="left")
    rows = joined.aggregate(
        "m.session, "
        "coalesce(sum(c.credit_s) FILTER (WHERE NOT m.starts), 0.0), "
        "coalesce(sum(c.credit_s) FILTER (WHERE m.starts), 0.0)",
        "m.session",
    ).fetchall()
    return {session: (inside, lead_in) for session, inside, lead_in in rows}


def as_dict(report: SessionReport, kept: list[SessionMetrics], tz: str) -> dict:
    """The JSON of `heartline sessions --json`: the engines' totals and the sessions in `kept`
    (a command may list fewer than the report holds)."""
    return {
        "subject": report.subject,
        "threshold_s": report.threshold_s,
        "tz": tz,
        "engines": [
            {
                "engine": used.name,
                "fidelity": used.fidelity,
                "timeout_s": used.timeout_s,
                "inside_s": used.inside_s,
                "between_s": used.between_s,
                "total_s": used.total_s,
            }
            for used in report.engines
        ],
        "sessions": [session_dict(session) for session in kept],
    }


def session_dict(session: SessionMetrics) -> dict:
    return {
        "session": session.session,
        "start": session.start,
        "end": session.end,
        "wall_s": session.wall_s,
        "heartbeats": session.heartbeats,
        "write_ratio": session.write_ratio,
        "credit": {
            name: {"credited_s": credited, "ratio": session.credit_ratio(name)}
            for name, credited in session.credited_s.items()
        },
        "projects": [share_dict(share) for share in session.projects],
        "languages": [share_dict(share) for share in session.languages],
    }


def share_dict(share: Share) -> dict:
    return {"value": share.value, "heartbeats": share.heartbeats, "share": share.share}
