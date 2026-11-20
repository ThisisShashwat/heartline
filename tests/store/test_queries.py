import pytest

from factories import heartbeat
from heartline.store.imports import create_import, record_rejects
from heartline.store.insert import insert_batch
from heartline.store.queries import (
    HEAD_COLUMNS,
    Intake,
    Reject,
    SubjectRows,
    head,
    intake,
    rejects,
    stats,
    subject_rows,
    subjects,
)

BASE = 1_700_000_000.0


@pytest.fixture
def loaded(migrated):
    """Four heartbeats for `me` (one without an editor) and one for `other`."""
    mine = create_import(migrated, "me", "hackatime-export")
    insert_batch(
        migrated,
        mine,
        "me",
        [
            heartbeat(time=BASE + 30, editor="vscode", category="coding"),
            heartbeat(time=BASE, editor="vscode", category="coding"),
            heartbeat(time=BASE + 10, editor="claude-code", category="ai coding", type="app"),
            heartbeat(time=BASE + 20, editor=None, category="coding"),
        ],
    )
    other = create_import(migrated, "other", "wakatime-dump")
    insert_batch(
        migrated, other, "other", [heartbeat(time=BASE + 99, source_format="wakatime-dump")]
    )
    return migrated


class TestSubjects:
    def test_every_subject_once_in_name_order(self, loaded):
        assert subjects(loaded) == ["me", "other"]

    def test_none_in_an_empty_store(self, migrated):
        assert subjects(migrated) == []


class TestSubjectRows:
    def test_each_subject_with_its_count_and_time_range(self, loaded):
        assert subject_rows(loaded) == [
            SubjectRows("me", 4, BASE, BASE + 30),
            SubjectRows("other", 1, BASE + 99, BASE + 99),
        ]

    def test_none_in_an_empty_store(self, migrated):
        assert subject_rows(migrated) == []


class TestIntake:
    @pytest.fixture
    def with_rejects(self, loaded):
        """`me` is import 1 with one reject, `other` import 2 with two, and `only` an import
        whose rows were all rejected, so that it has no heartbeats."""
        record_rejects(loaded, 1, [(0, "a", {})])
        record_rejects(loaded, 2, [(0, "b", {}), (1, "c", {})])
        record_rejects(loaded, create_import(loaded, "only", "x"), [(0, "d", {})])
        return loaded

    def test_the_imports_and_rejects_of_one_subject(self, with_rejects):
        assert intake(with_rejects, "me") == Intake(1, 1)
        assert intake(with_rejects, "other") == Intake(1, 2)

    def test_a_subject_whose_import_only_rejected_rows_still_has_an_intake(self, with_rejects):
        assert intake(with_rejects, "only") == Intake(1, 1)

    def test_no_subject_means_every_subject(self, with_rejects):
        assert intake(with_rejects) == Intake(3, 4)

    def test_a_subject_with_no_imports(self, with_rejects):
        assert intake(with_rejects, "nobody") == Intake(0, 0)

    def test_an_import_with_no_rejects_counts_zero_rejects(self, loaded):
        assert intake(loaded, "me") == Intake(1, 0)


class TestStats:
    def test_totals_and_the_time_range(self, loaded):
        result = stats(loaded, "me")
        assert (result.rows, result.first, result.last) == (4, BASE, BASE + 30)

    def test_counts_most_common_first_with_a_null_group(self, loaded):
        counts = stats(loaded, "me").counts
        assert counts["editor"] == [("vscode", 2), ("claude-code", 1), (None, 1)]
        assert counts["category"] == [("coding", 3), ("ai coding", 1)]
        assert counts["type"] == [("file", 3), ("app", 1)]
        assert counts["source_format"] == [("hackatime-export", 4)]

    def test_ties_are_in_alphabetical_order(self, loaded):
        insert_batch(
            loaded,
            create_import(loaded, "t", "x"),
            "t",
            [heartbeat(time=BASE, editor="b"), heartbeat(time=BASE + 1, editor="a")],
        )
        assert stats(loaded, "t").counts["editor"] == [("a", 1), ("b", 1)]

    def test_no_subject_means_every_subject(self, loaded):
        result = stats(loaded)
        assert (result.rows, result.last) == (5, BASE + 99)
        assert dict(result.counts["source_format"]) == {"hackatime-export": 4, "wakatime-dump": 1}

    def test_a_subject_with_no_rows(self, loaded):
        result = stats(loaded, "nobody")
        assert (result.rows, result.first, result.last) == (0, None, None)
        assert all(group == [] for group in result.counts.values())


class TestHead:
    def test_rows_come_in_time_order_with_the_head_columns(self, loaded):
        rows = head(loaded, "me", 10)
        assert [row[0] for row in rows] == [BASE, BASE + 10, BASE + 20, BASE + 30]
        assert len(rows[0]) == len(HEAD_COLUMNS)

    def test_the_limit_is_honoured(self, loaded):
        assert len(head(loaded, "me", 2)) == 2

    def test_equal_times_keep_file_order(self, loaded):
        batch = [heartbeat(time=BASE, entity=f"/f{i}.py") for i in range(3)]
        insert_batch(loaded, create_import(loaded, "ties", "x"), "ties", batch)
        assert [row[3] for row in head(loaded, "ties")] == ["/f0.py", "/f1.py", "/f2.py"]

    def test_no_subject_means_every_subject(self, loaded):
        assert len(head(loaded, None, 50)) == 5


class TestRejects:
    @pytest.fixture
    def with_rejects(self, migrated):
        first, second = create_import(migrated, "me", "x"), create_import(migrated, "me", "x")
        record_rejects(migrated, first, [(4, "b", {"n": 4}), (1, "a", {"n": 1})])
        record_rejects(migrated, second, [(0, "c", [1])])
        return migrated, first, second

    def test_ordered_by_import_then_row(self, with_rejects):
        con, first, second = with_rejects
        assert [(r.import_id, r.row_index) for r in rejects(con)] == [
            (first, 1),
            (first, 4),
            (second, 0),
        ]

    def test_filtered_to_one_import(self, with_rejects):
        con, first, _ = with_rejects
        assert [r.error for r in rejects(con, first)] == ["a", "b"]

    def test_the_limit_is_honoured(self, with_rejects):
        con, _, _ = with_rejects
        assert len(rejects(con, limit=2)) == 2

    def test_the_raw_row_comes_back_as_json_text(self, with_rejects):
        con, _, second = with_rejects
        assert rejects(con, second) == [Reject(second, 0, "c", "[1]")]

    def test_an_import_without_rejects(self, with_rejects):
        con, _, _ = with_rejects
        assert rejects(con, 999) == []


class TestWhatTheImportsSay:
    """Two imports of `me` (read 10 and 8: 8 and 5 inserted, 1 and 2 duplicate, 1 rejected each)
    with the rejects "bad time" twice and "unknown field: x" once, and one import of `other`."""

    @pytest.fixture
    def imported(self, migrated):
        from heartline.store.imports import finish_import

        note = {"export_info": {"synthetic": {"note": "generated, not a person's"}}}
        first = create_import(migrated, "me", "synthetic")
        record_rejects(migrated, first, [(0, "bad time", [1]), (3, "unknown field: x", [2])])
        finish_import(migrated, first, 8, 1, 1, note)
        second = create_import(migrated, "me", "hackatime-export")
        record_rejects(migrated, second, [(5, "bad time", [3])])
        finish_import(migrated, second, 5, 2, 1)
        other = create_import(migrated, "other", "hackatime-export")
        record_rejects(migrated, other, [(0, "elsewhere", [4])])
        finish_import(migrated, other, 1, 0, 1)
        return migrated

    def test_the_totals_are_the_subjects_own(self, imported):
        from heartline.store.queries import ImportTotals, import_totals

        assert import_totals(imported, "me") == ImportTotals(2, 18, 13, 3, 2)
        assert import_totals(imported, "nobody") == ImportTotals(0, 0, 0, 0, 0)

    def test_reasons_by_count_then_text_and_only_the_subjects(self, imported):
        from heartline.store.queries import reject_reasons

        assert reject_reasons(imported, "me", 10) == [("bad time", 2), ("unknown field: x", 1)]
        assert reject_reasons(imported, "me", 1) == [("bad time", 2)]
        assert reject_reasons(imported, "other", 10) == [("elsewhere", 1)]

    def test_a_synthetic_note_is_found_in_the_header_of_an_import(self, imported):
        from heartline.store.queries import synthetic_notes

        assert synthetic_notes(imported, "me") == ["generated, not a person's"]
        assert synthetic_notes(imported, "other") == []
