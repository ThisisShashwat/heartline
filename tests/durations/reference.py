"""Load the queries copied from Hackatime's source (src/heartline/durations/reference/)."""

import re
from importlib.resources import files
from pathlib import Path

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
