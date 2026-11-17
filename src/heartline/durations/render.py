"""Fill in a credit-table SQL template for the engines that are one query (Hackatime, WakaTime).

The templates in `sql/` share three placeholders: `scoped` (the narrowed rows), `groups` (the
quoted group columns, each followed by a comma) and `partition` (PARTITION BY and those columns).
Everything that goes into the SQL text is a fixed string or a column name checked by `EngineParams`.
"""

from importlib.resources import files

from heartline.durations.base import EngineParams
from heartline.durations.scoped import quote_identifier, scoped_rows


def render(name: str, relation: str, params: EngineParams, timeout: float, **fill: str):
    """The SQL of `sql/<name>` for `relation` and the named parameters it uses, as a pair."""
    scoped, parameters = scoped_rows(relation, params)
    columns = [quote_identifier(column) for column in params.group_by]
    template = files("heartline.durations").joinpath(f"sql/{name}").read_text("utf-8")
    sql = template.format(
        scoped=scoped,
        groups="".join(f"{column}, " for column in columns),
        partition=f"PARTITION BY {', '.join(columns)}" if columns else "",
        **fill,
    )
    return sql, parameters | {"timeout": timeout}
