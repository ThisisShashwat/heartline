"""What the leak scan leaves alone on data of the shape a real account has (T097), and what it still
stops.

The false hits were found on a real export (docs/export-check.md section 6): a file called
`claude.py` beside the editor `claude-code`, a library called `time` beside `wakatime`, a folder
called `drive` beside the redaction's own `~drive`. Each exemption has a test that fails without it,
and a test that a name which does identify somebody is still refused. The data here is invented.
"""

from contextlib import closing
from pathlib import Path

import pytest

from factories import heartbeat
from heartline.privacy.export import Redaction, export_heartbeats
from heartline.privacy.scan import (
    LeakFound,
    kept_words,
    scan_relation,
    stored_names,
)

SALT = bytes(range(32))
CLAUDE_CODE = (
    "wakatime/v2.28.4 (windows-10.0.19045-amd64) go1.24.0 sonnet/5-5 "
    "claude-code/2.0.50 claude-code-wakatime/1.2.3"
)
START = 1_700_000_000.0


def agent_row(**fields):
    """A heartbeat as the Claude Code plugin writes it, with a path of the user's."""
    shape = {
        "project": "acme-billing",
        "branch": "main",
        "machine": "alice-laptop",
        "editor": "claude-code",
        "operating_system": "windows",
        "category": "ai coding",
        "language": "Python",
        "user_agent": CLAUDE_CODE,
        "ai_model": "sonnet/5-5",
        "source_row_id": "19045",
    }
    return heartbeat(**(shape | fields))


@pytest.fixture
def real_shape(store):
    store(
        [
            agent_row(time=START, entity="F:/Codes/acme-billing/claude.py"),
            agent_row(
                time=START + 5, entity="F:/Codes/acme-billing/time.py", dependencies=["time"]
            ),
            agent_row(
                time=START + 9, entity="F:/Codes/acme-billing/json/data.json", language="JSON"
            ),
            agent_row(time=START + 14, entity="F:/Codes/drive/.gitignore"),
            agent_row(
                time=START + 20,
                entity="F:/Codes/acme-billing/claude-code-wakatime/plugin.py",
                dependencies=["json", "claude"],
            ),
        ]
    )


def export_of(con, tmp_path: Path, subject="me"):
    return export_heartbeats(con, subject, tmp_path / "out.parquet", Redaction(SALT))


class TestARealShapeExportsClean:
    def test_it_exports(self, con, real_shape, tmp_path):
        exported = export_of(con, tmp_path)
        assert exported.rows == 5

    @pytest.mark.parametrize(
        ("what", "name"),
        [
            ("a file called like the editor", "claude"),
            ("a library called like part of a kept word (hackatime, wakatime)", "time"),
            ("a folder called like the redaction's own drive", "drive"),
            ("a folder called like a kept extension", "json"),
            ("a folder called like a product of the user agent", "claude-code-wakatime"),
            ("a dotfile whose whole name is a kept extension", ".gitignore"),
        ],
    )
    def test_each_name_is_a_needle_only_without_the_words_the_export_keeps(
        self, con, real_shape, what, name
    ):
        with closing(con.cursor()) as cursor:
            cursor.execute("CREATE TEMP TABLE r AS SELECT * FROM heartbeats")
            bare = stored_names(cursor, "me", set(), set())
            kept = stored_names(cursor, "me", set(), kept_words(cursor, "r"))
        needles = bare["a path segment"] | bare["a stored value"]
        assert name in needles, what
        needles = kept["a path segment"] | kept["a stored value"]
        assert name not in needles, what


class TestWhatIsNotANeedle:
    def test_a_source_row_id_is_not_a_needle_since_no_export_holds_it(self, con, real_shape):
        with closing(con.cursor()) as cursor:
            names = stored_names(cursor, "me", set(), set())
        assert "19045" not in names["a stored value"]

    @pytest.mark.parametrize("kind", ["a stored value", "a path segment"])
    def test_a_number_is_not_a_needle_so_a_longer_number_does_not_hit_it(self, con, kind):
        # "12066 of 12066 credited seconds" holds the row id 1206 (T072a), and a user agent holds
        # a Windows build number that is somebody's id.
        with closing(con.cursor()) as cursor:
            cursor.execute("CREATE TEMP TABLE t (detail VARCHAR, user_agent VARCHAR)")
            cursor.execute(
                "INSERT INTO t VALUES ('12066 of 12066 credited seconds', 'windows-10.0.19045')"
            )
            result = scan_relation(cursor, "t", {kind: {"1206", "19045", "2048"}})
        assert result.clean
        assert result.needles == 0

    def test_a_name_that_is_not_all_digits_still_is(self, con):
        with closing(con.cursor()) as cursor:
            cursor.execute("CREATE TEMP TABLE t (detail VARCHAR)")
            cursor.execute("INSERT INTO t VALUES ('project 1x80 is late')")
            assert scan_relation(cursor, "t", {"a stored value": {"1x80"}}).hits


class TestATrueLeakIsStillRefused:
    """Each of these plants a name where it does not belong in the same `real_shape` data, which
    exports clean without it."""

    def refused(self, con, tmp_path, **plant):
        con.execute(
            "UPDATE heartbeats SET "
            + ", ".join(f"{column} = ?" for column in plant)
            + " WHERE seq = 1",
            list(plant.values()),
        )
        with pytest.raises(LeakFound) as found:
            export_of(con, tmp_path)
        assert not (tmp_path / "out.parquet").exists()
        return found.value

    def test_a_project_name_inside_the_editor(self, con, real_shape, tmp_path):
        error = self.refused(con, tmp_path, editor="acme-billing-ide")
        assert any(hit.column == "editor" and hit.kind == "a stored value" for hit in error.hits)

    def test_a_branch_name_in_the_user_agent(self, con, real_shape, tmp_path):
        # A product is kept by the reduction (free text is not), so a branch can ride along as one.
        con.execute("UPDATE heartbeats SET branch = 'feature-invoices' WHERE seq = 1")
        error = self.refused(con, tmp_path, user_agent=CLAUDE_CODE + " feature-invoices/1.0")
        assert any(hit.column == "user_agent" for hit in error.hits)

    def test_a_machine_name_in_a_kept_column(self, con, real_shape, tmp_path):
        error = self.refused(con, tmp_path, language="alice-laptop-script")
        assert any(hit.column == "language" for hit in error.hits)

    def test_a_path_segment_left_in_the_entity(self, con, real_shape, tmp_path):
        # What a failed pseudonymiser would leave: a folder name in the clear in `entity`.
        cursor = con.cursor()
        cursor.execute("CREATE TEMP TABLE r AS SELECT * FROM heartbeats WHERE seq = 1")
        cursor.execute("UPDATE r SET entity = '~drive/acme-billing/seg-0123456789abcdef.py'")
        names = stored_names(cursor, "me", set(), kept_words(cursor, "r"))
        result = scan_relation(cursor, "r", names)
        assert any(h.column == "entity" and h.kind == "a path segment" for h in result.hits)

    def test_a_folder_name_that_is_part_of_a_kept_word_is_not_looked_for(
        self, con, real_shape, tmp_path
    ):
        """**The blind spot, pinned.** A file or library name is dropped when it is a part of a
        word the export keeps, and the words are read from the data being exported, so a folder
        name that leaked into `language` is a word of `language` and goes unseen. The scan cannot
        tell `time` in `wakatime` from `payroll` in `Payroll-DSL`. Project, branch, machine and
        session names are not dropped, which is what the tests above hold."""
        con.execute(
            "UPDATE heartbeats SET entity = 'F:/Codes/acme-billing/payroll/x.py', "
            "language = 'Payroll-DSL' WHERE seq = 1"
        )
        assert export_of(con, tmp_path).rows == 5
