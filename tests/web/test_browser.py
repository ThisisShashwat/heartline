"""The dashboard in a real browser: Playwright's Chromium against the real app over a synthetic
database (`web/e2e/`, which builds it in a temporary directory and serves it).

They test the current source and not whatever build was left in `src/heartline/web/static`: the
session builds the dashboard before the workers start when it is older than its sources
(tests/dashboard.py, called from tests/conftest.py), and no test builds it, because another worker
may be reading the folder. They skip, saying why, where there is no `npm`, no Playwright install
or no Chromium (`npm --prefix web run e2e:install`). Chromium lives in `web/node_modules`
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

from heartline.web.frontend import BUNDLED, has_frontend

WEB = Path(__file__).parents[2] / "web"
ENV = {"PLAYWRIGHT_BROWSERS_PATH": "0", **os.environ}
NO_BROWSER = "Executable doesn't exist"  # what Playwright says when `install` was never run
LAUNCH = (
    "import { chromium } from '@playwright/test';"
    "const browser = await chromium.launch(); await browser.close();"
)


def run(command: list[str], timeout: int, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=WEB,
        env=env or ENV,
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
    if not has_frontend(BUNDLED):
        pytest.skip("no built dashboard: run `npm --prefix web run build`")
    return path


def run_project(npm: str, project: str) -> None:
    """One Playwright project, with E2E_PROJECT so that only its server starts (the config)."""
    command = [npm, "run", "e2e", "--", f"--project={project}"]
    result = run(command, timeout=900, env={**ENV, "E2E_PROJECT": project})
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]


def test_the_pages_work_in_a_browser(npm):
    run_project(npm, "pages")


@pytest.mark.slow
def test_a_window_of_100000_heartbeats_paints_in_a_browser(npm):
    run_project(npm, "perf")
