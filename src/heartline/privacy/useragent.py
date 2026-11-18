"""What an export keeps of a `user_agent` (architecture.md section 9).

`wakatime/v2.28.4 (windows-10.0.19045-amd64) go1.24.0 vscode/1.95.0 vscode-wakatime/25.0.0` becomes
`wakatime/v2.28.4 (windows-amd64) vscode/1.95.0 vscode-wakatime/25.0.0`: the wakatime-cli version,
the OS family and the architecture, and every `name/version` product (the editor and its plugin).
The kernel and build numbers, the Go or Python runtime and any free text are gone. This is a
pattern and not `heartline.ingest.useragent`, which `privacy` may not import (it would put the
whole parser on the audited path); it only has to know what is safe to keep, not what it means.
"""

import re

AGENT = re.compile(
    r"wakatime/(?P<cli>[A-Za-z0-9._+-]+)\s+\((?P<platform>[^)]*)\)(?:\s+(?P<products>.*))?",
    re.DOTALL,
)
PRODUCT = re.compile(r"[A-Za-z][A-Za-z0-9_.+-]*/[A-Za-z0-9_.+-]+")
# Only a name from this list is kept as the OS family: the first word of the platform is a host
# name in some agents (`johns-macbook-arm64`), and a name must never get through on its own.
OS_FAMILIES = frozenset(
    {"windows", "linux", "darwin", "macos", "freebsd", "openbsd", "netbsd", "dragonfly"}
    | {"solaris", "illumos", "aix", "android", "ios", "wsl"}
)
ARCHITECTURES = frozenset(
    {"amd64", "arm64", "arm", "386", "x86", "x86_64", "i386", "i686", "aarch64", "riscv64"}
    | {"ppc64", "ppc64le", "s390x", "mips", "mips64", "mipsle", "mips64le", "loong64"}
)


def reduce_user_agent(text: str) -> str | None:
    """The reduced user agent, or None when `text` is not a wakatime-cli user agent."""
    found = AGENT.fullmatch(text.strip())
    if found is None:
        return None
    parts = found["platform"].lower().split("-")
    family = parts[0] if parts[0] in OS_FAMILIES else None
    architecture = next((part for part in parts if part in ARCHITECTURES), None)
    platform = "-".join(part for part in (family, architecture) if part)
    products = [word for word in (found["products"] or "").split() if PRODUCT.fullmatch(word)]
    pieces = [f"wakatime/{found['cli']}", f"({platform})" if platform else "", *products]
    return " ".join(piece for piece in pieces if piece)
