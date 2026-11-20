"""A label for each subject of a cohort (T077).

The sources in order are a CSV (`subject,label`), the `synthetic` entry of a file's header kept in
`imports.meta`, and nothing, which is NULL and never a guess. The cohort fixture is twelve subjects
of three profiles whose files say what they are; the other tests use a few plain heartbeats, with
a header written by hand into `imports.meta` where one is needed.
"""

import pytest

from factories import heartbeat
from heartline.features.subject_labels import subject_labels
from heartline.store.connect import connect
from heartline.store.imports import create_import, finish_import
from heartline.store.insert import insert_batch


def put(con, subject, label=None, **header):
    """Store one heartbeat for `subject`, imported from a file whose header names `label`."""
    import_id = create_import(con, subject, "hackatime-export")
    insert_batch(con, import_id, subject, [heartbeat(entity=f"/{subject}.py")])
    synthetic = None if label is None and not header else {"label": label, **header}
    meta = None if synthetic is None else {"export_info": {"synthetic": synthetic}}
    finish_import(con, import_id, 1, 0, 0, meta)


def write(tmp_path, text, name="labels.csv"):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return path


def refused(con, path, match):
    with pytest.raises(ValueError, match=match):
        subject_labels(con, path)


def test_the_cohort_has_twelve_subjects_of_three_labels(cohort):
    assert len(cohort.labels) == 12
    assert sorted(set(cohort.labels.values())) == ["autonomous", "human", "human-prompted"]
    assert sorted(cohort.labels) == sorted(
        f"{profile}-{seed}"
        for profile in ("human", "autonomous", "prompted")
        for seed in (1, 2, 3, 4)
    )


def test_the_header_of_each_synthetic_file_labels_its_subject(cohort):
    # The prompted profile's label is `human-prompted`, as a run's `mode` would say.
    with connect(cohort.path, read_only=True) as con:
        assert subject_labels(con) == cohort.labels


def test_a_csv_that_says_the_same_changes_nothing(cohort, tmp_path):
    path = write(
        tmp_path, "subject,label\n" + "".join(f"{s},{v}\n" for s, v in cohort.labels.items())
    )
    with connect(cohort.path, read_only=True) as con:
        assert subject_labels(con, path) == cohort.labels


def test_a_csv_labels_subjects_no_header_does(con, tmp_path):
    put(con, "ann")
    put(con, "bob")
    put(con, "cyd")
    path = write(tmp_path, "subject,label\nann,human\ncyd,agent\n")
    # Name order, and bob, whom nothing labels, has none and not a guess.
    assert subject_labels(con, path) == {"ann": "human", "bob": None, "cyd": "agent"}


def test_a_header_labels_what_the_csv_leaves_out(con, tmp_path):
    put(con, "ann", "autonomous")
    put(con, "bob")
    path = write(tmp_path, "subject,label\nbob,human\n")
    assert subject_labels(con, path) == {"ann": "autonomous", "bob": "human"}


def test_with_no_csv_the_headers_alone_decide(con):
    put(con, "ann", "autonomous")
    put(con, "bob")
    assert subject_labels(con) == {"ann": "autonomous", "bob": None}


def test_no_source_gives_no_label_whatever_the_name_says(con):
    put(con, "autonomous-agent-7")
    put(con, "human")
    assert subject_labels(con) == {"autonomous-agent-7": None, "human": None}


def test_no_subjects_give_no_labels(con, tmp_path):
    assert subject_labels(con) == {}
    assert subject_labels(con, write(tmp_path, "subject,label\n")) == {}


@pytest.mark.parametrize("label", [None, "", "  "])
def test_a_header_with_no_usable_label_labels_nothing(con, label):
    put(con, "ann", label, profile="human")  # a synthetic header, but no label in it
    expected = {"ann": "  " if label == "  " else None}
    assert subject_labels(con) == expected


def test_the_same_label_from_both_is_fine(con, tmp_path):
    put(con, "ann", "autonomous")
    assert subject_labels(con, write(tmp_path, "subject,label\nann,autonomous\n")) == {
        "ann": "autonomous"
    }


def test_a_csv_and_a_header_that_disagree_are_refused(con, tmp_path):
    put(con, "ann", "autonomous")
    path = write(tmp_path, "subject,label\nann,human\n")
    refused(con, path, "subject 'ann' is labelled 'human' by the CSV and 'autonomous' by its file")


def test_two_imports_with_different_labels_are_refused(con):
    put(con, "ann", "autonomous")
    put(con, "ann", "human")
    with pytest.raises(ValueError, match="imports of subject 'ann' carry two labels"):
        subject_labels(con)


def test_two_imports_with_the_same_label_are_one(con):
    put(con, "ann", "human")
    put(con, "ann", "human")
    assert subject_labels(con) == {"ann": "human"}


def test_a_subject_the_database_does_not_have_is_refused_with_its_line(con, tmp_path):
    put(con, "ann")
    path = write(tmp_path, "subject,label\nann,human\n\nzed,agent\n")
    refused(con, path, "line 4: subject 'zed' has no heartbeats in the database")


def test_an_empty_label_is_refused_with_its_line(con, tmp_path):
    put(con, "ann")
    put(con, "bob")
    refused(
        con,
        write(tmp_path, "subject,label\nann,human\nbob,  \n"),
        "line 3: the label of subject 'bob' is empty",
    )


def test_an_empty_subject_is_refused_with_its_line(con, tmp_path):
    put(con, "ann")
    refused(con, write(tmp_path, "subject,label\n,human\n"), "line 2: the subject is empty")


def test_a_subject_listed_twice_is_refused_with_both_lines(con, tmp_path):
    put(con, "ann")
    path = write(tmp_path, "subject,label\nann,human\nann,human\n")
    refused(con, path, "line 3: subject 'ann' is listed again .first on line 2.")


@pytest.mark.parametrize(
    "text",
    ["name,label\nann,human\n", "label,subject\nann,human\n", "ann,human\n", "subject\nann\n"],
)
def test_a_first_line_that_is_not_the_header_is_refused(con, tmp_path, text):
    put(con, "ann")
    refused(con, write(tmp_path, text), "line 1: the first line must be the header subject,label")


@pytest.mark.parametrize("text", ["", "\n\n"])
def test_a_file_with_no_header_is_refused(con, tmp_path, text):
    refused(con, write(tmp_path, text), "the file is empty")


@pytest.mark.parametrize(("row", "cells"), [("ann", 1), ("ann,human,extra", 3)])
def test_a_row_of_the_wrong_width_is_refused_with_its_line(con, tmp_path, row, cells):
    put(con, "ann")
    refused(
        con,
        write(tmp_path, f"subject,label\n{row}\n"),
        f"line 2: expected 2 cells, found {cells}",
    )


def test_a_quote_that_never_closes_is_refused_with_its_line(con, tmp_path):
    put(con, "ann")
    # The quoted cell opens on line 2 and the data ends inside it.
    refused(con, write(tmp_path, 'subject,label\nann,"human\n'), "line 2: unexpected end of data")


def test_a_malformed_quote_is_refused_with_its_line(con, tmp_path):
    put(con, "ann")
    refused(con, write(tmp_path, 'subject,label\nann,"hu"man\n'), "line 2")


def test_the_file_is_read_as_a_spreadsheet_writes_it(con, tmp_path):
    # A byte order mark, Windows line endings, spaces around the cells, a quoted cell with a comma
    # and a blank line, which is no row.
    put(con, "ann")
    put(con, "b,ob")
    path = tmp_path / "labels.csv"
    path.write_bytes(b'\xef\xbb\xbfsubject, label\r\n ann , human \r\n\r\n"b,ob",agent\r\n')
    assert subject_labels(con, path) == {"ann": "human", "b,ob": "agent"}


def test_a_quoted_cell_keeps_its_line_breaks_as_written(con, tmp_path):
    # Hypothesis found that reading the file as text turned a lone CR into LF.
    put(con, "ann")
    put(con, "bob")
    path = tmp_path / "labels.csv"
    path.write_bytes(b'subject,label\r\nann,"two\rlines"\r\nbob,"two\r\nlines"\r\n')
    assert subject_labels(con, path) == {"ann": "two\rlines", "bob": "two\r\nlines"}


def test_a_file_that_is_not_there_is_refused(con, tmp_path):
    refused(con, tmp_path / "nowhere.csv", "cannot read .*nowhere.csv")


def test_a_file_that_is_not_text_is_refused(con, tmp_path):
    path = tmp_path / "labels.csv"
    path.write_bytes(b"subject,label\nann,\xff\xfe\n")
    refused(con, path, "cannot read")


def test_a_folder_is_refused(con, tmp_path):
    refused(con, tmp_path, "cannot read")
