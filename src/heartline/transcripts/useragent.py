"""The user agent wakatime-cli gives a Claude heartbeat, and the model token inside it (T030a).

Ports of `aiModelUserAgentToken`, `userAgentWithPrependedAgent`, `Claude.userAgent` and the
`normalizePluginVersions` and `UserAgent` of pkg/heartbeat (wakatime-cli v2.28.4, vendor-src/), and
of the plugin's `--plugin` string (claude-code-wakatime v4.1.0, `src/index.ts`, `getClaudeVersion`
in `src/utils.ts`). Hackatime derives `editor`, `operating_system` and `ai_model` from the result
(`heartline.ingest.useragent`), so the model token is what `ai_model` holds: `claude-opus-4-5`
becomes `opus/4-5`.

An IDE session (`Predicted.ide_session`) goes through `aiUserAgentWithModelAndEditor`, which also
reads the user agents of human heartbeats on the same file and `userAgentWithAgentProduct`, which
was not read. In `--sync-ai-activity` mode there are no human heartbeats, and the plugin string
already starts with the `claude-code` product, so this module gives an IDE session the same string
and says so here. That is an assumption.
"""

import re
from collections.abc import Iterable

from heartline.transcripts.counting import go_fields, go_strip
from heartline.transcripts.lines import LogLine

PLUGIN_VERSION = "4.1.0"  # claude-code-wakatime, as vendored (vendor-src/README.md)
WAKATIME_CLI_VERSION = "2.28.4"  # wakatime-cli, as vendored: the version the rules were read from
FIRST_LINES = 20  # `getClaudeVersion` looks at the first 20 lines of the transcript
CLAUDE_CODE = "claude-code"
DIGITS = "0123456789"


def first_claude_version(lines: Iterable[LogLine]) -> str:
    """`getClaudeVersion`: the first `version` among the first 20 lines of the transcript, counting
    empty and malformed lines, or "" when there is none."""
    for line in lines:
        if line.line_number > FIRST_LINES:
            break
        if line.version:
            return line.version
    return ""


def plugin_string(claude_version: str, plugin_version: str = PLUGIN_VERSION) -> str:
    """The `--plugin` argument the hook passes: `claude-code/<claude version>
    claude-code-wakatime/<plugin version>`, with an empty version left empty."""
    return f"{CLAUDE_CODE}/{claude_version} claude-code-wakatime/{plugin_version}"


def model_token(model: str, effort: str) -> str:
    """`aiModelUserAgentToken`: the model name as a `product/version` token, or "" when it has no
    digit to split at.

    Spaces become dashes and the effort is added as `-<effort>` unless the name ends with it. A
    name that already reads `product/version` with a digit first in the version is kept. Otherwise
    the name is split into parts at dashes and underscores and cut at the first digit: at the start
    of a part the product is the part before it and the version is the rest joined with dashes
    (`claude-opus-4-5` gives `opus/4-5`), and inside a part the product is the letters before the
    digit (`gpt4` gives `gpt/4`, and a bare `v` takes the part before it).
    """
    name = "-".join(go_fields(go_strip(model))).strip("/")
    if not name:
        return ""
    level = "-".join(go_fields(go_strip(effort))).strip("-_/.")
    if level and not name.lower().endswith("-" + level.lower()):
        name += "-" + level
    kept = _already_product_and_version(name)
    if kept:
        return kept
    if "/" in name:
        name = name[name.rindex("/") + 1 :].strip("-_.")
    return _cut_at_first_digit([part for part in re.split("[-_]+", name) if part])


def _already_product_and_version(name: str) -> str:
    product, slash, version = name.partition("/")
    return name if slash and product and version and version[0] in DIGITS else ""


def _cut_at_first_digit(parts: list[str]) -> str:
    for i, part in enumerate(parts):
        at = next((j for j, char in enumerate(part) if char in DIGITS), None)
        if at is None:
            continue
        if at == 0:
            return "" if i == 0 else f"{parts[i - 1]}/{'-'.join(parts[i:])}"
        product = parts[i - 1] if part[:at].lower() == "v" and i > 0 else part[:at]
        return f"{product}/{'-'.join([part[at:], *parts[i + 1 :]])}"
    return ""


def prepend_agent(user_agent: str, agent: str) -> str:
    """`userAgentWithPrependedAgent` for a user agent with no `wakatime/` header: `agent` first and
    every other field after it, unless a field is the agent in another case."""
    if not agent:
        return user_agent
    others = [field for field in go_fields(user_agent) if field.lower() != agent.lower()]
    return go_strip(" ".join([agent, *others]))


def claude_user_agent(model: str, effort: str, claude_version: str, plugin: str) -> str:
    """`Claude.userAgent`: the plugin string with the model token in front of it when the plugin's
    first product is `claude-code`, which is the case for the hook's own string. With no plugin the
    model token and `claude-code/<version>` (`unknown` for none)."""
    token = model_token(model, effort)
    cli = f"{CLAUDE_CODE}/{go_strip(claude_version) or 'unknown'}"
    first = go_fields(plugin)[0].lower() if go_fields(plugin) else ""
    if first.partition("/")[0] == CLAUDE_CODE:
        return prepend_agent(plugin, token)
    return go_strip(f"{token} {cli}")


def normalize_plugin_versions(plugin: str) -> str:
    """`normalizePluginVersions`: a product with no version (`claude-code/`) gets `unknown`."""
    fields = go_fields(plugin)
    if not any(field.endswith("/") for field in fields):
        return go_strip(plugin)
    return " ".join(field + "unknown" if field.endswith("/") else field for field in fields)


def render_user_agent(
    plugin_user_agent: str,
    *,
    cli_version: str,
    os_name: str,
    core: str = "unknown",
    platform: str = "unknown",
    go_version: str = "go1",
) -> str:
    """`heartbeat.UserAgent`: what wakatime-cli sends, `wakatime/<version> (<os>-<core>-<platform>)
    <go version> <plugin user agent>`. The machine's own pieces are not in a transcript, so the
    caller says them (a runs.jsonl has the CLI version). An empty plugin is `Unknown/0`."""
    plugin = normalize_plugin_versions(plugin_user_agent or "Unknown/0")
    pieces = (cli_version, os_name, core, platform, go_version, plugin)
    version, system, core_, platform_, go_, products = (go_strip(piece) for piece in pieces)
    return f"wakatime/{version} ({system}-{core_}-{platform_}) {go_} {products}"
