"""The pydantic Heartbeat and the heartbeats table must describe the same columns."""

import pytest

from heartline.model.heartbeat import Heartbeat
from heartline.store.connect import connect
from heartline.store.migrate import migrate

# Columns the store fills in, so the model does not have them.
STORE_OWNED = {
    "seq": "BIGINT",
    "subject": "VARCHAR",
    "import_id": "BIGINT",
    "dedupe_key": "VARCHAR",
}

INTEGER_MAX = 2**31 - 1
BIGINT_MAX = 2**63 - 1


@pytest.fixture
def columns(tmp_path):
    con = connect(tmp_path / "schema.duckdb")
    migrate(con)
    rows = con.execute(
        "SELECT column_name, data_type, is_nullable = 'YES' FROM information_schema.columns "
        "WHERE table_name = 'heartbeats'"
    ).fetchall()
    con.close()
    return {name: (data_type, nullable) for name, data_type, nullable in rows}


def duckdb_type(schema: dict) -> str:
    if schema["type"] == "array":
        return duckdb_type(schema["items"]) + "[]"
    if schema["type"] == "integer":
        return {INTEGER_MAX: "INTEGER", BIGINT_MAX: "BIGINT"}[schema["maximum"]]
    return {"number": "DOUBLE", "string": "VARCHAR", "boolean": "BOOLEAN"}[schema["type"]]


def model_columns() -> dict[str, tuple[str, bool]]:
    """Column name to (DuckDB type, nullable), read from the model's JSON Schema."""
    schema = Heartbeat.model_json_schema()
    required = set(schema["required"])
    result = {}
    for name, prop in schema["properties"].items():
        branches = prop.get("anyOf", [prop])
        value = next(branch for branch in branches if branch["type"] != "null")
        result[name] = (duckdb_type(value), name not in required)
    return result


def test_every_model_field_is_a_column_with_the_same_type_and_nullability(columns):
    stored = {name: spec for name, spec in columns.items() if name not in STORE_OWNED}
    assert stored == model_columns()


def test_no_column_in_the_database_uses_timestamptz(migrated):
    # DuckDB's Python client needs pytz, which is not a dependency, to return TIMESTAMPTZ values.
    found = migrated.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE data_type = 'TIMESTAMP WITH TIME ZONE'"
    ).fetchall()
    assert found == []


def test_store_owned_columns_are_exactly_the_ones_the_model_lacks(columns):
    assert set(columns) - set(model_columns()) == set(STORE_OWNED)
    for name, data_type in STORE_OWNED.items():
        assert columns[name] == (data_type, False)
