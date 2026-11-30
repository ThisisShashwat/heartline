import json

import duckdb
import pytest
from hypothesis import given
from hypothesis import strategies as st

from budget import examples
from factories import EPOCH, heartbeat, heartbeat_lists, literal
from heartline.durations.base import EngineParams
from heartline.durations.hackatime import Hackatime
from heartline.store import subject_copy
from heartline.store.imports import create_import
from heartline.store.insert import MODEL_COLUMNS, BatchResult, insert_batch
from heartline.store.subject_copy import SOURCE_FORMAT, Copied, copy_project, copy_rows

COLUMNS = ", ".join(MODEL_COLUMNS)


@pytest.fixture
def source(migrated, import_id):
    """Subject `me`: three heartbeats of project `alpha`, two of `beta` and one with none."""
    rows = [
        heartbeat(time=EPOCH + 10, entity="/a/1.py", project="alpha"),
        heartbeat(time=EPOCH + 20, entity="/b/1.py", project="beta"),
        heartbeat(time=EPOCH + 30, entity="/a/2.py", project="alpha"),
        heartbeat(time=EPOCH + 40, entity="/n/1.py", project=None),
        heartbeat(time=EPOCH + 50, entity="/a/3.py", project="alpha"),
        heartbeat(time=EPOCH + 60, entity="/b/2.py", project="beta"),
    ]
    insert_batch(migrated, import_id, "me", rows)
    return migrated


def rows_of(con, subject, where="TRUE"):
    return con.execute(
        f"SELECT {COLUMNS} FROM heartbeats WHERE subject = ? AND {where} ORDER BY seq", [subject]
    ).fetchall()


class TestWhatIsCopied:
    def test_only_the_projects_rows_arrive(self, source):
        result = copy_project(source, "me", "alpha-only", "alpha")
        assert (result.read, result.inserted, result.duplicate) == (3, 3, 0)
        entities = source.execute(
            "SELECT entity FROM heartbeats WHERE subject = 'alpha-only' ORDER BY time"
        ).fetchall()
        assert entities == [("/a/1.py",), ("/a/2.py",), ("/a/3.py",)]

    def test_the_source_keeps_all_of_its_rows(self, source):
        before = rows_of(source, "me")
        copy_project(source, "me", "alpha-only", "alpha")
        assert rows_of(source, "me") == before

    def test_every_column_but_the_ones_the_store_hands_out_is_the_same(self, source):
        copy_project(source, "me", "alpha-only", "alpha")
        assert rows_of(source, "alpha-only") == rows_of(source, "me", "project = 'alpha'")

    def test_a_column_a_real_row_carries_comes_across(self, migrated, import_id):
        row = heartbeat(
            project="alpha",
            source_row_id="991",
            created_at=EPOCH + 3.5,
            dependencies=["numpy", "duckdb"],
            ai_model="claude-sonnet",
            ai_input_tokens=12,
            line_additions=4,
            is_write=True,
        )
        insert_batch(migrated, import_id, "me", [row])
        copy_project(migrated, "me", "copy", "alpha")
        assert rows_of(migrated, "copy") == rows_of(migrated, "me")

    def test_a_project_is_matched_exactly(self, source):
        with pytest.raises(ValueError, match="no heartbeats of project 'Alpha'"):
            copy_project(source, "me", "x", "Alpha")

    def test_rows_with_no_project_are_not_a_project(self, source):
        with pytest.raises(ValueError, match="no heartbeats of project ''"):
            copy_project(source, "me", "x", "")

    def test_the_read_count_and_the_time_range_are_the_projects(self, source):
        result = copy_project(source, "me", "alpha-only", "alpha")
        assert (result.first, result.last) == (EPOCH + 10, EPOCH + 50)


class TestTheKeysAndTheOrder:
    def test_rows_arrive_in_the_order_the_source_had_them(self, migrated, import_id):
        # Loaded out of time order, with two at one instant, so `seq` and `time` disagree.
        rows = [
            heartbeat(time=EPOCH + 5, entity="/late.py", project="alpha"),
            heartbeat(time=EPOCH + 1, entity="/tie-first.py", project="alpha"),
            heartbeat(time=EPOCH + 3, entity="/other.py", project="beta"),
            heartbeat(time=EPOCH + 1, entity="/tie-second.py", project="alpha"),
        ]
        insert_batch(migrated, import_id, "me", rows)
        copy_project(migrated, "me", "copy", "alpha")
        order = migrated.execute(
            "SELECT entity FROM heartbeats WHERE subject = 'copy' ORDER BY seq"
        ).fetchall()
        assert order == [("/late.py",), ("/tie-first.py",), ("/tie-second.py",)]

    def test_a_copied_row_has_a_new_seq(self, source):
        copy_project(source, "me", "alpha-only", "alpha")
        (clashes,) = source.execute(
            "SELECT count(*) - count(DISTINCT seq) FROM heartbeats"
        ).fetchone()
        assert clashes == 0

    def test_the_key_is_the_one_an_import_into_the_target_makes(self, source, import_id):
        copy_project(source, "me", "alpha-only", "alpha")
        again = [
            heartbeat(time=EPOCH + 10, entity="/a/1.py", project="alpha"),
            heartbeat(time=EPOCH + 30, entity="/a/2.py", project="alpha"),
        ]
        assert insert_batch(source, import_id, "alpha-only", again) == BatchResult(0, 2)

    def test_a_row_with_an_id_has_the_key_an_import_makes(self, migrated, import_id):
        row = heartbeat(project="alpha", source_row_id="77")
        insert_batch(migrated, import_id, "me", [row])
        copy_project(migrated, "me", "copy", "alpha")
        assert insert_batch(migrated, import_id, "copy", [row]) == BatchResult(0, 1)

    def test_two_rows_that_differ_only_by_their_ids_stay_two(self, migrated, import_id):
        twins = [heartbeat(project="alpha", source_row_id=str(n)) for n in (1, 2)]
        insert_batch(migrated, import_id, "me", twins)
        assert copy_project(migrated, "me", "copy", "alpha").inserted == 2


class TestRunningItAgain:
    def test_a_second_copy_adds_nothing(self, source):
        copy_project(source, "me", "alpha-only", "alpha")
        second = copy_project(source, "me", "alpha-only", "alpha")
        assert (second.read, second.inserted, second.duplicate) == (3, 0, 3)
        assert len(rows_of(source, "alpha-only")) == 3

    def test_a_second_project_joins_the_first_in_one_subject(self, source):
        copy_project(source, "me", "both", "alpha")
        result = copy_project(source, "me", "both", "beta")
        assert (result.inserted, result.duplicate) == (2, 0)
        assert len(rows_of(source, "both")) == 5

    def test_rows_the_target_has_from_elsewhere_are_not_added_twice(self, source, import_id):
        insert_batch(
            source,
            import_id,
            "alpha-only",
            [heartbeat(time=EPOCH + 10, entity="/a/1.py", project="alpha")],
        )
        result = copy_project(source, "me", "alpha-only", "alpha")
        assert (result.inserted, result.duplicate) == (2, 1)


class TestWhatIsRefused:
    def test_the_same_subject_twice(self, source):
        with pytest.raises(ValueError, match="both 'me'"):
            copy_project(source, "me", "me", "alpha")

    def test_a_subject_with_no_rows(self, source):
        with pytest.raises(ValueError, match="subject 'nobody' has no heartbeats"):
            copy_project(source, "nobody", "x", "alpha")

    def test_a_refusal_leaves_nothing_behind(self, source):
        counts = source.execute("SELECT count(*) FROM heartbeats").fetchone()
        imports = source.execute("SELECT count(*) FROM imports").fetchone()
        with pytest.raises(ValueError, match="no heartbeats of project 'gamma'"):
            copy_project(source, "me", "x", "gamma")
        assert source.execute("SELECT count(*) FROM heartbeats").fetchone() == counts
        assert source.execute("SELECT count(*) FROM imports").fetchone() == imports

    def test_a_failure_inside_the_copy_leaves_nothing_behind(self, source, monkeypatch):
        def fail(*_):
            raise RuntimeError("the disk is full")

        monkeypatch.setattr(subject_copy, "_insert", fail)
        imports = source.execute("SELECT count(*) FROM imports").fetchone()
        with pytest.raises(RuntimeError):
            copy_project(source, "me", "x", "alpha")
        assert source.execute("SELECT count(*) FROM imports").fetchone() == imports
        assert rows_of(source, "x") == []


class TestTheImportRow:
    def test_it_says_where_the_rows_came_from(self, source):
        result = copy_project(source, "me", "alpha-only", "alpha")
        row = source.execute(
            "SELECT subject, source_format, file_name, rows_read, rows_inserted, rows_duplicate, "
            "rows_rejected, meta FROM imports WHERE id = ?",
            [result.import_id],
        ).fetchone()
        assert row[:7] == ("alpha-only", SOURCE_FORMAT, None, 3, 3, 0, 0)
        assert json.loads(row[7]) == {"copied_from": {"subject": "me", "project": "alpha"}}

    def test_the_rows_are_stamped_with_it(self, source):
        result = copy_project(source, "me", "alpha-only", "alpha")
        (stamped,) = source.execute(
            "SELECT count(*) FROM heartbeats WHERE import_id = ?", [result.import_id]
        ).fetchone()
        assert stamped == 3

    def test_the_result_is_a_tuple_of_the_counts(self, source):
        result = copy_project(source, "me", "alpha-only", "alpha")
        assert isinstance(result, Copied)
        assert result.read == result.inserted + result.duplicate


@pytest.fixture
def tools(migrated, import_id):
    """Subject `me`: four rows by tool, one with a `lineno`, one with no editor and one with no
    project, so that a condition on any column, a list and a NULL each have a row to pick."""
    rows = [
        heartbeat(time=EPOCH + 10, entity="/a", editor="vscode", lineno=3, project="alpha"),
        heartbeat(time=EPOCH + 20, entity="/b", editor="vscode", project="beta"),
        heartbeat(time=EPOCH + 30, entity="/c", editor=None, project="alpha"),
        heartbeat(time=EPOCH + 40, entity="/d", editor="claude-code", project=None),
    ]
    insert_batch(migrated, import_id, "me", rows)
    return migrated


def entities(con, subject):
    rows = con.execute(
        "SELECT entity FROM heartbeats WHERE subject = ? ORDER BY time", [subject]
    ).fetchall()
    return [entity for (entity,) in rows]


class TestCopyRows:
    """`copy_rows` takes any condition on the stored columns; `copy_project` is its project case."""

    def test_a_condition_on_two_columns_with_a_parameter(self, tools):
        where = "editor = $editor AND lineno IS NOT NULL"
        result = copy_rows(tools, "me", "typed", where, {"editor": "vscode"}, {})
        assert (result.read, result.inserted, result.duplicate) == (1, 1, 0)
        assert entities(tools, "typed") == ["/a"]

    def test_a_null_can_be_picked(self, tools):
        copy_rows(tools, "me", "bare", "project IS NULL", {}, {})
        assert entities(tools, "bare") == ["/d"]

    def test_a_list_parameter(self, tools):
        where = "coalesce(list_contains($editors, editor), false)"
        copy_rows(tools, "me", "named", where, {"editors": ["vscode", "claude-code"]}, {})
        assert entities(tools, "named") == ["/a", "/b", "/d"]

    def test_two_conditions_that_split_the_rows_leave_none_out_and_none_twice(self, tools):
        first = copy_rows(tools, "me", "left", "project = $p", {"p": "alpha"}, {})
        second = copy_rows(tools, "me", "right", "project IS DISTINCT FROM $p", {"p": "alpha"}, {})
        assert (first.inserted, second.inserted) == (2, 2)
        assert sorted(entities(tools, "left") + entities(tools, "right")) == entities(tools, "me")

    def test_an_or_in_the_condition_stays_inside_the_source(self, tools, import_id):
        stranger = heartbeat(time=EPOCH + 50, entity="/z", editor="gemini", project=None)
        insert_batch(tools, import_id, "other", [stranger])
        copy_rows(tools, "me", "either", "editor = 'vscode' OR project IS NULL", {}, {})
        assert entities(tools, "either") == ["/a", "/b", "/d"]

    def test_the_source_keeps_all_of_its_rows(self, tools):
        before = rows_of(tools, "me")
        copy_rows(tools, "me", "named", "editor = 'vscode'", {}, {})
        assert rows_of(tools, "me") == before

    def test_the_copy_of_a_project_is_the_copy_of_its_condition(self, source):
        copy_project(source, "me", "by-project", "alpha")
        copy_rows(source, "me", "by-rows", "project = $p", {"p": "alpha"}, {})
        assert rows_of(source, "by-project") == rows_of(source, "by-rows")

    def test_a_second_copy_adds_nothing(self, tools):
        copy_rows(tools, "me", "vs", "editor = 'vscode'", {}, {})
        second = copy_rows(tools, "me", "vs", "editor = 'vscode'", {}, {})
        assert (second.read, second.inserted, second.duplicate) == (2, 0, 2)

    def test_the_meta_is_what_the_caller_gave(self, tools):
        meta = {"copied_from": {"subject": "me", "set": "vs"}}
        result = copy_rows(tools, "me", "vs", "editor = 'vscode'", {}, meta)
        (stored,) = tools.execute(
            "SELECT meta FROM imports WHERE id = ?", [result.import_id]
        ).fetchone()
        assert json.loads(stored) == meta

    def test_an_empty_copy_names_the_condition(self, tools):
        with pytest.raises(ValueError, match=r"has no heartbeats where editor = 'emacs'"):
            copy_rows(tools, "me", "x", "editor = 'emacs'", {}, {})

    def test_an_empty_copy_says_what_the_caller_said(self, tools):
        with pytest.raises(ValueError, match="subject 'me' has no heartbeats for set 'emacs'"):
            copy_rows(tools, "me", "x", "editor = 'emacs'", {}, {}, "for set 'emacs'")

    def test_a_parameter_the_statement_binds_itself_is_refused(self, tools):
        for name in ("source", "subject", "import_id", "time_low", "time_high"):
            with pytest.raises(ValueError, match=f"'{name}'"):
                copy_rows(tools, "me", "x", f"project = ${name}", {name: "alpha"}, {})
        assert entities(tools, "x") == []

    def test_the_same_subject_twice(self, tools):
        with pytest.raises(ValueError, match="both 'me'"):
            copy_rows(tools, "me", "me", "TRUE", {}, {})

    def test_a_condition_that_is_not_sql_leaves_nothing_behind(self, tools):
        imports = tools.execute("SELECT count(*) FROM imports").fetchone()
        with pytest.raises(duckdb.Error):
            copy_rows(tools, "me", "x", "no_such_column = 1", {}, {})
        assert tools.execute("SELECT count(*) FROM imports").fetchone() == imports
        assert entities(tools, "x") == []


def credit(con, subject):
    """Hackatime's total credit of a subject's heartbeats, in seconds."""
    view = "one_subject"
    con.execute(
        f"CREATE OR REPLACE TEMP VIEW {view} AS "
        f"SELECT * FROM heartbeats WHERE subject = {literal(subject)}"
    )
    credits = Hackatime().credits(con, view, EngineParams())
    return credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]


@given(
    beats=heartbeat_lists(max_size=25, projects=("alpha", "beta", None)),
    project=st.sampled_from(["alpha", "beta"]),
)
@examples(40)
def test_a_copy_is_what_importing_the_projects_rows_would_have_made(shared, beats, project):
    """The copy and a direct import of the same rows are the same subject: the same rows in the same
    order, the same keys (a second import adds nothing) and the same credit."""
    shared.execute("DELETE FROM heartbeats")
    import_id = create_import(shared, "me", "hackatime-export")
    insert_batch(shared, import_id, "me", beats)
    chosen = [row for row in beats if row.project == project]
    if not chosen:
        with pytest.raises(ValueError, match="no heartbeats of project"):
            copy_project(shared, "me", "copy", project)
        return
    copy_project(shared, "me", "copy", project)
    insert_batch(shared, import_id, "direct", chosen)
    assert rows_of(shared, "copy") == rows_of(shared, "direct")
    assert insert_batch(shared, import_id, "copy", chosen) == BatchResult(0, len(chosen))
    assert credit(shared, "copy") == credit(shared, "direct")
