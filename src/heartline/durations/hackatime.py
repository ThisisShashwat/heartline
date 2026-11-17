"""The Hackatime engine: every gap earns the lesser of the gap and the timeout (R1, R2).

Hackatime's `with_capped_duration` credits `LEAST(gap, 120 s)` for every gap, so a three hour gap
still earns two minutes. With `group_by` the gaps are measured inside each group (R2). The per-day
totals (R3) arrive with T017.
"""

from __future__ import annotations  # keeps duckdb types out of the class, see decisions.md (T014)

from importlib.resources import files
from typing import TYPE_CHECKING, ClassVar

from heartline.durations.base import EngineParams, Fidelity, timeout_of
from heartline.durations.scoped import quote_identifier, scoped_rows

if TYPE_CHECKING:
    import duckdb


class Hackatime:
    name: ClassVar[str] = "hackatime"
    # Becomes "reference-sql" when T014a and T016a vendor the upstream queries and the fragment
    # test of T015a exists.
    fidelity: ClassVar[Fidelity] = "documented"
    default_timeout_s: ClassVar[float] = 120.0

    def credits(
        self, con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams
    ) -> duckdb.DuckDBPyRelation:
        scoped, parameters = scoped_rows(relation, params)
        parameters["timeout"] = timeout_of(self, params)
        columns = [quote_identifier(column) for column in params.group_by]
        sql = _template().format(
            scoped=scoped,
            groups="".join(f"{column}, " for column in columns),
            partition=f"PARTITION BY {', '.join(columns)}" if columns else "",
        )
        return con.sql(sql, params=parameters)


def _template() -> str:
    return files("heartline.durations").joinpath("sql/hackatime_credits.sql").read_text("utf-8")
