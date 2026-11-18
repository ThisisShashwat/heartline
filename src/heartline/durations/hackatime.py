"""The Hackatime engine: every gap earns the lesser of the gap and the timeout (R1, R2).

Hackatime's `with_capped_duration` credits `LEAST(gap, 120 s)` for every gap, so a three hour gap
still earns two minutes. With `group_by` the gaps are measured inside each group (R2). The per-day
totals (R3) arrive with T017.
"""

from __future__ import annotations  # keeps duckdb types out of the class, see decisions.md (T014)

from typing import TYPE_CHECKING, ClassVar

from heartline.durations.base import EngineParams, Fidelity, timeout_of
from heartline.durations.render import render
from heartline.durations.scopes import VALID_TIMESTAMPS

if TYPE_CHECKING:
    import duckdb


class Hackatime:
    name: ClassVar[str] = "hackatime"
    # The ungrouped and the grouped totals are held to the vendored queries in durations/reference/
    # on every generated input (tests/durations/test_reference.py), the day grouping included.
    fidelity: ClassVar[Fidelity] = "reference-sql"
    default_timeout_s: ClassVar[float] = 120.0
    description: ClassVar[str] = (
        "Every gap between consecutive heartbeats earns the lesser of the gap and the timeout, "
        "so a long gap still earns the timeout. The totals, grouped or not, match Hackatime's own "
        "queries, copied from its source, on every input tested."
    )
    grouping: ClassVar[str] = (
        "Gaps are measured inside each group, so the groups do not add up to the total."
    )

    def credits(
        self, con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams
    ) -> duckdb.DuckDBPyRelation:
        sql = render(
            "hackatime_credits.sql",
            relation,
            params,
            timeout_of(self, params),
            valid=VALID_TIMESTAMPS,
        )
        return con.sql(sql)
