"""The pages of `docs/` that `internal-paths.txt` lists, for the tests that check a built site
leaves them out. Empty in a copy without the file."""

from pathlib import Path

from heartline.demo.markers import internal_patterns


def internal_pages() -> list[str]:
    """The listed pages, relative to `docs/` (`worklog.md`)."""
    return sorted(
        p.removeprefix("docs/")
        for p in internal_patterns()
        if p.startswith("docs/") and p.endswith(".md")
    )


def internal_stems() -> list[str]:
    """The listed pages without their folder and suffix (`worklog`)."""
    return [Path(page).stem for page in internal_pages()]
