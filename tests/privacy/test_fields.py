"""Every stored column has exactly one privacy class (architecture.md section 9)."""

from heartline.privacy.fields import CLASSES, FieldClass


def stored_columns(con) -> dict[str, set[str]]:
    rows = con.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'main' AND table_name <> 'schema_version'"
    ).fetchall()
    tables: dict[str, set[str]] = {}
    for table, column in rows:
        tables.setdefault(table, set()).add(column)
    return tables


def named(table: str, field_class: FieldClass) -> set[str]:
    return {column for column, kind in CLASSES[table].items() if kind is field_class}


def test_every_column_of_every_table_has_a_class(con):
    classified = {table: set(columns) for table, columns in CLASSES.items()}
    assert classified == stored_columns(con)


def test_the_identifying_columns_are_the_ones_the_architecture_names():
    assert named("heartbeats", FieldClass.IDENTIFYING) == {
        "entity",
        "project",
        "branch",
        "machine",
        "dependencies",
        "ai_session",
        "source_row_id",
        "subject",
        "dedupe_key",  # an unsalted hash of the others, so a guess can be checked against it
    }
    assert named("imports", FieldClass.IDENTIFYING) == {
        "subject",
        "file_name",
        "file_sha256",
        "meta",
    }
    assert named("rejects", FieldClass.IDENTIFYING) == {"error", "raw"}


def test_the_quasi_identifying_columns_are_the_ones_the_architecture_names():
    assert named("heartbeats", FieldClass.QUASI_IDENTIFYING) == {
        "time",
        "created_at",
        "user_agent",
        "editor",
        "operating_system",
        "ai_model",
        "ai_subscription_plan",
    }


def test_the_counts_and_the_vocabulary_are_structural():
    structural = named("heartbeats", FieldClass.STRUCTURAL)
    assert {
        "type",
        "category",
        "language",
        "is_write",
        "origin",
        "source_format",
        "seq",
    } <= structural
    assert {"lineno", "lines", "cursorpos", "line_additions", "line_deletions"} <= structural
    assert {"ai_input_tokens", "ai_output_tokens", "ai_prompt_length", "ai_line_changes"} <= (
        structural
    )


def test_every_class_is_one_of_the_three():
    assert {kind for columns in CLASSES.values() for kind in columns.values()} == set(FieldClass)
