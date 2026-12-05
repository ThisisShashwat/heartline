"""The HTML report in a real browser: Playwright's Chromium opening the file from `file://` (T071).

Reading the page is not the same as a browser reading it, and the design leans on three things that
only a browser can answer: that the inline style block is applied under a policy that forbids
everything else, that the policy bites (a request is refused and says so), and that no script runs
for a name that is one. `web/e2e/report-check.mjs` opens the page in both colour schemes at 1,280
and 390 px and prints what it saw; these tests hold that to what the report promises. Screenshots
go to `web/e2e-output/shots/` (gitignored). They skip, saying why, where there is no node, no
Playwright install or no Chromium (`npm --prefix web run e2e:install`).
"""

import json
import os
import shutil
import subprocess
from contextlib import closing
from pathlib import Path

import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.report.html import render_html
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from report.building import beat, imported, report_of

ROOT = Path(__file__).parents[2]
WEB = ROOT / "web"
SHOTS = WEB / "e2e-output" / "shots"
DAY = ROOT / "docs" / "examples" / "synthetic-day.json"
ENV = {"PLAYWRIGHT_BROWSERS_PATH": "0", **os.environ}
NO_BROWSER = "Executable doesn't exist"
LAUNCH = (
    "import { chromium } from '@playwright/test';"
    "const browser = await chromium.launch(); await browser.close();"
)
PAGE = {"light": "rgb(249, 249, 247)", "dark": "rgb(13, 13, 13)"}  # style.py's --page
PAYLOADS = [
    "<script>window.__pwned = 1</script>",
    "<img src=x onerror='window.__pwned = 1'>",
    '"><svg onload="window.__pwned = 1">',
    "</style><script>window.__pwned = 1</script>",
]


@pytest.fixture(scope="module")
def node():
    path = shutil.which("node")
    if path is None:
        pytest.skip("no node on the path")
    if not (WEB / "node_modules" / "@playwright" / "test").is_dir():
        pytest.skip("Playwright is not installed: run `npm --prefix web install`")
    probe = subprocess.run(
        [path, "--input-type=module", "-e", LAUNCH],
        cwd=WEB,
        env=ENV,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if probe.returncode != 0 and NO_BROWSER in probe.stdout + probe.stderr:
        pytest.skip("no Chromium: run `npm --prefix web run e2e:install`")
    return path


def seen_in_browser(node: str, page: Path) -> dict:
    result = subprocess.run(
        [node, str(WEB / "e2e" / "report-check.mjs"), str(page), str(SHOTS)],
        cwd=WEB,
        env=ENV,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    assert result.returncode == 0, (result.stdout + result.stderr)[-3000:]
    return json.loads(result.stdout.splitlines()[-1])


@pytest.fixture(scope="module")
def synthetic_day(node, tmp_path_factory):
    folder = tmp_path_factory.mktemp("browser")
    report = report_of(imported(folder, "day", json.loads(DAY.read_text(encoding="utf-8"))))
    page = folder / "day.html"
    page.write_text(render_html(report), encoding="utf-8", newline="\n")
    return seen_in_browser(node, page)


@pytest.fixture(scope="module")
def hostile(node, tmp_path_factory):
    folder = tmp_path_factory.mktemp("browser-hostile")
    rows = [beat(1_700_000_000.0 + 30 * n, p, f"/{p}/f.py") for n, p in enumerate(PAYLOADS)]
    page = folder / "hostile.html"
    page.write_text(render_html(report_of(imported(folder, "h", rows))), encoding="utf-8")
    return seen_in_browser(node, page)


def test_the_inline_style_is_applied_under_a_policy_that_forbids_everything_else(synthetic_day):
    assert [(r["scheme"], r["width"]) for r in synthetic_day["runs"]] == [
        *[("light", 1280), ("light", 390), ("dark", 1280), ("dark", 390)]
    ]
    for run in synthetic_day["runs"]:
        assert run["background"] == PAGE[run["scheme"]], run["scheme"]
        assert run["csp"] == []
        assert run["errors"] == []


def test_the_policy_bites_a_request_is_refused_and_the_browser_says_why(synthetic_day):
    assert synthetic_day["violationsAtLoad"] == 0
    assert synthetic_day["blocked"] == "blocked"
    refused = synthetic_day["violations"]
    assert [v for v in refused if v.startswith("connect-src")], f"the browser reported {refused}"


def test_the_page_never_scrolls_sideways_on_a_desktop_or_a_phone(synthetic_day):
    for run in synthetic_day["runs"]:
        assert run["scrollWidth"] <= run["innerWidth"], (run["scheme"], run["width"])


def test_the_drawings_are_drawn_with_their_text_inside_the_box_and_apart(synthetic_day):
    for run in synthetic_day["runs"]:
        assert [d["id"] for d in run["drawings"]] == ["hours-title", "gaps-title", "rhythm-title"]
        for drawing in run["drawings"]:
            assert drawing["width"] > 100
            assert drawing["height"] > 100
            assert drawing["outside"] == [], (run["width"], drawing["id"])
            assert drawing["overlapping"] == [], (run["width"], drawing["id"])


def test_a_drawing_is_never_wider_than_the_phone_it_is_on(synthetic_day):
    phone = next(r for r in synthetic_day["runs"] if r["width"] == 390)
    assert all(d["width"] <= 390 - 2 * 16 for d in phone["drawings"])  # the page's 16 px gutter


def test_the_skip_link_is_the_first_stop_of_the_keyboard_and_it_lands_on_the_report(synthetic_day):
    assert synthetic_day["skip"] == {"cls": "skip", "href": "#main", "visible": True}
    assert synthetic_day["landed"] == "#main"


def test_the_data_of_a_figure_is_hidden_until_it_is_asked_for(synthetic_day):
    assert synthetic_day["hiddenBefore"] is True
    assert synthetic_day["shownAfter"] is True


def test_the_print_style_is_black_on_white_without_the_skip_link_and_the_contents(synthetic_day):
    assert synthetic_day["print"] == {
        "background": "rgb(255, 255, 255)",
        "skip": "none",
        "nav": "none",
    }


def test_the_two_series_of_the_engine_figure_differ_by_shape_in_print_and_forced_colors(
    synthetic_day,
):
    """Blue and orange are told apart by colour only, which a grey print and forced colours lose
    (T071a): there the lost time is an outline and the credited time stays solid."""
    bars = synthetic_day["bars"]
    solid = {"fill": "none", "stroke": "none"}
    assert bars["screen"]["lost"]["fill"] != "none"
    assert bars["screen"]["lost"]["stroke"] == "none"
    assert bars["screen"]["key"] == bars["screen"]["lost"]  # the legend swatch is the bar's own
    for medium in ("print", "forced"):
        credited, lost = bars[medium]["credited"], bars[medium]["lost"]
        assert lost["fill"] == "none", medium
        assert lost["stroke"] != "none", medium
        assert float(lost["strokeWidth"].removesuffix("px")) >= 1, medium
        assert credited["fill"] != "none", medium
        assert credited["stroke"] == solid["stroke"], medium
        assert bars[medium]["key"]["fill"] == "none", medium
    assert bars["print"]["lost"]["stroke"] == "rgb(0, 0, 0)"  # the page's ink in print


def test_no_script_runs_for_a_name_that_is_one(hostile):
    for run in hostile["runs"]:
        assert run["pwned"] is None
        assert run["errors"] == []
        assert run["csp"] == []
        assert run["background"] == PAGE[run["scheme"]]
        assert run["scrollWidth"] <= run["innerWidth"]


@pytest.fixture(scope="module")
def index(node, tmp_path_factory):
    """The index of `report --all` over subjects named by the payloads, opened from its folder."""
    folder = tmp_path_factory.mktemp("browser-index")
    db = folder / "payloads.duckdb"
    with closing(connect(db)) as con:
        migrate(con)
        for n, name in enumerate(PAYLOADS):
            rows = [heartbeat(time=1_700_000_000.0 + 30 * k + 9000 * n) for k in range(6)]
            insert_batch(con, create_import(con, name, "hackatime-export"), name, rows)
    out = folder / "out"
    made = CliRunner().invoke(app, ["report", "--all", "--out", str(out), "--db", str(db)])
    assert made.exit_code == 0, made.output
    return seen_in_browser(node, out / "index.html")


def test_the_index_has_its_style_runs_no_script_for_a_name_that_is_one_and_fits_a_phone(index):
    assert [(r["scheme"], r["width"]) for r in index["runs"]] == [
        *[("light", 1280), ("light", 390), ("dark", 1280), ("dark", 390)]
    ]
    for run in index["runs"]:
        assert run["background"] == PAGE[run["scheme"]]
        assert run["pwned"] is None
        assert run["errors"] == []
        assert run["csp"] == []
        assert run["scrollWidth"] <= run["innerWidth"], (run["scheme"], run["width"])


@pytest.fixture(scope="module")
def unattended(node, tmp_path_factory):
    """The report of three days of the synthetic autonomous profile: both groups of flags have
    evidence in it, as tables, which the report of a quiet day does not have (T117)."""
    folder = tmp_path_factory.mktemp("browser-unattended")
    made, db = folder / "bot.json", folder / "bot.duckdb"
    args = ["synth", "--out", str(made), "--profile", "autonomous", "--days", "3", "--seed", "1"]
    assert CliRunner().invoke(app, args).exit_code == 0
    args = ["import", str(made), "--subject", "bot", "--db", str(db)]
    assert CliRunner().invoke(app, args).exit_code == 0
    page = folder / "bot.html"
    page.write_text(render_html(report_of(db)), encoding="utf-8", newline="\n")
    return seen_in_browser(node, page)


def test_a_report_with_evidence_in_both_groups_fits_a_phone_and_runs_nothing(unattended):
    for run in unattended["runs"]:
        assert run["background"] == PAGE[run["scheme"]]
        assert run["pwned"] is None
        assert run["errors"] == []
        assert run["csp"] == []
        assert run["scrollWidth"] <= run["innerWidth"], (run["scheme"], run["width"])


def test_no_page_breaks_a_wcag_2_2_rule_in_either_colour_scheme(
    synthetic_day, hostile, index, unattended
):
    """axe-core over the report of a day, the report whose names are payloads, the index and the
    report with evidence in both groups of flags, with every figure's data open (T093). Level A
    and AA of WCAG 2.2, no exceptions."""
    pages = {"day": synthetic_day, "hostile": hostile, "index": index, "unattended": unattended}
    for name, seen in pages.items():
        assert [a["scheme"] for a in seen["axe"]] == ["light", "dark"], name
        for found in seen["axe"]:
            assert found["violations"] == [], (name, found["scheme"])


def test_the_policy_of_the_index_bites_and_its_skip_link_lands_on_the_main_part(index):
    assert index["violationsAtLoad"] == 0
    assert index["blocked"] == "blocked"
    assert index["skip"] == {"cls": "skip", "href": "#main", "visible": True}
    assert index["landed"] == "#main"
