# heartline

Forensics toolkit for WakaTime-compatible heartbeat data (Hackatime, WakaTime, Wakapi, wakatime-cli).

It imports exports, reproduces the duration rules of Hackatime, WakaTime and Wakapi (each labelled
with how sure we are of it), reconstructs sessions, raises explainable flags and extracts
per-session features. It works on files you already have: it never
calls Hackatime or WakaTime with anyone's API key. A flag is evidence with the innocent
explanations beside it, never a verdict.

Status: alpha, not released. Nothing has been published to PyPI.

## Try it on generated data

```bash
uv sync
uv run heartline synth --out demo.json --days 14
uv run heartline import demo.json --subject demo --db demo.duckdb
uv run heartline durations compare hackatime wakatime --db demo.duckdb
uv run heartline sessions --db demo.duckdb --limit 5
uv run heartline flags --db demo.duckdb
```

`synth` writes a file that says it is synthetic, and `import` stores it as such. Real exports are
imported the same way and must never be committed. The dashboard needs a build first:

```bash
npm --prefix web ci
npm --prefix web run build
uv run heartline serve --db demo.duckdb
```

## Where to read more

- [docs/guide/index.md](docs/guide/index.md): the user guide, from install to the dashboard. Every command in it is run by a test.
- [docs/README.md](docs/README.md): every document, in reading order.
- [docs/architecture.md](docs/architecture.md): how it is built and why.
- [docs/privacy.md](docs/privacy.md): what leaves your machine when you export, and how to share safely.

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm --prefix web test
uv run sphinx-build -W --keep-going -b html docs site
```

The last command builds the documentation site into `site/` (open `site/index.html`). It fails on any
warning, including a broken link.
