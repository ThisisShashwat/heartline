"""The Hackatime engine: every gap earns the lesser of the gap and the timeout (R1, R2).

Hackatime's `with_capped_duration` credits `LEAST(gap, 120 s)` for every gap, so a three hour gap
still earns two minutes. With `group_by` the gaps are measured inside each group (R2). The per-day
totals (R3) arrive with T017.
"""

from __future__ import annotations  # keeps duckdb types out of the class, see decisions.md (T014)

from typing import TYPE_CHECKING, ClassVar

from heartline.durations.base import EngineParams, Fidelity, timeout_of
from heartline.durations.render import render

if TYPE_CHECKING:
    import duckdb


class Hackatime:
    name: ClassVar[str] = "hackatime"
    # Becomes "reference-sql" when T014a and T016a vendor the upstream queries and the fragment
    # test of T015a exists.
    fidelity: ClassVar[Fidelity] = "documented"
    default_timeout_s: ClassVar[float] = 120.0
    description: ClassVar[str] = (
        "Every gap between consecutive heartbeats earns the lesser of the gap and the timeout, "
        "so a long gap still earns the timeout. Written from the rule in Hackatime's source, "
        "not yet compared with its query."
    )

    def credits(
        self, con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams
    ) -> duckdb.DuckDBPyRelation:
        sql, parameters = render(
            "hackatime_credits.sql", relation, params, timeout_of(self, params)
        )
        return con.sql(sql, params=parameters)
