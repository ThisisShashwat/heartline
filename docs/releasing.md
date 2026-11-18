# Releasing

How a version of heartline is released, and what is still undecided. **No agent publishes anything**:
no upload to a package index, no pushed tag, no GitHub release. "Release-ready" means the local
checklist below passes. Tagging and uploading are the author's decision, and so are the steps in the
next section, which no check can do for them.

## Blocking steps only the author can take

Each of these has to be settled before the first release. None is done, and a worker must not pick an
answer.

1. **The license.** The package has none: no `LICENSE` file, no `license` entry in `pyproject.toml`, no
   license classifier. Choosing one is the author's decision (it has been an open question since the
   first run). Once chosen: add the `LICENSE` file, add `license = "<SPDX identifier>"` and
   `license-files = ["LICENSE"]` to `[project]` in `pyproject.toml`, and run
   `uv run pytest tests/test_packaging.py`, which fails until the metadata, the file and the wheel
   agree.
2. **Where the repository lives.** The repository has no remote, so the package has no project URLs and
   the CI workflow has never run. Once it has an address: add `[project.urls]` (source, issues,
   documentation, changelog), push, and **read the first run of every CI job** (`.github/workflows/ci.yml`
   was only parsed and checked against GitHub's workflow schema, never executed; its action versions came
   from search results and should be checked against the actions' release pages). The `oracle` job also
   needs to pass once on `postgres:17`: it has only run on PostgreSQL 16.2, locally.
3. **The README's links.** A package index shows the README without the repository around it, so its
   relative links (`docs/guide/index.md`, ...) are dead there. Make them absolute once the address is
   known (`tests/test_packaging.py` checks only that the README is the long description).
4. **The name.** Nobody has checked that `heartline` is free on PyPI, or that it should be the name.
5. **Whether to release before real data.** Every fixture is synthetic, and `docs/architecture.md`
   section 11 lists what a real Hackatime export, WakaTime dump or transcript would settle (the
   Parked item "First contact with real exports"). The flags' default thresholds are judgement. Say so in
   the release notes, or wait.

## The local checklist

Run these from a clean checkout of the commit to release, on the machine that will publish. Each line
says what it proves.

```bash
git status --short                 # nothing: the release is what is committed
uv sync --locked                   # the lock file is what the tests ran on
uv run ruff check .                # lint
uv run ruff format --check .       # formatting (it also formats the code blocks in the docs)
uv run lint-imports                # the layering contract
uv run pytest --cov                # the whole suite and the coverage gate (below)
npm --prefix web ci                # the dashboard's packages, from its lock file
npm --prefix web test              # the dashboard's tests
npm --prefix web run build         # the dashboard, into the package (needed before uv build)
uv run sphinx-build -W --keep-going -b html docs site   # the documentation site; fails on any warning
uv build                           # the sdist and the wheel, into dist/
uv run --with twine twine check dist/*   # the metadata and the README render on a package index
uv run --isolated --no-project --with dist/heartline-0.1.0-py3-none-any.whl heartline --version
```

- `uv run pytest` is the whole Python suite (about 17 minutes here). It includes the wheel and
  clean-environment smoke test (`tests/test_packaging.py`, which needs the package index), the guide's
  commands (`tests/test_guide.py`), the docs build (`tests/test_docs_site.py`) and the browser tests
  (`tests/web/test_browser.py`, which skip, saying why, without Playwright and its Chromium:
  `npm --prefix web run e2e:install`). Read the skipped list: a skip that says "no network" or "no
  Chromium" is a check that did not run.
- The Postgres oracle skips without `HEARTLINE_PG_DSN`. To run it with nothing installed, start a
  throwaway Postgres from a wheel: `uv run --isolated --no-project --with pgserver --with tzdata python
  scripts/oracle_local.py` (13 tests, about 10 seconds; PostgreSQL 16.2). To run it against your own
  server: `uv sync --group oracle`, then `HEARTLINE_PG_DSN=postgresql://... uv run pytest tests/oracle
  -v`, on a database you can create a temporary table in.
- The wheel's file name carries the version: `0.1.0` above is the one in `pyproject.toml`.

### The coverage gate

`uv run pytest --cov` measures `src/heartline` (line coverage, through `sys.monitoring`: the default
tracer made the Hypothesis tests about 7 times slower) and fails below the figure in `pyproject.toml`
(`[tool.coverage.report] fail_under`), which is 98 percent. On 2026-11-18 the whole suite measured 99.33
percent of 5,334 statements (the browser tests ran; the Postgres tests, a symlink test and a file-mode
test were skipped), so the gate sits a little under that: it catches a drop, and a few lines that only
one operating system runs do not trip it. Raise it when coverage rises; never lower it to make a build
pass. CI checks it on Linux only. Branch coverage was not measured.

## Manual runs the tests do not do

The guide's `bash` blocks cannot run in a test, and `tests/test_guide.py` lists each one with the reason.
Before a release, run by hand what the list says is run by hand:

- `npm --prefix web ci` and `npm --prefix web run build` (the checklist above does both).
- `uv tool install dist/heartline-0.1.0-py3-none-any.whl`, then `heartline --version`. It writes to your
  user tool directory, so no agent ran it; the isolated run above installs the same wheel into a throwaway
  environment.
- A walk through the README's commands in a fresh clone: `uv sync`, then each `uv run heartline ...`
  line. `tests/test_guide.py` runs them in order against a temporary folder; this is the same thing on a
  machine with nothing of ours on it.
- `heartline verify` against a listing from a real Hackatime, and an import of a real export, if you
  have them (the Parked item "First contact with real exports").

## Publishing

All of this is the author's. It is written down so that nobody has to guess, and no agent has run any
of it.

1. Set the version in `pyproject.toml` (`uv lock` follows) and move the `[Unreleased]` notes of
   `CHANGELOG.md` under a heading with the version and the date. There is one version source:
   `heartline --version` reads the installed metadata.
2. Run the local checklist on the commit, commit, and tag it: `git tag -a v0.1.0 -m "heartline 0.1.0"`.
3. Upload to the test index first and install from there into a new environment:
   `uv publish --publish-url https://test.pypi.org/legacy/` (`--dry-run` shows what it would send).
4. Push the commit and the tag, publish to PyPI with `uv publish`, and create the GitHub release from the
   changelog entry.
5. Afterwards, start the next `[Unreleased]` section.
