"""Load the queries copied from Hackatime's source (src/heartline/durations/reference/)."""

import re
from importlib.resources import files
from pathlib import Path

from durations.spec import BARE
from heartline.durations.base import EngineParams
from heartline.durations.hackatime import Hackatime
from heartline.durations.scoped import double

HEARTBEATABLE = (
    Path(__file__).parents[2] / "vendor-src/hackatime/app/models/concerns/heartbeatable.rb"
)
STATS_CONTROLLER = (
    Path(__file__).parents[2] / "vendor-src/hackatime/app/controllers/api/v1/stats_controller.rb"
)


def upstream_day_expression(zone: str) -> str:
    """The group expression of `daily_durations`, read out of the vendored Ruby for `zone`."""
    found = re.search(r'day_trunc = Arel\.sql\("(.*?)"\)', HEARTBEATABLE.read_text("utf-8"))
    assert found, "daily_durations no longer builds `day_trunc` like this"
    return found[1].replace("#{timezone}", zone)


def reference_sql(name: str, **fill: str) -> str:
    """The SQL of `reference/<name>` with its `{placeholders}` filled in.

    The header comments are dropped first: they quote Ruby such as `#{timeout}`, which
    `str.format` would read as a placeholder.
    """
    text = files("heartline.durations").joinpath(f"reference/{name}").read_text("utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
    return code.format(**fill)


def reference_rows(con, name: str, relation: str, timeout: float, **fill: str) -> list[tuple]:
    """What an upstream query gives for `relation`, which needs an `id` column."""
    sql = reference_sql(name, relation=relation, timeout=double(timeout), **fill)
    return con.execute(sql).fetchall()


def reference_total(con, name: str, relation: str, timeout: float) -> float:
    """The one number the ungrouped query gives."""
    return reference_rows(con, name, relation, timeout)[0][0]


def engine_total(shared, timeout=None):
    """What the Hackatime engine credits in all, over the relation `load_bare` filled."""
    credits = Hackatime().credits(shared, BARE, EngineParams(timeout_s=timeout))
    return credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]


def engine_groups(shared, timeout=None, group_by=("project",), tz="UTC"):
    """Each group's credited seconds from the Hackatime engine, keyed by the group value."""
    params = EngineParams(timeout_s=timeout, group_by=group_by, tz=tz)
    credits = Hackatime().credits(shared, BARE, params)
    keys = ", ".join(f'"{column}"' for column in group_by)
    rows = credits.aggregate(f"{keys}, coalesce(sum(credit_s), 0)", keys).fetchall()
    return {row[0]: row[1] for row in rows}
