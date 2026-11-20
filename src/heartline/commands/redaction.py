"""What the two exports that redact (`privacy export`, `features export`) say and check alike."""

from heartline.commands.render import fail
from heartline.privacy.export import Redaction
from heartline.privacy.salt import salt_id


def refuse_options_with_raw(raw: bool, **given: object) -> None:
    """An error when `--raw` comes with an option that only a redacted export has, since it would
    be ignored without a word. `given` maps each option's spelling to its value."""
    names = [name for name, value in given.items() if value]
    if raw and names:
        fail(f"{' and '.join(names)} apply to a redacted export, not to --raw")


def refuse_options_without(flag: str, enabled: bool, **given: object) -> None:
    """An error when an option that only takes effect with `flag` comes without it (`enabled` is
    whether it was given), since it would be ignored without a word. `given` maps each option's
    spelling to its value."""
    names = [name for name, value in given.items() if value]
    if names and not enabled:
        fail(f"{' and '.join(names)} apply to {flag}, which was not given")


def how(redaction: Redaction | None) -> str:
    """The parenthesis of a write's summary line: raw, or the salt and what happened to the times.
    The shift is never named, since the number would let a reader undo it."""
    if redaction is None:
        return "raw"
    changes = redaction.time_treatment
    times = "" if changes == "kept" else f", times {changes}"
    return f"redacted, salt id {salt_id(redaction.salt)}{times}"
