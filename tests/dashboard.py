"""The Vite build of the dashboard in the package (`src/heartline/web/static`), made once per run.

The build is read by `heartline serve`'s tests, by the wheel and by the guide, and it is what the
browser tests drive, so it has to be there and current before any test starts. With the suite in
parallel (`-n logical`) a test that ran `npm run build` itself would empty the folder while another
worker read it, so `tests/conftest.py` builds it in the process that starts the workers, when it is
missing or older than the sources, and no test builds it.
"""

import shutil
import subprocess
from pathlib import Path

from heartline.web.frontend import BUNDLED, has_frontend

WEB = Path(__file__).parents[1] / "web"
# What a build is made from. `node_modules` is left out: it changes when a package is installed,
# and then `npm run build` is a decision for the person who installed it.
SOURCES = ("src", "index.html", "vite.config.ts", "tsconfig.json", "package.json")
BUILD_TIMEOUT_S = 300


def is_stale() -> bool:
    """True when there is no build, or a file it is made from is newer than it."""
    if not has_frontend(BUNDLED):
        return True
    built = (BUNDLED / "index.html").stat().st_mtime
    files = [path for name in SOURCES for path in (WEB / name, *(WEB / name).rglob("*"))]
    return any(path.stat().st_mtime > built for path in files if path.is_file())


def build_if_stale() -> str | None:
    """Run `npm run build` when the build is stale, and say what went wrong, or None.

    With no `npm` or no installed packages it does nothing: the tests that need the build skip,
    saying why, as they did before.
    """
    npm = shutil.which("npm")
    if npm is None or not (WEB / "node_modules").is_dir() or not is_stale():
        return None
    done = subprocess.run(
        [npm, "run", "build"],
        cwd=WEB,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=BUILD_TIMEOUT_S,
    )
    return None if done.returncode == 0 else done.stdout[-3000:] + done.stderr[-1000:]
