"""Fill in a credit-table SQL template for the engines that are one query (Hackatime, WakaTime).

The templates in `sql/` share four placeholders: `scoped` (the narrowed rows), `groups` (the quoted
group columns, each followed by a comma), `partition` (PARTITION BY and those columns) and
`timeout`. Everything that goes into the SQL text is a fixed string, a number written as a DOUBLE
literal, or a column name checked by `EngineParams`.
"""

from importlib.resources import files

from heartline.durations.base import EngineParams
from heartline.durations.scoped import double, quote_identifier, scoped_rows


def render(name: str, relation: str, params: EngineParams, timeout: float, **fill: str) -> str:
    """The SQL of `sql/<name>` for the heartbeats in `relation`."""
    columns = [quote_identifier(column) for column in params.group_by]
    template = files("heartline.durations").joinpath(f"sql/{name}").read_text("utf-8")
    return template.format(
        scoped=scoped_rows(relation, params),
        groups="".join(f"{column}, " for column in columns),
        partition=f"PARTITION BY {', '.join(columns)}" if columns else "",
        timeout=double(timeout),
        **fill,
    )
