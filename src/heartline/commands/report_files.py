"""Which files `heartline report` writes, where, and what may be overwritten (T070, T081)."""

from pathlib import Path

from heartline.report.html import render_html
from heartline.report.markdown import render_markdown

FORMATS = ("html", "md", "both")
STEM = "report"
INDEX = "index"
SUFFIXES = {"md": ".md", "html": ".html"}
RENDERERS = {"md": render_markdown, "html": render_html}


def kinds_of(fmt: str) -> tuple[str, ...]:
    """The formats `--format` names: both, Markdown first, for `both`."""
    return ("md", "html") if fmt == "both" else (fmt,)


def destinations(out: Path, fmt: str, overwrite: bool) -> dict[str, Path]:
    """The file to write for each format asked for, by format. A folder gets `report.md` and
    `report.html`; a file names the stem that both share. Raises ValueError for anything that would
    write nowhere useful or over something the user did not agree to replace, before any file is
    written."""
    kinds = kinds_of(fmt)
    if out.is_dir():
        stem = out / STEM
    elif out.suffix in {SUFFIXES[kind] for kind in kinds}:
        stem = out.with_name(out.stem)
    else:
        names = " or ".join(SUFFIXES[kind] for kind in kinds)
        raise ValueError(f"--out must be a {names} file or an existing folder, got {out}")
    if not stem.parent.is_dir():
        raise ValueError(f"the folder {stem.parent} does not exist")
    targets = {kind: stem.with_name(stem.name + SUFFIXES[kind]) for kind in kinds}
    check_free(targets.values(), overwrite)
    return targets


def folder_destinations(
    out: Path, fmt: str, stems: dict[str, str], overwrite: bool
) -> dict[str, dict[str, Path]]:
    """For `--all`: the files in the folder `out`, by stem and then by format. `index` is the
    index's stem. `out` is a folder that exists or one whose parent does (the writer makes it).
    Raises ValueError, before anything is written, for a `out` that is a file or has no parent
    folder, and for a file that exists (unless `overwrite`)."""
    if out.exists() and not out.is_dir():
        raise ValueError(f"--all writes into a folder, and {out} is a file")
    if not out.parent.is_dir():
        raise ValueError(f"the folder {out.parent} does not exist")
    kinds = kinds_of(fmt)
    found = {
        stem: {kind: out / (stem + SUFFIXES[kind]) for kind in kinds}
        for stem in (INDEX, *stems.values())
    }
    check_free([path for files in found.values() for path in files.values()], overwrite)
    return found


def check_free(paths, overwrite: bool) -> None:
    for path in paths:
        if path.exists() and not overwrite:
            raise ValueError(f"{path} exists; pass --overwrite to replace it")
