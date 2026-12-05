"""The leak scan: the literal pass, the pattern pass and what a scan is blind to on purpose.

Each case builds a small table of text values, scans it and reads the hits back. Hits name a column
and a kind and a count, never a value, and the tests check that too.
"""

import json
from contextlib import closing

import pytest

from factories import heartbeat
from heartline.privacy import scan as scanner
from heartline.privacy.scan import (
    MIN_NEEDLE,
    PATTERNS,
    Hit,
    LeakFound,
    computer_names,
    kept_words,
    load_file,
    scan_relation,
    stored_names,
)

NONE: dict[str, set[str]] = {}


def scanned(con, columns: dict[str, list], names=NONE):
    """Scan a table with these columns (each a list of values, all the same length)."""
    definition = ", ".join(f'"{column}" VARCHAR' for column in columns)
    marks = ", ".join("?" for _ in columns)
    with closing(con.cursor()) as cursor:
        cursor.execute(f"CREATE TEMP TABLE t ({definition})")
        for row in zip(*columns.values(), strict=True):
            cursor.execute(f"INSERT INTO t VALUES ({marks})", list(row))
        return scan_relation(cursor, "t", names)


class TestTheLiteralPass:
    def test_a_stored_name_in_a_text_column_is_a_hit_whatever_its_case(self, con):
        result = scanned(
            con,
            {"editor": ["vscode", "Alice-IDE", "plain"]},
            {"a stored value": {"alice"}},
        )
        assert result.hits == (Hit("editor", "a stored value", 1),)
        assert not result.clean

    def test_a_hit_counts_distinct_values_and_names_no_value(self, con):
        result = scanned(
            con,
            {
                "editor": ["alice-a", "alice-b", "alice-a", "ok"],
                "ai_model": ["x-alice", None, None, None],
            },
            {"a stored value": {"alice"}, "a path segment": {"alice-a"}},
        )
        assert Hit("editor", "a stored value", 2) in result.hits
        assert Hit("editor", "a path segment", 1) in result.hits
        assert Hit("ai_model", "a stored value", 1) in result.hits
        assert "alice" not in str(LeakFound(result.hits))

    def test_a_name_shorter_than_the_minimum_is_not_looked_for(self, con):
        assert MIN_NEEDLE == 4
        assert scanned(con, {"editor": ["bob-ide"]}, {"a stored value": {"bob"}}).clean
        hit = scanned(con, {"editor": ["bobo-ide"]}, {"a stored value": {"bobo"}})
        assert hit.hits == (Hit("editor", "a stored value", 1),)

    def test_a_clean_table_is_clean_and_says_how_much_it_looked_at(self, con):
        result = scanned(
            con,
            {"editor": ["vscode", "vim"], "language": ["Python", None]},
            {"a stored value": {"acme-billing", "alice"}, "a path segment": {"models"}},
        )
        assert result.clean
        assert result.values == 3  # vscode, vim, Python: NULL is not a value
        assert result.needles == 3
        assert result.stored == 3
        assert result.patterns == len(PATTERNS)
        assert result.summary() == {
            "values_checked": 3,
            "literals": 3,
            "patterns": len(PATTERNS),
            "hits": 0,
        }

    def test_the_computers_names_are_looked_for_but_are_not_stored_names(self, con):
        stored = {"a stored value": {"acme-billing", "alice"}}
        one_form = {
            "this computer's host name": {"testbox"},
            "this computer's user name": {"tester"},
        }
        two_forms = {
            "this computer's host name": {"Mac-1.local", "Mac-1"},
            "this computer's user name": {"tester"},
        }
        plain = scanned(con, {"editor": ["vim"]}, stored)
        mine = scanned(con, {"editor": ["vim"]}, {**stored, **one_form})
        a_mac = scanned(con, {"editor": ["vim"]}, {**stored, **two_forms})
        assert (plain.needles, mine.needles, a_mac.needles) == (2, 4, 5)
        assert plain.stored == mine.stored == a_mac.stored == 2

    def test_a_stored_name_that_is_also_the_computers_is_still_a_stored_name(self, con):
        names = {"a stored value": {"tester"}, "this computer's user name": {"tester"}}
        result = scanned(con, {"editor": ["vim"]}, names)
        assert (result.needles, result.stored) == (1, 1)

    def test_a_list_column_is_searched_through_its_text(self, con):
        with closing(con.cursor()) as cursor:
            cursor.execute("CREATE TEMP TABLE t (dependencies VARCHAR[])")
            cursor.execute("INSERT INTO t VALUES (['numpy', 'alice-lib']), (NULL), ([])")
            result = scan_relation(cursor, "t", {"a stored value": {"alice"}})
        assert result.hits == (Hit("dependencies", "a stored value", 1),)

    def test_numbers_and_times_are_not_scanned(self, con):
        with closing(con.cursor()) as cursor:
            cursor.execute("CREATE TEMP TABLE t (time DOUBLE, lines INTEGER, is_write BOOLEAN)")
            cursor.execute("INSERT INTO t VALUES (1700000000.5, 1700, true)")
            result = scan_relation(cursor, "t", {"a stored value": {"1700"}})
        assert result.clean
        assert result.values == 0


class TestPseudonymsAreCutOutFirst:
    def test_a_pseudonym_never_matches_a_name_by_chance(self, con):
        # "beef" and "0123" are hex words that a 16 digit pseudonym can contain.
        result = scanned(
            con,
            {"project": ["proj-0123456789abcdef", "seg-abbeef0123abcdef/seg-abcdef0123456789.py"]},
            {"a stored value": {"beef", "0123", "cdef"}},
        )
        assert result.clean
        # What is left once the pseudonyms are cut out: the separator and the extension, "/.py".
        assert result.values == 1

    def test_what_is_beside_a_pseudonym_is_still_scanned(self, con):
        result = scanned(
            con,
            {"entity": ["~/seg-0123456789abcdef/alice.py", "dom-0123456789abcdef"]},
            {"a stored value": {"alice"}},
        )
        assert result.hits == (Hit("entity", "a stored value", 1),)

    def test_values_that_are_the_same_once_cut_are_one_value_however_many_rows(self, con):
        # Two values that only differ by a pseudonym are two before the cut and one after, and a
        # repeated row is not a value. Each value is in 500 rows and the count stays at what is
        # left: "main" and "x".
        rows = 500
        column = ["proj-0123456789abcdefmain", "main", "x"] * rows
        assert scanned(con, {"c": column}).values == 2

    def test_every_tag_the_pseudonymiser_uses_is_cut(self, con):
        tags = ["seg", "proj", "br", "mach", "sess", "dep", "dom", "ent", "ua", "row", "ext"]
        values = [f"{tag}-0123456789abcdef" for tag in tags] + ["subject-0123456789abcdef"]
        assert scanned(con, {"c": values}, {"a stored value": {"subject", "mach"}}).values == 0


class TestThePatternPass:
    @pytest.mark.parametrize(
        ("kind", "planted"),
        [
            ("an email address", "mail alice.b+x@example.co.uk now"),
            ("an IPv4 address", "host 192.168.1.20 up"),
            ("an IPv4 address", "10.0.0.1"),
            ("an IPv6 address", "2001:db8::1"),
            ("an IPv6 address", "fe80::1ff:fe23:4567:890a"),
            ("an IPv6 address", "2001:0db8:85a3:0000:0000:8a2e:0370:7334"),
            ("an IPv6 address", "::1"),
            ("a Windows user folder", r"C:\Users\alice\project"),
            ("a Windows user folder", "c:/users/Bob/x"),
            ("a home folder", "open /home/alice/x.py"),
            ("a home folder", "/Users/Bob/x.py"),
            ("a WakaTime API key", "waka_" + "0b5c1cb4-6f1d-4b6f-8c61-2a0d3a9d8f11"),
            ("a long hex token", "token " + "0123456789abcdef" * 2),
            ("a long base64 token", "key=" + "Ab1+/_-" * 6),
            ("a URL with a query string", "https://x.example/a?token=1"),
        ],
    )
    def test_each_shape_is_caught(self, con, kind, planted):
        result = scanned(con, {"editor": ["fine", planted]})
        assert Hit("editor", kind, 1) in result.hits

    @pytest.mark.parametrize(
        "benign",
        [
            "vscode/1.95.0",
            "vscode/1.95.0.1",  # a four part version after a slash is not an address
            "256.1.1.1",
            "12:30:45",
            "std::string",
            "a :: b",
            "wakatime/v2.28.4 (windows-amd64)",
            "~/ .py",
            "src/home/x",
            r"C:\Program Files\x",
            "https://x.example/a",
            "0123456789abcdef",  # sixteen hex digits is a pseudonym's length, not a token's
            "at@",
            "Python",
        ],
    )
    def test_a_near_miss_is_not_a_hit(self, con, benign):
        assert scanned(con, {"editor": [benign]}).clean

    def test_a_pattern_is_found_beside_a_pseudonym(self, con):
        result = scanned(con, {"x": ["seg-0123456789abcdef alice@example.com"]})
        assert result.hits == (Hit("x", "an email address", 1),)

    def test_two_columns_are_two_hits_in_column_order(self, con):
        result = scanned(
            con, {"b": ["a@example.com", None], "a": ["b@example.com", "c@example.com"]}
        )
        assert result.hits == (
            Hit("a", "an email address", 2),
            Hit("b", "an email address", 1),
        )


class TestWhatIsLookedFor:
    @pytest.fixture
    def stored(self, con, store):
        store(
            [
                heartbeat(
                    entity="/home/alice/work/acme-billing/src/models/user_model.py",
                    project="acme-billing",
                    branch="feature/acme",
                    machine="alice-laptop",
                    ai_session="sess-1111",
                    source_row_id="row-77",
                    dependencies=["numpy", "acme-core"],
                    language="Python",
                ),
                heartbeat(time=1_700_000_001.0, branch="main", project="<<LAST_PROJECT>>"),
                heartbeat(
                    time=1_700_000_002.0, entity="https://intranet.acme.example/a?x=1", type="url"
                ),
                heartbeat(time=1_700_000_003.0, entity="Slack", type="app"),
                heartbeat(time=1_700_000_004.0, entity="opened", type="event"),
            ]
        )

    def names(self, con, kept=("main", "<<LAST_PROJECT>>"), vocabulary=("Python",)):
        with closing(con.cursor()) as cursor:
            return stored_names(cursor, "me", kept, vocabulary)

    def test_this_computers_names(self, monkeypatch):
        monkeypatch.setattr(scanner.getpass, "getuser", lambda: "tester")
        monkeypatch.setattr(scanner.socket, "gethostname", lambda: "Box.example.org")
        assert computer_names() == {
            "this computer's user name": {"tester"},
            "this computer's host name": {"Box.example.org", "Box"},
        }

    def test_a_computer_with_no_user_name_has_none_to_look_for(self, monkeypatch):
        def refuse():
            raise OSError("no user")

        monkeypatch.setattr(scanner.getpass, "getuser", refuse)
        assert computer_names()["this computer's user name"] == set()

    def test_the_stored_values(self, con, stored):
        names = self.names(con)
        assert names["a stored value"] == {
            "me",
            "acme-billing",
            "feature/acme",
            "alice-laptop",
            "sess-1111",
            "numpy",
            "acme-core",
            "demo",  # the factory's project for the other rows
            "intranet.acme.example",  # a URL as its host
            "opened",  # an entity that is neither a path nor a host, whole
        }
        assert set(names) == {"a stored value", "a path segment"}

    def test_what_the_redaction_keeps_is_not_a_secret(self, con, stored):
        values = self.names(con)["a stored value"]
        assert "main" not in values
        assert "<<LAST_PROJECT>>" not in values
        assert "main" in self.names(con, kept=())["a stored value"]

    def test_a_kept_subject_label_is_not_a_secret_either(self, con, stored):
        assert "me" not in self.names(con, kept=("me",))["a stored value"]
        assert "acme-billing" in self.names(con, kept=("me",))["a stored value"]

    def test_path_segments_files_and_stems_but_not_the_trade_words(self, con, stored):
        segments = self.names(con)["a path segment"]
        assert {
            "alice",
            "work",
            "acme-billing",
            "models",
            "user_model.py",
            "user_model",
        } <= segments
        assert "src" not in segments  # a common folder name
        assert "home" not in segments  # a folder everybody has
        assert "slack" in segments  # an app is read as a path of one name

    def test_a_word_of_the_vocabulary_is_not_a_segment_to_look_for(self, con, store):
        store([heartbeat(entity="/work/Python/Models/x.py")])
        segments = self.names(con, vocabulary=("Python",))["a path segment"]
        assert "python" not in segments
        assert "models" in segments

    def test_kept_words_are_the_structural_columns_values(self, con, stored):
        with closing(con.cursor()) as cursor:
            cursor.execute("CREATE TEMP TABLE r AS SELECT * FROM heartbeats")
            words = kept_words(cursor, "r")
        assert {"Python", "file", "coding", "url", "app", "event"} <= words
        assert "acme-billing" not in words


class TestFiles:
    def test_a_parquet_file_is_scanned_like_a_table(self, con, tmp_path):
        path = tmp_path / "x.parquet"
        con.execute(
            f"COPY (SELECT 'alice@example.com' AS editor, 'ok' AS language) "
            f"TO '{path.as_posix()}' (FORMAT parquet)"
        )
        with closing(con.cursor()) as cursor:
            load_file(cursor, path, "f")
            result = scan_relation(cursor, "f", NONE)
        assert result.hits == (Hit("editor", "an email address", 1),)

    def test_a_json_file_is_scanned_like_a_table(self, con, tmp_path):
        path = tmp_path / "x.json"
        rows = [{"editor": "vscode", "deps": ["numpy", "/home/alice/x"], "lines": 3}]
        path.write_text(json.dumps(rows), encoding="utf-8")
        with closing(con.cursor()) as cursor:
            load_file(cursor, path, "f")
            result = scan_relation(cursor, "f", NONE)
        assert result.hits == (Hit("deps", "a home folder", 1),)

    def test_a_name_that_is_neither_is_refused(self, con, tmp_path):
        with (
            closing(con.cursor()) as cursor,
            pytest.raises(ValueError, match=r"\.parquet or \.json"),
        ):
            load_file(cursor, tmp_path / "x.csv", "f")

    def test_a_file_that_cannot_be_read_is_never_reported_clean(self, con, tmp_path):
        path = tmp_path / "x.parquet"
        path.write_text("not parquet", encoding="utf-8")
        with closing(con.cursor()) as cursor, pytest.raises(ValueError, match="cannot read"):
            load_file(cursor, path, "f")


class TestTheError:
    def test_it_names_the_column_and_the_kind_and_says_nothing_was_written(self):
        error = LeakFound([Hit("editor", "a stored value", 2), Hit("x", "an email address", 1)])
        text = str(error)
        assert "column editor: 2 value(s) hold a stored value" in text
        assert "column x: 1 value(s) hold an email address" in text
        assert text.endswith("Nothing was written.")
        assert isinstance(error, ValueError)
