"""The whole static demo (T101, T103): the folder one command builds, and the browser tests that
open it from disk. The build runs Sphinx, Vite and the snapshot, about three minutes, so the tests
that need it are `slow` (docs/releasing.md runs them with `-m slow`); the checks of what it
refuses and of the home page are not."""

import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from typer.testing import CliRunner

from demo.internal import internal_stems
from heartline.cli import app
from heartline.demo.links import broken_links
from heartline.demo.markers import MARKERS, scan_folder
from heartline.demo.site import (
    MARKER,
    PUBLIC_MARK,
    build_site,
    check_out,
    check_public_target,
    home_page,
)

WEB = Path(__file__).parents[2] / "web"
ENV = {"PLAYWRIGHT_BROWSERS_PATH": "0", **os.environ}
NO_BROWSER = "Executable doesn't exist"
LAUNCH = (
    "import { chromium } from '@playwright/test';"
    "const browser = await chromium.launch(); await browser.close();"
)
runner = CliRunner()

# --- what it refuses, and the home page ---------------------------------------------------------


def test_it_builds_into_a_new_folder_an_empty_one_or_an_earlier_build(tmp_path):
    check_out(tmp_path / "new")
    check_out(tmp_path)
    (tmp_path / MARKER).write_text("earlier", encoding="utf-8")
    (tmp_path / "index.html").write_text("an earlier page", encoding="utf-8")
    check_out(tmp_path)


def test_it_refuses_a_folder_that_holds_something_else(tmp_path):
    (tmp_path / "mine.txt").write_text("not a demo", encoding="utf-8")
    with pytest.raises(ValueError, match="not an earlier demo build"):
        check_out(tmp_path)
    assert (tmp_path / "mine.txt").read_text(encoding="utf-8") == "not a demo"


def test_it_refuses_a_file(tmp_path):
    file = tmp_path / "file"
    file.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="is a file"):
        check_out(file)


def test_the_command_refuses_a_folder_that_holds_something_else_before_building(tmp_path):
    (tmp_path / "mine.txt").write_text("x", encoding="utf-8")
    result = runner.invoke(app, ["demo", "build", "--out", str(tmp_path)])
    assert result.exit_code == 1
    assert "not an earlier demo build" in result.output
    assert sorted(p.name for p in tmp_path.iterdir()) == ["mine.txt"]


def test_a_relative_folder_is_built_into_where_it_says_and_not_beside_the_front_end(
    tmp_path, monkeypatch
):
    """Vite reads a relative `--outDir` from `web/`, so the default `build/demo` once built the
    dashboard into `web/build/demo` and left the demo with last time's. Each tool is replaced by a
    recorder: what matters is the folder each one is handed."""
    from heartline.demo import site

    given = {}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(site, "build_database", lambda db, work: None)
    monkeypatch.setattr(site, "build_dashboard", lambda target: given.update(dashboard=target))
    monkeypatch.setattr(site, "write_snapshot", lambda db, target: given.update(snapshot=target))
    monkeypatch.setattr(site, "write_sample", lambda db, out: given.update(sample=out))
    monkeypatch.setattr(site, "build_docs", lambda target, cache: given.update(docs=target))
    monkeypatch.setattr(site, "check_links", lambda out: given.update(links=out))
    home = build_site(Path("build") / "demo")
    folder = (tmp_path / "build" / "demo").resolve()
    assert home == folder / "index.html"
    assert given["dashboard"] == given["snapshot"] == folder / "dashboard"
    assert given["sample"] == folder
    assert given["links"] == folder
    assert all(Path(path).is_absolute() for path in given.values())
    assert (folder / MARKER).is_file()


def test_a_build_whose_home_page_links_to_nothing_fails_and_says_which_link(tmp_path, monkeypatch):
    """With the parts replaced by nothing, the home page's links lead nowhere."""
    from heartline.demo import site

    monkeypatch.setattr(site, "build_database", lambda db, work: None)
    for part in ("build_dashboard", "write_snapshot", "write_sample", "build_docs"):
        monkeypatch.setattr(site, part, lambda *args: None)
    with pytest.raises(ValueError, match="8 broken link") as raised:
        build_site(tmp_path / "demo")
    assert "index.html: report.html is not in the folder" in str(raised.value)


def test_the_commands_are_listed():
    result = runner.invoke(app, ["demo", "--help"])
    assert result.exit_code == 0
    assert "build" in result.output
    assert "snapshot" in result.output


def test_the_build_command_has_a_public_option_that_reaches_the_build(tmp_path, monkeypatch):
    from heartline.demo import site

    assert "--public" in runner.invoke(app, ["demo", "build", "--help"]).output
    given = []
    monkeypatch.setattr(
        site, "build_site", lambda out, public=False: given.append(public) or out / "index.html"
    )
    assert runner.invoke(app, ["demo", "build", "--out", str(tmp_path)]).exit_code == 0
    done = runner.invoke(app, ["demo", "build", "--public", "--out", str(tmp_path)])
    assert done.exit_code == 0, done.output
    assert "built the public demo" in done.output
    assert given == [False, True]


def test_a_public_build_refuses_a_folder_that_holds_a_full_build_of_the_docs(tmp_path):
    """Sphinx never removes a page, so the internal pages of a full build would stay."""
    (tmp_path / MARKER).write_text("earlier", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "worklog.html").write_text("an internal page", encoding="utf-8")
    with pytest.raises(ValueError, match="not an earlier public build"):
        check_public_target(tmp_path)
    (tmp_path / "docs" / PUBLIC_MARK).write_text("earlier", encoding="utf-8")
    check_public_target(tmp_path)
    check_public_target(tmp_path / "elsewhere")


def test_the_public_home_page_says_the_documentation_is_the_guide_and_the_reference():
    assert "the user guide and the reference" in home_page(public=True)
    assert "the user guide and the design" in home_page()
    assert "the design" not in home_page(public=True)


def test_the_home_page_links_the_three_parts_and_five_pages_of_the_guide_and_says_what_it_is():
    page = home_page()
    assert re.findall(r'href="([^"]+)"', page) == [
        "dashboard/index.html",
        "report.html",
        "docs/index.html",
        "docs/guide/index.html",
        "docs/guide/install.html",
        "docs/guide/durations.html",
        "docs/guide/flags.html",
        "docs/guide/privacy.html",
    ]
    assert "Demo data" not in page  # no notice above the page
    assert "twelve invented subjects" in page  # the lead says what the data is
    assert "open-source toolkit for understanding and auditing" in page
    assert "uv run heartline synth" in page
    assert "http" not in page


# --- the built folder ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "demo"
    build_site(out)
    return out


def attributes(page: str) -> list[tuple[str, str]]:
    return re.findall(r'\b(href|src)="([^"]*)"', page)


@pytest.mark.slow
def test_the_folder_has_every_part(site):
    for name in ("index.html", "report.html", "dashboard/index.html", "dashboard/demo-data.js"):
        assert (site / name).is_file(), name
    assert (site / "docs" / "index.html").is_file()
    assert (site / ".nojekyll").is_file()
    assert (site / MARKER).is_file()


@pytest.mark.slow
def test_every_link_and_script_of_the_pages_goes_to_a_file_of_the_folder(site):
    pages = ["index.html", "report.html", "dashboard/index.html", "docs/index.html"]
    for name in pages:
        base = (site / name).parent
        for attribute, target in attributes((site / name).read_text(encoding="utf-8")):
            parts = urlsplit(target)
            if parts.scheme in {"http", "https"}:  # a link out (Sphinx's footer), never a fetch
                assert attribute == "href", f"{name}: {target} is fetched from outside"
                continue
            if target.startswith("#") or not target:
                continue
            path = unquote(parts.path)
            assert not path.startswith("/"), f"{name}: {target} is absolute"
            assert (base / path).exists(), f"{name}: {target} is not in the folder"


@pytest.mark.slow
def test_no_page_has_an_absolute_link_and_no_file_has_the_place_it_was_built_in(site):
    here = {str(site), site.as_posix(), str(site.parent), site.parent.as_posix()}
    for path in site.rglob("*"):
        if not path.is_file() or path.suffix in {".png", ".ico", ".woff", ".woff2", ".map"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        assert not [place for place in here if place in text], f"{path} names where it was built"
        if path.suffix == ".html":
            for _, target in attributes(text):
                assert not re.match(r"(/[^/]|[A-Za-z]:[\\/]|file:)", target), f"{path}: {target}"


@pytest.mark.slow
def test_the_dashboard_is_one_classic_script_that_loads_the_snapshot_first(site):
    page = (site / "dashboard" / "index.html").read_text(encoding="utf-8")
    assert 'type="module"' not in page
    assert "crossorigin" not in page
    assert page.index("demo-data.js") < page.index("assets/index-")
    snapshot = (site / "dashboard" / "demo-data.js").read_text(encoding="utf-8")
    assert snapshot.startswith("window.HEARTLINE_DEMO={")
    assert '"synthetic":true' in snapshot[:2000]


@pytest.fixture(scope="module")
def public_site(tmp_path_factory):
    out = tmp_path_factory.mktemp("public-site") / "demo"
    build_site(out, public=True)
    return out


@pytest.mark.slow
def test_the_public_build_has_every_part_and_the_public_pages_alone(public_site):
    for name in ("index.html", "report.html", "dashboard/index.html", "dashboard/demo-data.js"):
        assert (public_site / name).is_file(), name
    assert (public_site / "docs" / PUBLIC_MARK).is_file()
    built = {
        p.relative_to(public_site / "docs").as_posix()
        for p in (public_site / "docs").rglob("*.html")
    }
    assert "guide/install.html" in built
    assert "model-card.html" in built
    assert not {f"{stem}.html" for stem in internal_stems()} & built
    home = (public_site / "index.html").read_text(encoding="utf-8")
    assert "the user guide and the reference" in home


@pytest.mark.slow
@pytest.mark.skipif(not MARKERS, reason="a public copy has no internal-markers.toml")
def test_no_file_of_the_public_build_holds_a_marker(public_site):
    """Every file of the whole folder: the documentation, the sample report, the dashboard's script
    and its snapshot, which is the scan the build itself runs, run again."""
    assert scan_folder(public_site) == []


@pytest.mark.slow
def test_every_link_of_the_public_pages_goes_to_a_file_of_the_folder(public_site):
    for name in ("index.html", "docs/index.html", "docs/guide/index.html", "docs/cli.html"):
        base = (public_site / name).parent
        for attribute, target in attributes((public_site / name).read_text(encoding="utf-8")):
            parts = urlsplit(target)
            if parts.scheme in {"http", "https"} or target.startswith("#") or not target:
                continue
            assert (base / unquote(parts.path)).exists(), f"{name}: {target} ({attribute})"


@pytest.mark.slow
def test_every_link_of_every_page_of_the_public_build_resolves(public_site):
    """The whole folder, not four pages: each `href` and `src` of every page leads to a file of the
    folder, a fragment to an element of its page, and nothing is fetched from outside."""
    assert len(list(public_site.rglob("*.html"))) > 15
    assert broken_links(public_site) == []


@pytest.fixture(scope="module")
def npm():
    path, node = shutil.which("npm"), shutil.which("node")
    if path is None or node is None:
        pytest.skip("no npm and node on the path")
    if not (WEB / "node_modules" / "@playwright" / "test").is_dir():
        pytest.skip("Playwright is not installed: run `npm --prefix web install`")
    probe = subprocess.run(
        [node, "--input-type=module", "-e", LAUNCH],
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


def browse(npm: str, folder: Path, *files: str) -> subprocess.CompletedProcess:
    """The `static` Playwright project over `folder`, opened from `file://` with no server."""
    command = [npm, "run", "e2e", "--", "--project=static", *files]
    env = {**ENV, "E2E_PROJECT": "static", "HEARTLINE_DEMO_DIR": str(folder)}
    return subprocess.run(
        command,
        cwd=WEB,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )


@pytest.mark.slow
def test_every_page_renders_with_data_from_disk_with_no_server(npm, site):
    result = browse(npm, site)
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]


@pytest.mark.slow
def test_every_page_of_the_public_build_renders_with_no_server(npm, public_site):
    """The copy `pages.yml` deploys: the same browser tests, axe in both themes at both widths
    included, over the public documentation."""
    result = browse(npm, public_site)
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]


@pytest.mark.slow
def test_a_snapshot_that_lacks_a_key_fails_the_browser_test(npm, site, tmp_path):
    broken = tmp_path / "broken"
    shutil.copytree(site, broken)
    data = broken / "dashboard" / "demo-data.js"
    text = data.read_text(encoding="utf-8")
    key = '"/api/cohort/outliers?tz=UTC":'
    assert key in text
    data.write_text(text.replace(key, '"/api/cohort/outliers?tz=gone":'), encoding="utf-8")
    result = browse(npm, broken, "demo.spec.ts")
    assert result.returncode != 0
    assert "cohort" in (result.stdout + result.stderr)
