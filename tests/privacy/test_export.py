"""The redacted heartbeat export: what is in the file, what is not, and the report beside it.

The data is four heartbeats worked out by hand, with names that must not get out (alice, acme,
intranet, token, laptop, the session id, a dependency) and NULLs where a column has no value. The
salt is the bytes 0 to 31, so every pseudonym is the same on every run.
"""

import json
from pathlib import Path

import duckdb
import pytest

from factories import heartbeat
from heartline.privacy import scan as scanner
from heartline.privacy.export import TREATMENTS, Redaction, export_heartbeats
from heartline.privacy.fields import CLASSES, FieldClass
from heartline.privacy.pseudonymize import Pseudonymizer
from heartline.privacy.salt import salt_id

SALT = bytes(range(32))
START = 1_700_000_000.0
LEAKS = [
    "alice",
    "acme",
    "intranet",
    "token",
    "secret",
    "laptop",
    "11111111",
    "numpy",
    "Slack",
    "row-1",
    "19045",
    "demo",
]

WINDOWS = (
    "wakatime/v2.28.4 (windows-10.0.19045-amd64) go1.24.0 vscode/1.95.0 vscode-wakatime/25.0.0"
)


@pytest.fixture
def stored(store):
    store(
        [
            heartbeat(
                time=START,
                entity="/home/alice/work/acme-billing/src/app.py",
                project="acme-billing",
                branch="feature/acme-invoices",
                machine="alice-laptop",
                ai_session="11111111-aaaa-4000-8000-000000000001",
                source_row_id="row-1",
                user_agent=WINDOWS,
                editor="vscode",
                operating_system="windows",
                dependencies=["numpy", "acme-core"],
                category="ai coding",
                ai_model="opus",
                ai_prompt_length=50,
                is_write=True,
                lines=120,
                lineno=10,
            ),
            heartbeat(
                time=START + 30,
                entity="https://intranet.acme.example/wiki/secret?token=abc",
                type="url",
                project=None,
                branch="main",
                category="browsing",
            ),
            heartbeat(time=START + 60, entity="Slack", type="app", project="<<LAST_PROJECT>>"),
            heartbeat(time=START + 90, entity=None, type="event", branch=None, language=None),
        ]
    )


def redaction(**options) -> Redaction:
    return Redaction(SALT, **options)


def rows_of(path: Path) -> list[dict]:
    with duckdb.connect() as con:
        cursor = con.execute(f"SELECT * FROM read_parquet('{path.as_posix()}') ORDER BY time, seq")
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


class TestTheRedactedFile:
    def test_the_columns_are_the_stored_ones_less_the_dropped(self, con, stored, tmp_path):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        names = list(rows_of(tmp_path / "out.parquet")[0])
        assert names == [
            c for c in CLASSES["heartbeats"] if c not in {"dedupe_key", "source_row_id"}
        ]

    def test_the_rows_are_in_time_order_and_all_there(self, con, stored, tmp_path):
        exported = export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        assert exported.rows == 4
        assert [r["time"] for r in rows_of(tmp_path / "out.parquet")] == [
            START,
            START + 30,
            START + 60,
            START + 90,
        ]

    def test_every_identifying_value_is_a_pseudonym_and_null_stays_null(
        self, con, stored, tmp_path
    ):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        first, second, third, fourth = rows_of(tmp_path / "out.parquet")
        p = Pseudonymizer(SALT)
        assert first["entity"] == p.entity("/home/alice/work/acme-billing/src/app.py", "file")
        assert first["entity"].startswith("~/seg-")
        assert first["entity"].endswith(".py")
        assert first["project"] == p.whole("project", "acme-billing")
        assert first["branch"] == p.whole("branch", "feature/acme-invoices")
        assert first["machine"] == p.whole("machine", "alice-laptop")
        assert first["ai_session"] == p.whole("ai_session", "11111111-aaaa-4000-8000-000000000001")
        assert first["dependencies"] == [
            p.whole("dependency", "numpy"),
            p.whole("dependency", "acme-core"),
        ]
        assert second["entity"] == p.entity("intranet.acme.example", "domain")  # the host alone
        assert second["project"] is None
        assert second["branch"] == "main"  # on the allow-list
        assert third["entity"] == p.entity("Slack", "app")
        assert third["project"] == "<<LAST_PROJECT>>"
        assert fourth["entity"] is None
        assert fourth["branch"] is None
        assert fourth["machine"] is None
        assert fourth["dependencies"] is None

    def test_the_subject_is_one_pseudonym_on_every_row(self, con, stored, tmp_path):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        subjects = {r["subject"] for r in rows_of(tmp_path / "out.parquet")}
        assert subjects == {Pseudonymizer(SALT).whole("subject", "me")}

    def test_a_subject_label_replaces_it(self, con, stored, tmp_path):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction(subject_label="run-0042"))
        assert {r["subject"] for r in rows_of(tmp_path / "out.parquet")} == {"run-0042"}

    def test_the_user_agent_is_reduced_and_the_columns_beside_it_are_kept(
        self, con, stored, tmp_path
    ):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        first, second, *_ = rows_of(tmp_path / "out.parquet")
        assert first["user_agent"] == (
            "wakatime/v2.28.4 (windows-amd64) vscode/1.95.0 vscode-wakatime/25.0.0"
        )
        assert second["user_agent"] is None
        assert (first["editor"], first["operating_system"], first["ai_model"]) == (
            "vscode",
            "windows",
            "opus",
        )

    def test_structural_columns_and_times_are_what_was_stored(self, con, stored, tmp_path):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        first, second, _third, fourth = rows_of(tmp_path / "out.parquet")
        assert (first["type"], first["category"], first["language"]) == (
            "file",
            "ai coding",
            "Python",
        )
        assert (first["is_write"], first["lines"], first["lineno"]) == (True, 120, 10)
        assert first["ai_prompt_length"] == 50
        assert second["type"] == "url"
        assert fourth["language"] is None
        assert first["created_at"] is None  # the factory sets none, and none is invented

    def test_nothing_that_names_a_person_or_a_project_is_in_the_file(self, con, stored, tmp_path):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        # The values only: "token" is in the column names ai_input_tokens and ai_output_tokens.
        values = [list(row.values()) for row in rows_of(tmp_path / "out.parquet")]
        text = json.dumps(values, default=str)
        for leak in LEAKS:
            assert leak not in text, leak

    def test_a_json_file_has_the_same_rows(self, con, stored, tmp_path):
        export_heartbeats(con, "me", tmp_path / "a.parquet", redaction())
        export_heartbeats(con, "me", tmp_path / "b.json", redaction())
        from_json = json.loads((tmp_path / "b.json").read_text(encoding="utf-8"))
        assert isinstance(from_json, list)
        parquet = rows_of(tmp_path / "a.parquet")
        assert [r["entity"] for r in from_json] == [r["entity"] for r in parquet]
        assert [r["time"] for r in from_json] == [r["time"] for r in parquet]
        assert from_json[0]["dependencies"] == parquet[0]["dependencies"]
        assert "alice" not in (tmp_path / "b.json").read_text(encoding="utf-8")

    def test_the_same_salt_gives_the_same_file_and_another_salt_does_not(
        self, con, stored, tmp_path
    ):
        export_heartbeats(con, "me", tmp_path / "a.parquet", redaction())
        export_heartbeats(con, "me", tmp_path / "b.parquet", redaction())
        export_heartbeats(con, "me", tmp_path / "c.parquet", Redaction(bytes(range(1, 33))))
        assert rows_of(tmp_path / "a.parquet") == rows_of(tmp_path / "b.parquet")
        one, other = rows_of(tmp_path / "a.parquet"), rows_of(tmp_path / "c.parquet")
        assert one[0]["project"] != other[0]["project"]
        assert one[0]["time"] == other[0]["time"]

    def test_the_branch_allow_list_is_configurable(self, con, stored, tmp_path):
        export_heartbeats(
            con,
            "me",
            tmp_path / "out.parquet",
            redaction(branches=frozenset({"feature/acme-invoices"})),
        )
        first, second, *_ = rows_of(tmp_path / "out.parquet")
        assert first["branch"] == "feature/acme-invoices"
        assert second["branch"].startswith("br-")


class TestAnEntityWithNoType:
    def test_it_is_one_pseudonym_of_the_whole_value_and_keeps_its_row(self, con, store, tmp_path):
        store(
            [
                heartbeat(time=START, entity="C:\\Users\\alice\\secret.txt", type=None),
                heartbeat(time=START + 1, entity="C:\\Users\\alice\\secret.txt", type="file"),
            ]
        )
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        untyped, typed = rows_of(tmp_path / "out.parquet")
        p = Pseudonymizer(SALT)
        assert untyped["type"] is None
        assert untyped["entity"] == p.entity("C:\\Users\\alice\\secret.txt", None)
        assert untyped["entity"].startswith("ent-")
        assert typed["entity"] == p.entity("C:\\Users\\alice\\secret.txt", "file")
        assert typed["entity"].startswith("~/seg-")  # the home directory collapsed

    def test_one_entity_text_under_three_types_stays_three_rows(self, con, store, tmp_path):
        store(
            [
                heartbeat(time=START, entity="x", type="file"),
                heartbeat(time=START + 1, entity="x", type="app"),
                heartbeat(time=START + 2, entity="x", type="domain"),
            ]
        )
        exported = export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        assert exported.rows == 3
        assert len(rows_of(tmp_path / "out.parquet")) == 3


class TestTheGolden:
    """The whole redacted file and its report, for a fixed salt. Reviewed by hand when written:
    each identifying value is `tag-<16 hex>`, the path keeps its depth and `.py`, the URL is its
    host alone, the user agent has lost its kernel and runtime, and nothing else changed."""

    @pytest.fixture(autouse=True)
    def one_user_name_and_one_host_name(self, monkeypatch):
        """The report counts this computer's user name and host names among the literals it looked
        for. A Mac's host name has two forms (`Mac-1.local` and `Mac-1`) where the golden, written
        on a machine with one, has one, so it said 14 literals on a GitHub macOS runner."""
        monkeypatch.setattr(scanner.getpass, "getuser", lambda: "tester")
        monkeypatch.setattr(scanner.socket, "gethostname", lambda: "testbox")

    def test_the_rows(self, con, stored, tmp_path, snapshot):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        assert rows_of(tmp_path / "out.parquet") == snapshot

    def test_the_report(self, con, stored, tmp_path, snapshot):
        exported = export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        report = json.loads(exported.report_path.read_text(encoding="utf-8"))
        report.pop("heartline_version")
        assert report == snapshot


class TestTreatments:
    def test_every_stored_column_has_a_treatment_that_fits_its_class(self):
        assert set(TREATMENTS) == set(CLASSES["heartbeats"])
        for column, kind in CLASSES["heartbeats"].items():
            if kind is FieldClass.IDENTIFYING:
                assert TREATMENTS[column] in {"pseudonymised", "dropped"}, column
            elif column == "user_agent":
                assert TREATMENTS[column] == "reduced"
            else:
                assert TREATMENTS[column] == "kept", column


class TestTheRawFile:
    def test_a_raw_file_has_every_column_as_stored(self, con, stored, tmp_path):
        exported = export_heartbeats(con, "me", tmp_path / "raw.parquet", None)
        assert exported.redacted is False
        first = rows_of(tmp_path / "raw.parquet")[0]
        assert list(first) == list(CLASSES["heartbeats"])
        assert first["entity"] == "/home/alice/work/acme-billing/src/app.py"
        assert first["subject"] == "me"
        assert first["source_row_id"] == "row-1"
        assert first["user_agent"] == WINDOWS


class TestRefusals:
    def test_an_existing_file_is_refused_unless_overwrite(self, con, stored, tmp_path):
        path = tmp_path / "out.parquet"
        path.write_text("mine", encoding="utf-8")
        with pytest.raises(ValueError, match="exists; pass --overwrite"):
            export_heartbeats(con, "me", path, redaction())
        assert path.read_text(encoding="utf-8") == "mine"
        export_heartbeats(con, "me", path, redaction(), overwrite=True)
        assert rows_of(path)

    def test_an_existing_report_is_refused_too(self, con, stored, tmp_path):
        (tmp_path / "out.parquet.report.json").write_text("mine", encoding="utf-8")
        with pytest.raises(ValueError, match=r"out\.parquet\.report\.json exists"):
            export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        assert not (tmp_path / "out.parquet").exists()

    def test_a_missing_folder(self, con, stored, tmp_path):
        with pytest.raises(ValueError, match="no directory"):
            export_heartbeats(con, "me", tmp_path / "no" / "out.parquet", redaction())

    @pytest.mark.parametrize("name", ["out", "out.csv", "out.parquet.json.gz"])
    def test_a_name_that_is_not_parquet_or_json(self, con, stored, tmp_path, name):
        with pytest.raises(ValueError, match=r"\.parquet or \.json"):
            export_heartbeats(con, "me", tmp_path / name, redaction())

    def test_an_unknown_subject(self, con, stored, tmp_path):
        with pytest.raises(ValueError, match="no heartbeats for subject 'you'"):
            export_heartbeats(con, "you", tmp_path / "out.parquet", redaction())
        assert not (tmp_path / "out.parquet").exists()

    def test_a_short_salt(self, con, stored, tmp_path):
        with pytest.raises(ValueError, match="at least 16 bytes"):
            export_heartbeats(con, "me", tmp_path / "out.parquet", Redaction(b"short"))
        assert not (tmp_path / "out.parquet").exists()


class TestTheReport:
    def test_what_the_report_says_of_a_redacted_export(self, con, stored, tmp_path):
        exported = export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        assert exported.report_path == tmp_path / "out.parquet.report.json"
        report = json.loads(exported.report_path.read_text(encoding="utf-8"))
        assert report["redacted"] is True
        assert report["rows"] == 4
        assert report["format"] == "parquet"
        assert report["salt_id"] == salt_id(SALT)
        assert len(report["salt_id"]) == 8
        assert report["subject"] == Pseudonymizer(SALT).whole("subject", "me")
        assert report["dropped"] == ["dedupe_key", "source_row_id"]
        assert report["options"] == {
            "subject_label": None,
            "branch_allow_list": ["dev", "develop", "main", "master", "trunk"],
            "times": {"shifted": False, "whole_seconds": False},
        }
        columns = report["columns"]
        assert "dedupe_key" not in columns
        # entity: 3 of 4 rows have one, all 3 differ from the original and are distinct.
        assert columns["entity"] == {
            "treatment": "pseudonymised",
            "values": 3,
            "distinct": 3,
            "changed": 3,
        }
        # project: acme-billing, demo (the factory's) and the placeholder, which is kept: 2 changed.
        assert columns["project"]["changed"] == 2
        assert columns["project"]["values"] == 3
        # branch: `main` is on the allow-list, so 1 of its 2 values changed.
        assert columns["branch"] == {
            "treatment": "pseudonymised",
            "values": 2,
            "distinct": 2,
            "changed": 1,
        }
        assert columns["subject"] == {
            "treatment": "pseudonymised",
            "values": 4,
            "distinct": 1,
            "changed": 4,
        }
        assert columns["user_agent"]["treatment"] == "reduced"
        assert columns["user_agent"]["changed"] == 1
        assert columns["time"] == {"treatment": "kept", "values": 4, "distinct": 4, "changed": 0}

    def test_two_formats_of_one_name_have_two_reports(self, con, stored, tmp_path):
        parquet = export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        as_json = export_heartbeats(con, "me", tmp_path / "out.json", redaction())
        assert parquet.report_path != as_json.report_path
        assert json.loads(parquet.report_path.read_text(encoding="utf-8"))["format"] == "parquet"
        assert json.loads(as_json.report_path.read_text(encoding="utf-8"))["format"] == "json"

    def test_the_report_names_no_original_value(self, con, stored, tmp_path):
        exported = export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        text = exported.report_path.read_text(encoding="utf-8")
        for leak in LEAKS:
            if leak != "token":  # a word in the column names ai_input_tokens, ai_output_tokens
                assert leak not in text, leak

    def test_the_report_of_a_raw_export_says_it_is_raw(self, con, stored, tmp_path):
        exported = export_heartbeats(con, "me", tmp_path / "raw.json", None)
        report = json.loads(exported.report_path.read_text(encoding="utf-8"))
        assert report["redacted"] is False
        assert report["format"] == "json"
        assert report["rows"] == 4
        assert "salt_id" not in report
        assert "columns" not in report

    def test_the_report_is_valid_json_with_sorted_stable_keys(self, con, stored, tmp_path):
        one = export_heartbeats(con, "me", tmp_path / "a.parquet", redaction())
        two = export_heartbeats(con, "me", tmp_path / "b.parquet", redaction())
        a = json.loads(one.report_path.read_text(encoding="utf-8"))
        b = json.loads(two.report_path.read_text(encoding="utf-8"))
        a.pop("heartline_version")
        b.pop("heartline_version")
        assert a == b
