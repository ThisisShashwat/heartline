"""Every reference query is still the upstream text (architecture.md section 7.3, layer 3).

A reference file under `src/heartline/durations/reference/` has a header naming its upstream file,
commit and blob, and its SQL is the upstream Ruby SQL with a short list of documented substitutions.
These tests read the pinned Ruby from `vendor-src/` and check both claims, so neither the header nor
the SQL can drift from the source without a test failing.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
VENDOR = ROOT / "vendor-src"
REFERENCE = ROOT / "src" / "heartline" / "durations" / "reference"

HEADER_KEYS = ("upstream", "commit", "file", "blob", "methods", "fetched", "copyright", "license")
KEY_LINE = re.compile(r"^-- {3}(\w+) +(\S.*)$")
CONTINUATION = re.compile(r"^-- {4,}(\S.*)$")

# The substitutions every header lists, applied to a Ruby fragment to give its SQL.
SUBSTITUTIONS = {
    "#{quoted_table_name}": '"heartbeats"',
    "#{timeout}": "{timeout}",
    "#{group_expr}": "{group_expr}",
    "#{field_expr}": "{field_expr}",
    "::integer": "",
}


@dataclass(frozen=True)
class Fragment:
    """A piece of Ruby SQL and the SQL it becomes (None when only the substitutions apply)."""

    ruby: str
    sql: str | None = None


# The Ruby text is copied from heartbeatable.rb, and a test below finds each in the real file.
R1 = (
    Fragment(
        "LAG(time) OVER (ORDER BY time, #{quoted_table_name}.id) as duration_start, "
        "time as duration_end"
    ),
    Fragment(
        "heartbeat_intervals.*, CASE WHEN heartbeat_intervals.duration_start IS NULL "
        "OR heartbeat_intervals.duration_end IS NULL THEN 0 "
        "ELSE LEAST(heartbeat_intervals.duration_end - heartbeat_intervals.duration_start, "
        "#{timeout}) END AS duration"
    ),
    Fragment("SELECT COALESCE(SUM(duration), 0)::integer FROM ("),
    Fragment(") AS durations"),
    # Rails wraps a where string in parentheses, and renders `where.not(time: nil)` in full.
    Fragment(
        'where("time >= 0 AND time <= ?", 253402300799)',
        "(time >= 0 AND time <= 253402300799)",
    ),
    Fragment("where.not(time: nil)", '"heartbeats"."time" IS NOT NULL'),
)

R2 = (
    Fragment(
        "#{group_expr} as grouped_time, "
        "LAG(time) OVER (PARTITION BY #{group_expr} ORDER BY time, #{quoted_table_name}.id) "
        "as duration_start, time as duration_end"
    ),
    R1[1],  # with_capped_duration
    Fragment("SELECT grouped_time, COALESCE(SUM(duration), 0)::integer as duration FROM ("),
    Fragment(") AS durations GROUP BY grouped_time"),
    R1[4],  # with_valid_timestamps
    R1[5],  # where.not(time: nil)
)

# `::integer` stays in R3's day expression, so its fragments are all explicit pairs.
AI_DAY_COLUMNS = " ".join(
    f"COALESCE(SUM(duration) FILTER (WHERE ai AND day = {day}), 0){',' if day < 6 else ''}"
    for day in range(7)
)
R3 = (
    Fragment(
        "user_id, category = 'ai coding' AS ai, "
        "FLOOR((time - #{connection.quote(range.begin.to_f)}) / 86400)::integer AS day, "
        "LEAST(COALESCE(time - LAG(time) OVER (PARTITION BY user_id ORDER BY time, "
        "#{quoted_table_name}.id), 0), #{heartbeat_timeout_duration.to_i}) AS duration",
        "SELECT user_id, category = 'ai coding' AS ai, "
        "FLOOR((time - {range_begin}) / 86400)::integer AS day, "
        "LEAST(COALESCE(time - LAG(time) OVER (PARTITION BY user_id ORDER BY time, "
        '"heartbeats".id), 0), {timeout}) AS duration',
    ),
    Fragment(
        "SELECT user_id, COALESCE(SUM(duration) FILTER (WHERE NOT ai), 0),",
        "SELECT user_id, COALESCE(SUM(duration) FILTER (WHERE NOT ai), 0),",
    ),
    Fragment(AI_DAY_COLUMNS, AI_DAY_COLUMNS),
    Fragment(") AS gaps GROUP BY user_id", ") AS gaps GROUP BY user_id"),
    Fragment(
        "where(time: range).with_valid_timestamps",
        '"heartbeats"."time" BETWEEN {range_begin} AND {range_end} '
        "AND (time >= 0 AND time <= 253402300799)",
    ),
    R1[4],  # with_valid_timestamps
)

# `attributed_durations_by` (T025): the whole chain's gaps, each to the later heartbeat's field.
R4 = (
    Fragment(
        "scope.unscope(:group, :select, :order).select(:id, :time, field)",
        '"heartbeats"."id", "heartbeats"."time", "heartbeats".{field_expr}',
    ),
    Fragment(
        "attribution_heartbeats.#{field_expr} AS bucket, "
        "LAG(attribution_heartbeats.time) OVER ( "
        "ORDER BY attribution_heartbeats.time, attribution_heartbeats.id ) AS duration_start, "
        "attribution_heartbeats.time AS duration_end"
    ),
    R1[1],  # with_capped_duration
    Fragment("SELECT bucket, COALESCE(SUM(duration), 0)::integer AS duration FROM ("),
    Fragment(") attributed_durations WHERE bucket IS NOT NULL AND bucket <> '' GROUP BY bucket"),
    R1[4],  # with_valid_timestamps
)

# Reference file -> the upstream file under vendor-src/<repo>/ and the fragments copied from it.
HEARTBEATABLE = "hackatime/app/models/concerns/heartbeatable.rb"
REFERENCES = {
    "hackatime_ungrouped.sql": (HEARTBEATABLE, R1),
    "hackatime_grouped.sql": (HEARTBEATABLE, R2),
    "hackatime_by_day.sql": (HEARTBEATABLE, R3),
    "hackatime_attributed.sql": (HEARTBEATABLE, R4),
}


def squash(text: str) -> str:
    """The text with every run of whitespace as one space, as Rails' `squish` writes it."""
    return " ".join(text.split())


def blob_sha(path: Path) -> str:
    """The git blob SHA-1 of a file, with line endings as git stores them (LF)."""
    body = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(body) + body).hexdigest()


def header_of(path: Path) -> dict[str, str]:
    """The `key value` lines of a reference file's leading comment, continuations joined."""
    fields: dict[str, str] = {}
    key = None
    for line in path.read_text("utf-8").splitlines():
        if not line.startswith("--"):
            break
        if match := KEY_LINE.match(line):
            key = match[1]
            fields[key] = match[2]
        elif (match := CONTINUATION.match(line)) and key:
            fields[key] += " " + match[1]
    return fields


def sql_code(path: Path) -> str:
    """A reference file without its comments, whitespace squashed."""
    lines = path.read_text("utf-8").splitlines()
    return squash("\n".join(line for line in lines if not line.startswith("--")))


def pinned_commit(repo: str) -> str:
    """The commit `vendor-src/README.md` pins for `repo`."""
    readme = (VENDOR / "README.md").read_text("utf-8")
    row = re.search(rf"\| `{repo}/` \|.*?commit `([0-9a-f]{{40}})`", readme)
    assert row, f"vendor-src/README.md does not pin a commit for {repo}"
    return row[1]


def reference_files():
    return sorted(path.name for path in REFERENCE.glob("*.sql"))


def test_every_reference_file_is_covered_here():
    assert reference_files() == sorted(REFERENCES)


@pytest.mark.parametrize("name", REFERENCES)
def test_the_header_names_every_field(name):
    header = header_of(REFERENCE / name)
    assert [key for key in HEADER_KEYS if key not in header] == []


@pytest.mark.parametrize("name", REFERENCES)
def test_the_header_matches_the_vendored_file(name):
    path, _ = REFERENCES[name]
    repo = path.split("/")[0]
    upstream = VENDOR / path
    header = header_of(REFERENCE / name)
    assert header["upstream"] == f"https://github.com/hackclub/{repo}"
    assert header["commit"] == pinned_commit(repo)
    assert f"vendor-src/{repo}/" in header["fetched"]
    assert header["file"] == path.removeprefix(f"{repo}/")
    assert header["blob"] == blob_sha(upstream)


@pytest.mark.parametrize("name", REFERENCES)
def test_the_header_methods_exist_upstream(name):
    path, _ = REFERENCES[name]
    ruby = (VENDOR / path).read_text("utf-8")
    methods = re.findall(r"`(\w+)`", header_of(REFERENCE / name)["methods"])
    assert methods
    assert [method for method in methods if not re.search(rf"def {method}\b", ruby)] == []


@pytest.mark.parametrize("name", REFERENCES)
def test_the_header_quotes_the_licence_file(name):
    path, _ = REFERENCES[name]
    repo = path.split("/")[0]
    licence = (VENDOR / repo / "LICENSE").read_text("utf-8")
    header = header_of(REFERENCE / name)
    assert header["copyright"] in licence
    assert header["license"].startswith(licence.split()[0])  # "MIT"


def cases():
    return [(name, fragment) for name, (_, found) in REFERENCES.items() for fragment in found]


def ids():
    return [f"{name}:{fragment.ruby[:40]}" for name, fragment in cases()]


@pytest.mark.parametrize(("name", "fragment"), cases(), ids=ids())
def test_each_fragment_is_in_the_upstream_file(name, fragment):
    path, _ = REFERENCES[name]
    assert squash(fragment.ruby) in squash((VENDOR / path).read_text("utf-8"))


@pytest.mark.parametrize(("name", "fragment"), cases(), ids=ids())
def test_each_fragment_is_in_the_reference_sql_after_the_substitutions(name, fragment):
    expected = fragment.sql
    if expected is None:
        expected = fragment.ruby
        for ruby, sql in SUBSTITUTIONS.items():
            expected = expected.replace(ruby, sql)
    assert squash(expected) in sql_code(REFERENCE / name)
