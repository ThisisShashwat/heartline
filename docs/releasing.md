# Releasing

How a version of heartline is released, and what is still undecided. **No agent publishes anything**:
no upload to a package index, no pushed tag, no GitHub release. "Release-ready" means the local
checklist below passes. Tagging and uploading are the author's decision, and so is the license, which
no check can do for them.

## The one blocking step: the license

The code work of 1.0.0 is done and the checklist below passes. One thing no check can do for the
maintainer is left, and a worker must not pick an answer for it:

**The license.** The package has none: no `LICENSE` file, no `license` entry in `pyproject.toml`, no
license classifier. Until one is chosen the code is public but nobody is granted the right to use it, so
**do not publish before choosing**. Once chosen: add the `LICENSE` file, add
`license = "<SPDX identifier>"` and `license-files = ["LICENSE"]` to `[project]` in `pyproject.toml`, and
run `uv run pytest tests/test_packaging.py`, which fails until the metadata, the file and the wheel
agree. Then name it in the README's Status paragraph and in `CHANGELOG.md`.

## Decided, and what follows the first push

These do not block the tag, but each is the maintainer's once the repository has an address.

- **Which documentation goes on the public site: settled.** The demo site is built with `--public`: the
  user guide and the reference pages, the build fails if a file holds a personal or internal marker, and
  `.github/workflows/pages.yml` deploys that copy (see "The demo site" below). Read the built `docs/`
  once before the first publish.
- **Whether to release before real data: settled.** The release notes in `CHANGELOG.md` say that every
  fixture is synthetic, that one real export (aggregates only) has been checked, that the flags'
  thresholds are judgement and that the classifier is an experimental baseline.
- **Where the repository lives.** The README, the demo's pages and the Pages URL use
  `https://github.com/thisisshashwat/heartline` and `https://thisisshashwat.github.io/heartline/` as
  placeholders: change them if the address differs (`grep -rn thisisshashwat .`). The repository has no
  remote yet, so the package has no project URLs and the CI workflow has never run. Once it has an
  address: add `[project.urls]` (source, issues, documentation, changelog), push, and **read the first
  run of every CI job** (`lint`, `text-scan`, `frontend`, `test`, `newest-python`, `wheel`, `oracle`,
  `detect`, `schemas`, `accessibility` and `demo`; `.github/workflows/ci.yml` was only parsed and checked against
  GitHub's workflow schema, never executed; its action versions came from search results and should be
  checked against the actions' release pages). The `oracle` job also needs to pass once on
  `postgres:17`: it has only run on PostgreSQL 16.2, locally.
- **The README's links.** A package index shows the README without the repository around it, so its
  relative links (`docs/guide/index.md`, the screenshots) are dead there. Make them absolute once the
  address is known (`tests/test_packaging.py` checks only that the README is the long description).
- **The name.** Nobody has checked that `heartline` is free on PyPI, or that it should be the name.

## The local checklist

Run these from a clean checkout of the commit to release, on the machine that will publish. Each line
says what it proves.

```bash
git status --short                 # nothing: the release is what is committed
uv sync --locked                   # the lock file is what the tests ran on
uv run ruff check .                # lint
uv run ruff format --check .       # formatting (it also formats the code blocks in the docs)
uv run lint-imports                # the layering contract
uv run pytest --cov --hypothesis-profile=ci   # the whole suite at 200 examples a property, and the coverage gate (below)
npm --prefix web ci                # the dashboard's packages, from its lock file
npm --prefix web test              # the dashboard's tests
npm --prefix web run build         # the dashboard, into the package (needed before uv build)
uv run sphinx-build -W --keep-going -b html docs site   # the documentation site; fails on any warning
uv build                           # the sdist and the wheel, into dist/
uv run --with twine twine check dist/*   # the metadata and the README render on a package index
uv run --isolated --no-project --with dist/heartline-1.0.0-py3-none-any.whl heartline --version
```

- The release command is the whole Python suite with the `ci` Hypothesis profile (200 examples a
  property, derandomised: the profile CI runs) and the coverage gate. The everyday `uv run pytest`
  runs the same tests with 20 examples a property; see "The commands" below for which is which.
  Both include the wheel and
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
- The wheel's file name carries the version: `1.0.0` above is the one in `pyproject.toml`.

### The commands

The suite runs in parallel and has two Hypothesis profiles (T096). Which command to use:

| Command | Examples a property | Processes | For |
| --- | --- | --- | --- |
| `uv run pytest` | 20 (`default`) | one per logical CPU, at most 4 | every day, before each commit |
| `uv run pytest -n0 path::test -x` | 20 | one | a single test, `-k`, a debugger |
| `uv run pytest --cov --hypothesis-profile=ci` | 200, derandomised (`ci`) | one per logical CPU, at most 4 | the release checklist; CI runs it with `HYPOTHESIS_PROFILE=ci` |
| `uv run pytest -m slow -n0` | 20 | one | the benchmarks, which are never part of the gate and write big files to `.tmp/`, and the demo site's build and browser tests (`tests/demo/test_site.py`, about 5 minutes) |

- **Same tests everywhere.** Both profiles collect the same tests; only how hard a property tries
  differs. A property that names its own count (`tests/budget.py`: `examples(25)`) runs 25 under `ci`
  and a fifth of that, never under 5, by default; the import cuts of `tests/robustness/test_import.py`
  step 4 times further apart by default. Nothing is skipped and no assertion changed.
- **How it runs in parallel.** `pyproject.toml` has `-n logical --maxprocesses 4 --dist loadscope`
  (pytest-xdist, with psutil so that `logical` counts logical CPUs; the cap keeps a large machine from
  starting dozens of workers, each of which may run a browser). It was `-n auto`, which counts physical
  cores and gave two workers on this machine (2 cores, 4 logical CPUs); run 036 ran four workers on
  the same tests twice, **963.7 s and 1,294.8 s, against 1,389.8 s on two** (the list below). That is
  faster both times, by 31 and by 7 percent, and **the two runs differ by more than that**: the
  second run's tests took 35 percent longer in all (summed 4,721 s against 3,494 s) with the clock
  probe unchanged, so the noise here is as large as the effect and the size of the gain is not
  known. My reading, not proved: much of a worker's time is spent waiting on the disk and on child
  processes (a browser, `uv build`, `sphinx`), which a third and fourth worker fill, while each test
  runs slower for the company (summed 2,622 s on two workers, 3,494 s and 4,721 s on four).
  `tests/conftest.py` makes the scope of a test
  its module, so a module's own fixtures are built once and a file whose tests build on each other
  (`tests/test_guide.py`) stays on one worker; the cohort tests (`tests/cohort/` and
  `tests/features/test_subject_labels.py`) are one group, because the twelve subject database and its
  table are slow to build. The longest groups are handed out first (`LONGEST` in `tests/conftest.py`).
  Measure again after the suite changes: `uv run pytest --durations=0`, sum the lines by file, and move
  what is on top. `@pytest.mark.xdist_group` does nothing here (pytest 9.2 with pytest-xdist 3.8), which
  is why the groups are made by a scheduler subclass.
- **What the suite cost in run 036** (`uv run pytest --durations=0`, default profile, no `--cov`;
  `scripts/clock_probe.py` beside each, the loop alone in seconds): at `1eb8d53`, 2 workers, 4,670
  passed and 16 skipped in **1,389.8 s** (probe 4.7 before and 11.8 after), 2,622 s of summed per-test
  time, of which 4,031 entries under 1 s are 719 s and the 134 of 3 s and over are 1,245 s; after a
  change to `tests/commands/test_detect.py` (222 s to 100 s alone) and `-n logical`, 4 workers, 4,672
  passed in **963.7 s** (probe 5.1 before and 4.4 after); the same tree again with the plain `uv run
  pytest` (the committed default), 4,672 passed in **1,294.8 s** (probe 4.4 before and 4.7 after, 4,721
  s summed). The probe moved by a factor of 2 inside the first run and did not move across the
  34 percent between the last two, so it does not tell the machine's slow stretches from its quiet
  ones, and a difference of even 30 percent between two runs here proves nothing. The table of what is
  slow, and why 8 minutes is still out of reach without moving
  the end to end tests out of the everyday run (backlog T096b), is in docs/worklog.md run 036.
- **The dashboard is built once, before the workers start** (`tests/dashboard.py`), when it is missing
  or older than `web/src`; no test runs `npm run build`, because a build empties the folder that other
  workers read. After editing `web/`, the next run builds it.
- **The machine decides the clock.** Timings here swing by a factor of 2 or more with whatever else the
  machine is doing (Windows Defender, drivers): a fixed pure Python loop of 30 million additions took
  6.9 s in the quiet hours of run 028 and 16 s in the slow ones. Compare two runs only with that loop
  timed beside them, before and after. **The loop alone is not enough**: it read 7.1 and
  6.1 s around a suite that took 1,298 s, where run 028's took 1,081 s with the loop at 6.6 and
  6.8 s, because a test run is two processes and file work, which the loop does not measure. Use
  `uv run python scripts/clock_probe.py` (the loop, small files and DuckDB files, each alone and two
  at once); on this machine a second process added between almost nothing and two thirds of a core, and
  DuckDB file work (a checkpoint waits for the disk) slowed 1.5 to 3 times. To judge a change to one
  test file, run the file alone with `-n0` before and after, twice, and quote the probe beside each.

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
- `uv tool install dist/heartline-1.0.0-py3-none-any.whl`, then `heartline --version`. It writes to your
  user tool directory, so no agent ran it; the isolated run above installs the same wheel into a throwaway
  environment.
- A walk through the README's commands in a fresh clone: `uv sync`, then each `uv run heartline ...`
  line. `tests/test_guide.py` runs them in order against a temporary folder; this is the same thing on a
  machine with nothing of ours on it.
- `heartline verify` against a listing from a real Hackatime, and an import of a real export, if you
  have them (the Parked item "First contact with real exports").

## The demo site

A static site over synthetic data: the dashboard, a sample report and the documentation ([demo.md](demo.md)).

- **Build it locally:** `uv run heartline demo build` writes `build/demo` (gitignored, about 3 minutes; it
  needs `npm --prefix web install` and the default `uv sync` groups). Open `build/demo/index.html` from disk,
  or serve the folder with any static server. `uv run heartline demo build --out DIR` builds elsewhere; it
  refuses a folder that holds anything but an earlier build.
- **Build the copy for a public site:** `uv run heartline demo build --public --out DIR`. Its
  documentation is the user guide and the reference pages only, and the build fails, naming the file and
  the kind of marker, if any file of the folder holds personal or internal text (docs/demo.md "The public
  build"). The full build's `docs/` is the repository's working notes, so **publish the public build, not
  the full one**.
- **Test it:** `uv run pytest tests/demo/test_site.py -m slow -n0` builds it into a temporary folder and opens
  every page in Chromium from `file://` with no server (`web/e2e/demo.spec.ts`, `site.spec.ts` and
  `a11y.static.spec.ts`, the Playwright project `static`; `HEARTLINE_DEMO_DIR` names the folder when you run them by hand with
  `npm --prefix web run e2e -- --project=static`).
- **Publish it, as the author, once there is a GitHub repository:** push to `main`, then in the repository's
  Settings, Pages, set **Source to GitHub Actions**. `.github/workflows/pages.yml` then builds and deploys
  on each push to `main` (and from the Actions tab by hand). It has never run: the actions' versions
  (`upload-pages-artifact@v5`, `deploy-pages@v5`) came from search results on 2026-11-30 and should be
  checked against their release pages, and the first run needs reading like CI's. The site is at
  `https://<user>.github.io/<repository>/`; every link in it is relative, so the sub-path works.
- **The workflow builds the public copy** (`demo build --public`). The demo's data is synthetic, and
  its documentation is the user guide and the reference pages only, with the build failing if any file holds
  a marker. The full build's `docs/` is the repository's as it is, which includes working notes, so **the
  full build is never published**. The marker search finds a name or a figure and not a sentence that gives
  something away without one, so **read the built `docs/` once before the first publish**.

- **The README's screenshots** are small PNGs in `docs/screenshots/`, written from a built demo:
  `node web/e2e/readme-shots.mjs build/demo docs/screenshots` (it needs the Chromium of
  `npm --prefix web run e2e:install`). Run it again after the dashboard's or the report's look changes.
- **The tour of the demo** is a Playwright spec (`web/e2e/tour.static.spec.ts`) that opens the home page, the
  sample report and five documentation pages in both colour schemes at 1,280 and 390 px, with axe and a
  check for sideways scroll; `docs/demo.md` "Testing the site" has the rest.

## Publishing

All of this is the author's. It is written down so that nobody has to guess, and no agent has run any
of it.

1. Set the version in `pyproject.toml` (`uv lock` follows) and move the `[Unreleased]` notes of
   `CHANGELOG.md` under a heading with the version and the date. There is one version source:
   `heartline --version` reads the installed metadata.
2. **Freeze the schemas of the release.** `uv run python scripts/dump_schemas.py tests/schema_baseline`
   copies the schema files into a folder the tests compare with from then on: a key lost or retyped since
   the release, without a new major version in its schema string, fails `tests/test_schema_files.py`. It is
   stronger than the check against the last commit, which moves with every commit (docs/schemas.md). Commit
   the folder with the release; the next release replaces it. (1.0.0's is committed.)
3. Run the local checklist on the commit, commit, and tag it: `git tag -a v1.0.0 -m "heartline 1.0.0"`.
4. Upload to the test index first and install from there into a new environment:
   `uv publish --publish-url https://test.pypi.org/legacy/` (`--dry-run` shows what it would send).
5. Push the commit and the tag, publish to PyPI with `uv publish`, and create the GitHub release from the
   changelog entry.
6. Afterwards, start the next `[Unreleased]` section.
