# Install

heartline needs Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). It is **not on PyPI yet**:
a step of its release that only its author can take is still open, so for now you install it from a
checkout of the repository.<!-- internal:start --> The checklist is [releasing.md](../releasing.md).<!-- internal:end -->

## From a checkout

```bash
uv sync
uv run heartline --version
```

`uv sync` makes a virtual environment in the checkout, installs heartline into it and installs the
tools the tests use. Every command in this guide is `heartline ...`: put `uv run` in front of it, or
activate the environment (`.venv/Scripts/activate` on Windows, `source .venv/bin/activate` elsewhere).

## The dashboard needs a build

The dashboard is a web app in `web/`. The Python package serves a build of it, and a checkout does not
have one until you make it (it needs [Node.js](https://nodejs.org/) 20.19, or 22.12 or newer: that is what Vite 8 asks for):

```bash
npm --prefix web ci
npm --prefix web run build
```

Without the build, `heartline serve` still serves the API and says so. Everything else in this guide
works without Node.

## As a wheel

A wheel is the installable file. Build the dashboard first (above), or the wheel has the API alone:

```bash
uv build
uv run --isolated --no-project --with dist/heartline-1.0.0-py3-none-any.whl heartline --version
```

The second command installs the wheel into a throwaway environment and runs it there, which is how
you find out that the wheel works without the checkout. `uv tool install` or `pip install` on the same
file gives you a permanent `heartline` command.

## Check it works

```text
$ heartline db init
heartline.duckdb: applied migrations [1, 2, 3, 4, 5, 6], schema version 6
```

heartline keeps everything in one [DuckDB](https://duckdb.org/) file. It is `./heartline.duckdb` unless
you pass `--db FILE` or set `HEARTLINE_DB`. `db init` makes it (running it again changes nothing) and
`heartline db info` shows what is inside.

```text
$ heartline db info
```

It prints the DuckDB and schema versions, a row count per table and the subjects (how many, and the
names of the first ten): after several imports it is where to see what you have. A fresh file has none.

Next: [import some data](import.md).
