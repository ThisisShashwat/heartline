"""The pseudonymiser: its format, how it reads a path or a URL, and the properties of section 8.

The format is pinned two ways. `h` writes the formula of architecture.md section 9 out a second
time (HMAC-SHA256 over `namespace NUL value`, 16 hex characters), and two literal values were
computed once by a separate script, so a refactor cannot change what an export means.
"""

import hashlib
import hmac

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from heartline.privacy.pseudonymize import (
    DEFAULT_BRANCHES,
    LAST_PROJECT,
    Pseudonymizer,
    collapse_prefix,
    host_of,
)

SALT = bytes(range(32))
P = Pseudonymizer(SALT)


def h(namespace: str, value: str) -> str:
    return hmac.new(SALT, f"{namespace}\0{value}".encode(), hashlib.sha256).hexdigest()[:16]


def seg(value: str) -> str:
    return f"seg-{h('segment', value)}"


def go_extension(path: str) -> str:
    """Go's `filepath.Ext` of the last element: from the final dot, or nothing."""
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    return name[name.rfind(".") :] if "." in name else ""


class TestTheFormat:
    def test_two_values_computed_by_a_separate_script(self):
        assert P.whole("project", "demo") == "proj-e7bd2064d7eca1ff"
        assert P.token("segment", "src") == "65665b554d4d47c1"

    def test_the_formula_and_the_tags(self):
        assert P.whole("project", "demo") == f"proj-{h('project', 'demo')}"
        assert P.whole("branch", "feature/x") == f"br-{h('branch', 'feature/x')}"
        assert P.whole("machine", "laptop") == f"mach-{h('machine', 'laptop')}"
        assert P.whole("ai_session", "s-1") == f"sess-{h('ai_session', 's-1')}"
        assert P.whole("source_row_id", "42") == f"row-{h('source_row_id', '42')}"
        assert P.whole("subject", "me") == f"subject-{h('subject', 'me')}"

    def test_a_token_is_16_hex_characters(self):
        token = P.token("project", "demo")
        assert len(token) == 16
        assert int(token, 16) >= 0

    def test_none_stays_none_everywhere(self):
        assert P.whole("project", None) is None
        assert P.dependencies(None) is None
        for kind in ("file", "app", "domain", "url", "event", None):
            assert P.entity(None, kind) is None

    def test_a_short_salt_is_refused(self):
        with pytest.raises(ValueError, match="at least 16 bytes"):
            Pseudonymizer(b"short")


class TestWhatIsKept:
    def test_the_last_project_placeholder_is_kept_for_a_project_only(self):
        assert P.whole("project", LAST_PROJECT) == LAST_PROJECT
        assert P.whole("branch", LAST_PROJECT) != LAST_PROJECT

    @pytest.mark.parametrize("name", sorted(DEFAULT_BRANCHES))
    def test_the_default_branches_are_kept(self, name):
        assert P.whole("branch", name) == name

    def test_any_other_branch_is_a_pseudonym(self):
        assert (
            P.whole("branch", "feature/acme-billing") == f"br-{h('branch', 'feature/acme-billing')}"
        )
        assert "acme" not in P.whole("branch", "feature/acme-billing")

    def test_the_allow_list_is_configurable(self):
        custom = Pseudonymizer(SALT, branches={"release"})
        assert custom.whole("branch", "release") == "release"
        assert custom.whole("branch", "main") == f"br-{h('branch', 'main')}"

    def test_the_branch_allow_list_does_not_apply_to_projects(self):
        assert P.whole("project", "main") == f"proj-{h('project', 'main')}"

    def test_each_dependency_is_one_pseudonym_and_the_list_keeps_its_length(self):
        assert P.dependencies([]) == []
        assert P.dependencies(["numpy", "numpy", "acme-core"]) == [
            f"dep-{h('dependency', 'numpy')}",
            f"dep-{h('dependency', 'numpy')}",
            f"dep-{h('dependency', 'acme-core')}",
        ]


class TestPaths:
    def test_a_home_directory_path(self):
        out = P.entity("/home/bob/work/src/app.py", "file")
        assert out == f"~/{seg('work')}/{seg('src')}/{seg('app')}.py"

    def test_a_windows_home_directory_is_the_same_token(self):
        assert P.entity(r"C:\Users\Bob\work\app.py", "file") == f"~/{seg('work')}/{seg('app')}.py"

    def test_a_macos_home_directory(self):
        assert P.entity("/Users/bob/app.py", "file") == f"~/{seg('app')}.py"

    def test_a_drive_alone_is_a_fixed_token(self):
        assert P.entity(r"D:\work\app.py", "file") == f"~drive/{seg('work')}/{seg('app')}.py"

    def test_a_rooted_path_that_is_not_a_home_directory_keeps_its_root(self):
        assert P.entity("/srv/app/x.py", "file") == f"/{seg('srv')}/{seg('app')}/{seg('x')}.py"

    def test_a_relative_path_starting_with_home_is_not_a_home_directory(self):
        out = P.entity("home/bob/x.py", "file")
        assert out == f"{seg('home')}/{seg('bob')}/{seg('x')}.py"

    def test_both_separators_and_a_mixture_give_one_answer(self):
        want = P.entity("a/b/c.py", "file")
        assert P.entity("a\\b\\c.py", "file") == want
        assert P.entity("a/b\\c.py", "file") == want

    def test_dot_segments_stay(self):
        assert P.entity("../lib/./a.py", "file") == f"../{seg('lib')}/./{seg('a')}.py"

    def test_the_final_extension_stays_and_the_stem_keeps_its_inner_dots(self):
        assert P.entity("archive.tar.gz", "file") == f"{seg('archive.tar')}.gz"
        assert P.entity("app.min.js", "file") == f"{seg('app.min')}.js"

    def test_a_name_with_no_extension(self):
        assert P.entity("Makefile", "file") == seg("Makefile")

    def test_a_dotfile_is_all_extension_in_go_and_has_no_stem_to_hide(self):
        assert P.entity(".gitignore", "file") == ".gitignore"

    def test_a_trailing_dot_and_a_trailing_separator(self):
        assert P.entity("a.", "file") == f"{seg('a')}."
        assert P.entity("dir/", "file") == f"{seg('dir')}/"

    @pytest.mark.parametrize("name", ["notes.final-acme", "x.averylongsuffix", "doc.файл"])
    def test_a_suffix_that_is_not_an_extension_is_pseudonymised_with_the_name(self, name):
        stem, _, suffix = name.rpartition(".")
        assert P.entity(name, "file") == f"{seg(stem)}.ext-{h('extension', '.' + suffix)}"

    def test_an_app_is_read_as_a_path_too(self):
        assert P.entity("Google Chrome", "app") == seg("Google Chrome")

    def test_the_same_directory_is_the_same_segment_in_two_paths(self):
        one = P.entity("/srv/app/a.py", "file")
        two = P.entity("/srv/app/b.py", "file")
        assert one.rsplit("/", 1)[0] == two.rsplit("/", 1)[0]
        assert one != two

    def test_non_ascii_names(self):
        out = P.entity("/home/ユーザー/メモ/ノート.txt", "file")
        assert out == f"~/{seg('メモ')}/{seg('ノート')}.txt"


class TestPrefix:
    @pytest.mark.parametrize(
        ("parts", "fixed", "rest"),
        [
            (["", "home", "bob", "x.py"], ["~"], ["x.py"]),
            (["", "Users", "bob", "a", "x.py"], ["~"], ["a", "x.py"]),
            (["C:", "Users", "Bob", "x.py"], ["~"], ["x.py"]),
            (["C:", "work", "x.py"], ["~drive"], ["work", "x.py"]),
            (["", "srv", "x.py"], [], ["", "srv", "x.py"]),
            (["home", "bob", "x.py"], [], ["home", "bob", "x.py"]),
            (["", "home", "bob"], [], ["", "home", "bob"]),
            (["C:"], [], ["C:"]),
            ([""], [], [""]),
        ],
    )
    def test_the_fixed_segment_and_what_is_left(self, parts, fixed, rest):
        assert collapse_prefix(parts) == (fixed, rest)


class TestHosts:
    @pytest.mark.parametrize(
        ("value", "host"),
        [
            ("https://User:pw@Example.COM:8080/a/b?token=abc#frag", "example.com"),
            ("example.com/path?q=1", "example.com"),
            ("example.com", "example.com"),
            ("Example.com:8080", "example.com"),
            ("http://[::1]:8000/x", "::1"),
            ("http://[abc", "http://[abc"),
            ("", ""),
        ],
    )
    def test_the_host_alone(self, value, host):
        assert host_of(value) == host

    def test_a_url_and_a_domain_of_one_host_share_a_pseudonym(self):
        url = P.entity("https://example.com/secret/path?key=value#x", "url")
        assert url == f"dom-{h('domain', 'example.com')}"
        assert P.entity("example.com", "domain") == url
        assert P.entity("EXAMPLE.com:443", "domain") == url

    def test_the_path_query_and_fragment_are_not_in_the_result(self):
        out = P.entity("https://example.com/secret/path?key=value#frag", "url")
        for leaked in ("secret", "key", "value", "frag", "example"):
            assert leaked not in out

    def test_any_other_type_is_one_pseudonym_of_the_whole_value(self):
        assert P.entity("opened", "event") == f"ent-{h('entity', 'opened')}"
        assert P.entity("opened", None) == f"ent-{h('entity', 'opened')}"


texts = st.text(min_size=1, max_size=40)


class TestProperties:
    @given(salt=st.binary(min_size=16, max_size=64), value=texts)
    def test_the_same_salt_and_value_give_the_same_pseudonym(self, salt, value):
        assert Pseudonymizer(salt).whole("project", value) == Pseudonymizer(salt).whole(
            "project", value
        )

    @given(
        one=st.binary(min_size=16, max_size=64),
        two=st.binary(min_size=16, max_size=64),
        value=texts.filter(lambda text: text != LAST_PROJECT),
    )
    def test_another_salt_gives_another_pseudonym(self, one, two, value):
        assume(one != two)
        assert Pseudonymizer(one).whole("project", value) != Pseudonymizer(two).whole(
            "project", value
        )

    @given(st.sets(texts.filter(lambda text: text != LAST_PROJECT), min_size=2, max_size=300))
    def test_distinct_values_never_collide_on_a_sample(self, values):
        assert len({P.whole("project", value) for value in values}) == len(values)

    @given(texts)
    def test_a_field_is_a_namespace(self, value):
        assert P.token("project", value) != P.token("branch", value)
        assert P.token("segment", value) != P.token("domain", value)

    @given(st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=4))
    def test_a_pseudonym_does_not_contain_the_value(self, value):
        # The result is a lower-case tag and lower-case hex, so no run of capitals is in it.
        assert value not in P.whole("project", value)


letters = st.text(alphabet="ghijklmnopqrstuvwxyz", min_size=4, max_size=10)
# Letters that no tag and no hex digit contains, and an extension that none of them can sit in.
names = st.tuples(
    st.lists(letters, max_size=5),
    letters,
    st.sampled_from([".py", ".ts", ".md", ".rs", ""]),
    st.sampled_from(["/", "\\"]),
    st.booleans(),
)


def build(parts) -> tuple[str, list[str], str]:
    directories, stem, extension, separator, rooted = parts
    path = separator.join([*directories, stem + extension])
    return ("" if not rooted else separator) + path, [*directories, stem], separator


class TestPathProperties:
    @given(names)
    def test_the_depth_is_kept(self, parts):
        path, _, separator = build(parts)
        assert P.entity(path, "file").count("/") == path.count(separator)

    @given(names)
    def test_the_final_extension_is_kept(self, parts):
        path, _, _ = build(parts)
        assert go_extension(P.entity(path, "file")) == go_extension(path)

    @given(names)
    def test_no_name_of_the_original_path_is_in_the_result(self, parts):
        path, segments, _ = build(parts)
        out = P.entity(path, "file")
        for segment in segments:
            assert segment not in out

    @given(names)
    def test_the_same_path_is_the_same_pseudonym_with_either_separator(self, parts):
        path, _, separator = build(parts)
        assert P.entity(path, "file") == P.entity(path.replace(separator, "/"), "file")

    @given(st.lists(letters, min_size=1, max_size=6, unique=True))
    def test_distinct_names_in_a_directory_stay_distinct(self, stems):
        outs = {P.entity(f"/srv/{stem}.py", "file") for stem in stems}
        assert len(outs) == len(stems)
