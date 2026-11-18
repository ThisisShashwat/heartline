"""The WakaTime engine: a gap counts in full when it is within the timeout, and not at all if not.

From WakaTime's documentation and FAQ, since the server is closed. The FAQ's example is two minutes
of typing, a 13 minute break and one more minute of typing: 3 minutes at a 10 minute timeout, and 16
at 15 and at 30 (tests/durations/test_wakatime.py).
"""

from __future__ import annotations  # keeps duckdb types out of the class, see decisions.md (T014)

from typing import TYPE_CHECKING, ClassVar

from heartline.durations.base import EngineParams, Fidelity, timeout_of
from heartline.durations.render import render

if TYPE_CHECKING:
    import duckdb

# ASSUMPTION: a gap of exactly the timeout still joins. The documentation says heartbeats "within"
# the timeout are joined and does not say which side an equal gap falls on, and the server cannot be
# read. Wakapi, which can, uses a strict `<`. This is the one place to change if that is learned.
BOUNDARY = "<="


class WakaTime:
    name: ClassVar[str] = "wakatime"
    fidelity: ClassVar[Fidelity] = "documented"
    default_timeout_s: ClassVar[float] = 900.0
    description: ClassVar[str] = (
        "A gap earns its full length when it is within the timeout (15 minutes by default) and "
        "nothing when it is longer. Not verified against the server, whose code is closed: this "
        "follows WakaTime's documentation and FAQ, and a gap of exactly the timeout is assumed to "
        "count."
    )
    grouping: ClassVar[str] = (
        "Gaps are measured inside each group, so the groups do not add up to the total."
    )

    def credits(
        self, con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams
    ) -> duckdb.DuckDBPyRelation:
        timeout = timeout_of(self, params)
        sql = render("wakatime_credits.sql", relation, params, timeout, within=BOUNDARY)
        return con.sql(sql)
