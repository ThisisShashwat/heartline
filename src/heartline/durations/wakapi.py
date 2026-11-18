"""The Wakapi engine: a gap earns its length when it is below the timeout, and nothing otherwise.

A port of `DurationService.getLive` (services/duration.go) and the models it uses, Wakapi at commit
5db74df7136c592c6bdaa9be3978bc6ec8d0e41d, Copyright (c) 2016, MIT License (vendor-src/wakapi). The
SQL is sql/wakapi_credits.sql, where the file explains why the loop is a query. The loop it is
ported from, with each name as upstream writes it:

    sameDay := datetime.BeginOfDay(d1.Time.T().In(user.TZ())).Equal(
        datetime.BeginOfDay(latest.Time.T().In(user.TZ())))
    dur := condition.Ternary[bool, time.Duration](sameDay,
        d1.Time.T().Sub(latest.Time.T().Add(latest.Duration)), 0)
    latest.Duration += condition.Ternary[bool, time.Duration](dur < heartbeatsTimeout,
        dur, heartbeatPadding)
    if dur >= heartbeatsTimeout || latest.GroupHash != d1.GroupHash || !sameDay {

and what it drops before the loop (models/heartbeat.go):

    var ExcludeFromDurations = []HeartbeatExclusionFilter{
        {Type: HeartbeatTypeApp, Category: HeartbeatCategoryAiCoding},
    }

(Lines are wrapped here, so they equal the source once all whitespace is removed, which is how
tests/durations/test_wakapi.py checks them against the vendored Go.) The same test runs a literal
Python port of the whole loop beside this query on every generated input.

Not modelled, because they are Wakapi's ingest or its user settings and not `getLive`: times are
not rounded to the millisecond Wakapi stores (the credits differ by under a millisecond per
duration), category and names are not defaulted or canonicalised as `Sanitize` does, language
mappings are not applied, and the zone is `EngineParams.tz` where Wakapi uses the user's.
"""

from __future__ import annotations  # keeps duckdb types out of the class, see decisions.md (T014)

from typing import TYPE_CHECKING, ClassVar

from heartline.durations.base import EngineParams, Fidelity, check_zone, timeout_of
from heartline.durations.render import render
from heartline.durations.scoped import quote_identifier, text

if TYPE_CHECKING:
    import duckdb


def owner_groups(params: EngineParams) -> str:
    """Each group column as the previous heartbeat has it: the one whose duration gets the credit.

    The first heartbeat has no previous one and owns itself.
    """
    names = [quote_identifier(column) for column in params.group_by]
    return "".join(
        f"CASE WHEN lag(seq) OVER ordered IS NULL THEN {name} ELSE lag({name}) OVER ordered END "
        f"AS {name}, "
        for name in names
    )


class Wakapi:
    name: ClassVar[str] = "wakapi"
    # The query is held to a literal port of the loop on every generated input. The Go source is
    # read, not run, and the rest of Wakapi (repositories, ingest) is not vendored.
    fidelity: ClassVar[Fidelity] = "reference-code"
    default_timeout_s: ClassVar[float] = 600.0
    description: ClassVar[str] = (
        "A gap earns its full length when it is below the timeout (10 minutes by default, "
        "strictly) and nothing otherwise, measured inside one local day (see --tz). A gap is also "
        "cut where project, language, editor, OS, machine, category, AI model, branch or file "
        "extension changes, but still earns what it is worth. Heartbeats of type app and category "
        "ai coding are dropped first. Ported from Wakapi's source and checked against a literal "
        "port of its loop, not run against Wakapi."
    )
    grouping: ClassVar[str] = (
        "Each gap is credited to the group of the heartbeat before it, as Wakapi credits the "
        "duration being extended, so the groups add up to the total."
    )

    def credits(
        self, con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams
    ) -> duckdb.DuckDBPyRelation:
        check_zone(params.tz)
        sql = render(
            "wakapi_credits.sql",
            relation,
            params,
            timeout_of(self, params),
            zone=text(params.tz),
            owner_groups=owner_groups(params),
        )
        return con.sql(sql)
