"""`heartline report --all` through the CLI (T081): a report for every subject and an index.

What the command adds to the library (`report.index`, `report.slugs`, `cohort.order`, each tested on
its own) is held here: which files it writes and where, that each is what `heartline report` writes
for the subject, what it refuses (and that an error writes nothing, not even the folder), subjects
whose names are hostile, and, with `--redact`, that one salt makes the pseudonyms of the index, of
every report and of an export agree, and that no stored name is in any file.
"""

import json
import re
from contextlib import closing

import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from report.hostile import HOSTILE
from report.htmltree import parse
from report.named import BASE, REAL_NAMES, SUBJECT, plant, run, stored_rows
from synthetic_cohort import SUBJECTS, import_synthetic

runner = CliRunner(env={"COLUMNS": "200"})
LINK = re.compile(r"\]\(([^)]+)\)")
OTHER = "bob-jones"
STORED = [*REAL_NAMES, OTHER, "bob-desktop"]  # every name the two subjects' data holds


@pytest.fixture(scope="module")
def three(tmp_path_factory):
    return import_synthetic(tmp_path_factory.mktemp("all") / "three.duckdb")


def add(db, subject, rows):
    with closing(connect(db)) as con:
        migrate(con)
        insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)


@pytest.fixture(scope="module")
def named(tmp_path_factory):
    """Two subjects who name their work alike, with a salt: `alice-smith` of tests/report/named.py
    and `bob-jones`, who works on the same project `secret-thing` on another machine."""
    db = tmp_path_factory.mktemp("named") / "named.duckdb"
    add(db, SUBJECT, stored_rows())
    bob = run("secret-thing", BASE + 3 * 3600, 60, 41)
    add(db, OTHER, [row.model_copy(update={"machine": "bob-desktop"}) for row in bob])
    result = runner.invoke(app, ["privacy", "init", "--db", str(db)])
    assert result.exit_code == 0, result.output
    return db


def report_all(db, *args):
    return runner.invoke(app, ["report", "--all", *args, "--db", str(db)])


def files_of(folder):
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.iterdir())}


def test_it_writes_the_index_and_a_report_for_each_subject_in_both_formats(three, tmp_path):
    out = tmp_path / "triage"
    result = report_all(three, "--out", str(out))
    assert result.exit_code == 0, result.output
    assert f"wrote 3 reports and the index to {out}" in result.output.replace("\n", "")
    assert sorted(files_of(out)) == sorted(
        ["index.html", "index.md"]
        + [f"report-{name}{suffix}" for name in SUBJECTS for suffix in (".html", ".md")]
    )


def test_each_report_is_the_one_report_writes_for_that_subject(three, tmp_path):
    out, one = tmp_path / "all", tmp_path / "one"
    one.mkdir()
    assert report_all(three, "--out", str(out)).exit_code == 0
    result = runner.invoke(
        app, ["report", "--subject", "human-1", "--out", str(one), "--db", str(three)]
    )
    assert result.exit_code == 0, result.output
    assert files_of(one)["report.md"] == files_of(out)["report-human-1.md"]
    assert files_of(one)["report.html"] == files_of(out)["report-human-1.html"]


def test_the_index_says_when_every_subject_is_generated_data_and_not_otherwise(
    three, named, tmp_path
):
    assert report_all(three, "--out", str(tmp_path / "gen"), "--format", "md").exit_code == 0
    assert "> **Generated data.**" in files_of(tmp_path / "gen")["index.md"]
    assert report_all(named, "--out", str(tmp_path / "real"), "--format", "md").exit_code == 0
    index = files_of(tmp_path / "real")["index.md"]
    assert "Generated data." not in index
    assert index.startswith("# Reports for 2 subjects\n\n> **Raw report.**")


def test_one_subject_that_is_not_generated_keeps_the_notice_off_the_index(tmp_path):
    db = import_synthetic(tmp_path / "mixed.duckdb", ("human-1",))
    add(db, "someone", [heartbeat(time=1_700_000_000.0 + 30 * n) for n in range(5)])
    out = tmp_path / "out"
    assert report_all(db, "--out", str(out), "--format", "md").exit_code == 0
    assert "Generated data." not in files_of(out)["index.md"]
    assert "Generated data." in files_of(out)["report-human-1.md"]


def test_every_link_of_the_index_is_a_file_that_was_written(three, tmp_path):
    out = tmp_path / "links"
    assert report_all(three, "--out", str(out)).exit_code == 0
    files = files_of(out)
    markdown = LINK.findall(files["index.md"])
    assert sorted(markdown) == sorted(f"report-{name}.md" for name in SUBJECTS)
    hrefs = [n.attrs["href"] for n in parse(files["index.html"]).find("a")]
    pages = [h for h in hrefs if not h.startswith("#")]
    assert sorted(pages) == sorted(f"report-{name}.html" for name in SUBJECTS)
    assert set(markdown + pages) <= set(files)


@pytest.mark.parametrize(("fmt", "suffix"), [("html", ".html"), ("md", ".md")])
def test_one_format_writes_that_format_of_every_file(three, tmp_path, fmt, suffix):
    out = tmp_path / fmt
    assert report_all(three, "--out", str(out), "--format", fmt).exit_code == 0
    assert sorted(files_of(out)) == sorted(
        ["index" + suffix, *(f"report-{name}{suffix}" for name in SUBJECTS)]
    )


@pytest.mark.parametrize(
    ("bound", "said"),
    [
        (["--since", "2000-01-01"], "window 2000-01-01 00:00:00 to open"),
        (["--until", "2100-01-01"], "window open to 2100-01-01 00:00:00"),
    ],
)
def test_a_window_with_one_end_writes_everything_and_the_index_says_which_end_is_open(
    three, tmp_path, bound, said
):
    """The end that was left out is `inf` in the engines' parameters, which the index took for a
    time and failed on (`OverflowError: timestamp out of range`)."""
    out = tmp_path / "window"
    result = report_all(three, "--out", str(out), "--format", "md", *bound)
    assert result.exit_code == 0, result.output
    assert said in files_of(out)["index.md"].replace("\n", " ")


def order_of(index):
    return re.findall(r"\[([a-z]+-\d)\]\(report-", index)


def test_the_default_order_is_by_name_and_sort_names_another(three, tmp_path):
    by_name, by_size = tmp_path / "name", tmp_path / "size"
    assert report_all(three, "--out", str(by_name), "--format", "md").exit_code == 0
    assert order_of(files_of(by_name)["index.md"]) == ["autonomous-1", "human-1", "prompted-1"]
    result = report_all(three, "--out", str(by_size), "--format", "md", "--sort", "heartbeats")
    assert result.exit_code == 0, result.output
    index = files_of(by_size)["index.md"]
    assert "by heartbeats, the most first." in index
    # 5,540, 615 and 138 heartbeats (docs/cohort.md's table of these three subjects)
    assert order_of(index) == ["autonomous-1", "prompted-1", "human-1"]


def test_a_sort_that_is_not_one_flag_or_one_column_is_refused_and_nothing_is_written(
    three, tmp_path
):
    out = tmp_path / "never"
    result = report_all(three, "--out", str(out), "--sort", "late_arrival,future_time")
    assert result.exit_code != 0
    assert "cannot sort by" in result.output
    assert not out.exists()


def test_a_folder_that_does_not_exist_is_made_and_one_without_a_parent_is_refused(three, tmp_path):
    result = report_all(three, "--out", str(tmp_path / "no" / "such" / "folder"))
    assert result.exit_code != 0
    assert "does not exist" in result.output.replace("\n", "")
    assert report_all(three, "--out", str(tmp_path / "made")).exit_code == 0
    assert (tmp_path / "made" / "index.md").is_file()


def test_a_file_where_the_folder_should_be_is_refused(three, tmp_path):
    target = tmp_path / "a.md"
    target.write_text("mine", encoding="utf-8")
    result = report_all(three, "--out", str(target))
    assert result.exit_code != 0
    assert "is a file" in result.output.replace("\n", "")
    assert target.read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ([], "pass --out"),
        (["--out", ".", "--json"], "--json"),
        (["--out", ".", "--subject", "human-1"], "--subject"),
        (["--out", ".", "--redact", "--subject-label", "x"], "--subject-label"),
    ],
)
def test_options_that_make_no_sense_with_all_are_refused(
    three, tmp_path, monkeypatch, args, message
):
    monkeypatch.chdir(tmp_path)
    result = report_all(three, *args)
    assert result.exit_code != 0
    assert message in result.output.replace("\n", "")
    assert list(tmp_path.iterdir()) == []


def test_sort_without_all_is_refused(three, tmp_path):
    result = runner.invoke(
        app,
        [
            "report",
            "--subject",
            "human-1",
            "--out",
            str(tmp_path),
            "--sort",
            "label",
            "--db",
            str(three),
        ],
    )
    assert result.exit_code != 0
    assert "--sort apply to --all, which was not given" in result.output.replace("\n", "")


def test_a_file_that_is_there_stops_everything_unless_overwrite_is_given(three, tmp_path):
    (tmp_path / "report-human-1.md").write_text("mine", encoding="utf-8")
    result = report_all(three, "--out", str(tmp_path))
    assert result.exit_code != 0
    assert "report-human-1.md exists; pass --overwrite" in result.output.replace("\n", "")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["report-human-1.md"]
    assert report_all(three, "--out", str(tmp_path), "--overwrite").exit_code == 0
    assert files_of(tmp_path)["report-human-1.md"].startswith("# Report for human-1")


def test_a_database_with_no_subject_is_an_error(tmp_path):
    db = tmp_path / "empty.duckdb"
    assert runner.invoke(app, ["db", "init", "--db", str(db)]).exit_code == 0
    result = report_all(db, "--out", str(tmp_path / "out"))
    assert result.exit_code != 0
    assert "no subject has heartbeats" in result.output.replace("\n", "")
    assert not (tmp_path / "out").exists()


def test_subjects_with_hostile_names_get_safe_file_names_and_are_shown_as_text(tmp_path):
    db = tmp_path / "hostile.duckdb"
    for n, name in enumerate(HOSTILE):
        add(db, name, [heartbeat(time=1_700_000_000.0 + 30 * k + 1000 * n) for k in range(3)])
    out = tmp_path / "out"
    result = report_all(db, "--out", str(out))
    assert result.exit_code == 0, result.output
    files = files_of(out)
    assert len(files) == 2 * (len(HOSTILE) + 1)
    assert all(re.fullmatch(r"(index|report-[a-z0-9-]+)\.(html|md)", name) for name in files), files
    assert {p.name for p in tmp_path.iterdir()} == {"hostile.duckdb", "out"}
    page = parse(files["index.html"])
    assert "<script" not in files["index.html"]
    assert HOSTILE[0] in page.text()
    links = [n.attrs["href"] for n in page.find("a") if not n.attrs["href"].startswith("#")]
    assert sorted(links) == sorted(n for n in files if n.endswith(".html") and n != "index.html")


# `--redact`


def names_in(files):
    """Each stored name found in a file's name or text, as (file name, stored name)."""
    return [
        (name, word)
        for name, text in files.items()
        for word in STORED
        if word in (name + text).lower()
    ]


def test_a_redacted_folder_has_no_stored_name_in_a_file_or_in_a_file_name(named, tmp_path):
    out = tmp_path / "shared"
    result = report_all(named, "--out", str(out), "--redact", "--shift-weeks", "52")
    assert result.exit_code == 0, result.output
    files = files_of(out)
    assert names_in(files) == []
    assert sorted(files) == sorted(
        ["index.html", "index.md"] + [n for n in files if n.startswith("report-subject-")]
    )
    assert len(files) == 6
    for text in files.values():
        assert "Redacted report." in text
        assert "Raw report" not in text


def test_the_pseudonyms_of_the_index_the_reports_and_an_export_with_the_same_salt_agree(
    named, tmp_path
):
    out = tmp_path / "shared"
    assert report_all(named, "--out", str(out), "--redact").exit_code == 0
    files = files_of(out)
    shown = re.findall(
        r"\[(subject-[0-9a-f]+)\]\(report-subject-[0-9a-f]+\.md\)", files["index.md"]
    )
    assert len(shown) == 2
    exported = {}
    for subject in (SUBJECT, OTHER):
        target = tmp_path / f"{subject}.json"
        done = runner.invoke(
            app, ["privacy", "export", str(target), "--subject", subject, "--db", str(named)]
        )
        assert done.exit_code == 0, done.output
        sidecar = target.with_name(target.name + ".report.json")
        exported[subject] = json.loads(sidecar.read_text(encoding="utf-8"))["subject"]
    assert sorted(shown) == sorted(exported.values())
    for pseudonym in shown:
        assert files[f"report-{pseudonym}.md"].startswith(f"# Report for {pseudonym}\n")


def test_one_salt_gives_a_project_two_subjects_share_one_pseudonym(named, tmp_path):
    out = tmp_path / "shared"
    assert report_all(named, "--out", str(out), "--redact", "--format", "md").exit_code == 0
    reports = [t for n, t in files_of(out).items() if n.startswith("report-subject-")]
    found = [set(re.findall(r"proj-[0-9a-f]+", text)) for text in reports]
    assert all(found)
    assert found[0] & found[1], "the two subjects' project is one pseudonym in both reports"


def test_the_redacted_index_says_what_the_scan_checked_and_has_no_label(named, tmp_path):
    result = report_all(named, "--out", str(tmp_path / "s"), "--redact")
    assert "leak scan: clean, " in result.output.replace("\n", "")
    page = parse(files_of(tmp_path / "s")["index.html"])
    (table,) = page.find("table")
    first = table.find("tr")[1].find("td")
    assert first[1].text() == ""


def test_a_report_the_scan_stops_stops_the_folder_and_is_named_by_its_pseudonym(
    named, tmp_path, monkeypatch
):
    plant(monkeypatch, "secret-thing")  # a flag's detail that quotes a stored project name
    out = tmp_path / "never"
    result = report_all(named, "--out", str(out), "--redact")
    assert result.exit_code != 0
    shown = result.output.replace("\n", "")
    assert re.search(
        r"the report of subject-[0-9a-f]+: the scan found what must not get out", shown
    )
    assert "column detail" in shown
    assert [word for word in STORED if word in shown.lower()] == []
    assert not out.exists()


def test_a_missing_salt_writes_nothing(three, tmp_path):
    out = tmp_path / "never"
    result = report_all(three, "--out", str(out), "--redact")
    assert result.exit_code != 0
    assert not out.exists()
