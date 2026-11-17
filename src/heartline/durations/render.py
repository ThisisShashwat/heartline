"""Fill in a credit-table SQL template for the engines that are one query (Hackatime, WakaTime).

The templates in `sql/` share five placeholders: `scoped` (the narrowed rows), `group_values` (what
each group column is computed as, each followed by a comma), `groups` (the group names, each
followed by a comma), `partition` (PARTITION BY and what the groups are computed as) and `timeout`.
Everything that goes into the SQL text is a fixed string, a number written as a DOUBLE literal, or
a name checked by `EngineParams`.
"""

from importlib.resources import files

from heartline.durations.base import DAY, EngineParams
from heartline.durations.scoped import double, quote_identifier, scoped_rows, text


def group_expression(column: str, params: EngineParams) -> str:
    """The SQL a group column stands for: the column, or the local day for `day`.

    The day is the expression of Hackatime's `daily_durations` (heartbeatable.rb, commit 64955ee0,
    Copyright (c) 2026 Hack Club, MIT License), `DATE_TRUNC('day', to_timestamp(time) AT TIME ZONE
    zone)`, cast to a DATE so the group reads as a date. tests/durations/test_reference.py runs the
    upstream text beside it.
    """
    if column == DAY:
        local = f"to_timestamp(time) AT TIME ZONE {text(params.tz)}"
        return f"CAST(date_trunc('day', {local}) AS DATE)"
    return quote_identifier(column)


def render(name: str, relation: str, params: EngineParams, timeout: float, **fill: str) -> str:
    """The SQL of `sql/<name>` for the heartbeats in `relation`."""
    names = [quote_identifier(column) for column in params.group_by]
    values = [group_expression(column, params) for column in params.group_by]
    template = files("heartline.durations").joinpath(f"sql/{name}").read_text("utf-8")
    return template.format(
        scoped=scoped_rows(relation, params),
        group_values="".join(
            f"{value} AS {alias}, " for value, alias in zip(values, names, strict=True)
        ),
        groups="".join(f"{alias}, " for alias in names),
        partition=f"PARTITION BY {', '.join(values)}" if values else "",
        timeout=double(timeout),
        **fill,
    )
