"""The Hackatime engine: every gap earns the lesser of the gap and the timeout (R1, ungrouped).

Hackatime's `with_capped_duration` credits `LEAST(gap, 120 s)` for every gap, so a three hour gap
still earns two minutes. Grouped and per-day totals (R2, R3) arrive with T016 and T017.
"""

from __future__ import annotations  # keeps duckdb types out of the class, see decisions.md (T014)

from importlib.resources import files
from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    import duckdb

from heartline.durations.base import EngineParams, Fidelity, timeout_of
from heartline.durations.scoped import scoped_rows


class Hackatime:
    name: ClassVar[str] = "hackatime"
    # Becomes "reference-sql" when T014a vendors the upstream query and the fragment test exists.
    fidelity: ClassVar[Fidelity] = "documented"
    default_timeout_s: ClassVar[float] = 120.0

    def credits(
        self, con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams
    ) -> duckdb.DuckDBPyRelation:
        if params.group_by:
            raise ValueError("the hackatime engine does not group yet (R2 arrives with T016)")
        scoped, parameters = scoped_rows(relation, params)
        parameters["timeout"] = timeout_of(self, params)
        return con.sql(_template().format(scoped=scoped), params=parameters)


def _template() -> str:
    return files("heartline.durations").joinpath("sql/hackatime_ungrouped.sql").read_text("utf-8")
