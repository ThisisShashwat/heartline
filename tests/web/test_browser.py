"""The dashboard in a real browser: Playwright's Chromium against the real app over a synthetic
database (`web/e2e/`, which builds it in a temporary directory and serves it).

These run `npm run build` first, so they test the current source and not whatever build was left in
`src/heartline/web/static`, and they skip, saying why, where there is no `npm`, no Playwright
install or no Chromium (`npm --prefix web run e2e:install`). Chromium lives in `web/node_modules`
(`PLAYWRIGHT_BROWSERS_PATH=0`, set below unless the environment says otherwise): Python from the
Microsoft Store cannot see the per-user cache that `playwright install` fills by default, so the
tests would skip on that machine for good. The page tests write screenshots to
`web/e2e-output/shots/`, which is gitignored.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).parents[2] / "web"
ENV = {"PLAYWRIGHT_BROWSERS_PATH": "0", **os.environ}
NO_BROWSER = "Executable doesn't exist"  # what Playwright says when `install` was never run
LAUNCH = (
    "import { chromium } from '@playwright/test';"
    "const browser = await chromium.launch(); await browser.close();"
)


def run(command: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=WEB,
        env=ENV,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


@pytest.fixture(scope="module")
def npm():
    path, node = shutil.which("npm"), shutil.which("node")
    if path is None or node is None:
        pytest.skip("no npm and node on the path")
    if not (WEB / "node_modules" / "@playwright" / "test").is_dir():
        pytest.skip("Playwright is not installed: run `npm --prefix web install`")
    probe = run([node, "--input-type=module", "-e", LAUNCH], timeout=120)
    if probe.returncode != 0 and NO_BROWSER in probe.stdout + probe.stderr:
        pytest.skip("no Chromium: run `npm --prefix web run e2e:install`")
    built = run([path, "run", "build"], timeout=300)
    assert built.returncode == 0, built.stdout[-3000:] + built.stderr[-1000:]
    return path


def run_project(npm: str, project: str) -> None:
    result = run([npm, "run", "e2e", "--", f"--project={project}"], timeout=900)
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]


def test_the_pages_work_in_a_browser(npm):
    run_project(npm, "pages")


@pytest.mark.slow
def test_a_window_of_100000_heartbeats_paints_in_a_browser(npm):
    run_project(npm, "perf")
