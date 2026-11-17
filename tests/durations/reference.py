"""Load the queries copied from Hackatime's source (src/heartline/durations/reference/)."""

from importlib.resources import files

from heartline.durations.scoped import double


def reference_sql(name: str, **fill: str) -> str:
    """The SQL of `reference/<name>` with its `{placeholders}` filled in.

    The header comments are dropped first: they quote Ruby such as `#{timeout}`, which
    `str.format` would read as a placeholder.
    """
    text = files("heartline.durations").joinpath(f"reference/{name}").read_text("utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
    return code.format(**fill)


def reference_total(con, name: str, relation: str, timeout: float) -> float:
    """What the upstream ungrouped query gives for `relation`, which needs an `id` column."""
    sql = reference_sql(name, relation=relation, timeout=double(timeout))
    return con.execute(sql).fetchall()[0][0]
