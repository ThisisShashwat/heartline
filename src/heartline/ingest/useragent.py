"""Editor, operating system and AI model from a user agent: a port of Hackatime's parser.

Ported from `WakatimeUserAgentParser` in app/services/wakatime_user_agent_parser.rb of
github.com/hackclub/hackatime at commit 64955ee0023d0b95538f6d305b00cd0cd9188874 (vendored in
vendor-src/hackatime/). Copyright (c) 2026 Hack Club, MIT License.

The upstream file says its branches "are based on observed production formats and backed by
regression tests", which are not vendored, so this port is checked by hand-traced cases and not by
upstream's own. Function names follow the Ruby ones with the `?` and `!` dropped. Three Ruby
habits are kept on purpose: `""` is truthy there (so the tests below are `is not None`), `.index`
can return 0 (same), and `extract_ai_model` removes the model token from the list it is given.

Known differences from Ruby's regular expressions, none of which matters for the ASCII user agents
real tools send: `\\s`, `\\w`, `\\d` and `/i` are ASCII only here, where Ruby's `/i` also folds a
few non-ASCII letters (the Kelvin sign matches `k`).
"""

import re
from dataclasses import dataclass
from functools import lru_cache

FAILED = "failed to parse user agent string"

MIDDLEWARES = frozenset(
    {
        "exec-wakatime",
        "mcp-wakatime",
        "vscode-hackatime-tracker",
        "waka-relay",
        "wakatime-ls",
        "wakatime-cli",
    }
)
CONNECTORS = frozenset({"in", "x"})
OS_PRODUCTS = frozenset({"linux", "windows", "macos", "darwin", "win", "mac", "wsl"})
GENERIC_HOST_PLUGIN_BASES = frozenset({"macos", "windows"})
BROWSER_PLUGIN_BASES = frozenset({"browser", "chrome", "edge", "firefox", "opera", "safari"})
PLUGIN_EDITOR_ALIASES = {
    "oh-my-pi-wakatime": "pi",
    "python-wakatime": "pycharm",
    "wakatime-zsh-plugin": "zsh",
}
SHARED_PLUGIN_EDITOR_PRODUCTS = {
    "codex": ("codex-desktop", "t3code_desktop"),
    "terminal": ("fish", "zsh"),
    "vim": ("neovim",),
    "vscode": [
        "antigravity",
        "antigravityide",
        "arduino",
        "azdata",
        "code-oss",
        "code-server",
        "codeoss",
        "cursor",
        "cursornightly",
        "devin",
        "kiro",
        "onivim",
        "positron",
        "qoder",
        "sqlops",
        "trae",
        "traecn",
        "vscodium",
        "windsurf",
    ],
}
PRODUCT_ALIASES = {
    "code - oss": "code-oss",
    "codex desktop": "codex-desktop",
    "cyteon": "blender",
    "hackatime-zed-unknown": "zed",
    "hubai nitro": "hubai-nitro",
    "ik11235": "fish",
    "intellij idea": "intellijidea",
    "kdevelop-wakatime-plugin1.0.0": "kdevelop",
    "python + streamlit-wakatime": "streamlit-wakatime",
    "python + streamlit": "streamlit",
    "visual studio code - insiders": "vscode",
    "visual studio code": "vscode",
    "visualstudiocode": "vscode",
    "vs code": "vscode",
    "zedpreview": "zed",
}
CONTINUE_HOST_ALIASES = {
    "visual studio code - insiders": "vscode",
    "visual studio code": "vscode",
    "visualstudiocode": "vscode",
    "vs code": "vscode",
    "vscodium": "vscodium",
    "intellij idea": "intellijidea",
    "code - oss": "code-oss",
}
AI_AGENT_PRODUCT_VARIANTS = {"claude": ("claude-code", "claudecode")}
AI_PRODUCT_ALIASES = {
    "factory droid": "droid",
    "githubcopilot": "github-copilot",
    "oh my pi": "pi",
    "qwen code": "qwen-code",
    "roo code": "roo-code",
    "visual studio code - insiders": "vscode",
    "visual studio code": "vscode",
}
AI_AGENT_PRODUCTS = frozenset(
    [
        "amp",
        "antigravity",
        "antigravity-cli",
        "antigravity-desktop",
        "antigravity-ide",
        "claude",
        "claude-code",
        "claudecode",
        "cline",
        "codex",
        "codex-cli",
        "continue",
        "cody",
        "copilot",
        "cursor",
        "gemini",
        "github-copilot",
        "github-copilot-cli",
        "goose",
        "kiro",
        "opencode",
        "opencode-cli",
        "opencode-desktop",
        "pi",
        "qoder",
        "qwen-code",
        "qwen-code-cli",
        "roo-code",
        "windsurf",
    ]
)
AI_MODEL_PRODUCTS_WITH_EDITOR_NAME_COLLISIONS = frozenset({"claude", "codex", "gemini"})
BARE_EDITOR_PRODUCTS = frozenset(
    [
        "audit",
        "bearnard",
        "chrome-extension",
        "codex",
        "codex-agent",
        "codex-cli",
        "codex_agent",
        "codexagent",
        "custom-bash-sync",
        "customclient",
        "figma-desktop",
        "fusion360-hackatime-custom",
        "git",
        "rblx",
        "strudel",
        "strudel-extension",
        "synthetic-audio",
        "test-agent",
        "ue4",
        "unrealengine",
        "vscode",
    ]
)
STANDALONE_AI_MODEL_PRODUCTS = frozenset(
    {"claude-code-opus4.8", "composer", "glm", "hermes", "nemotron"}
)

ASCII_SPACE = " \t\n\v\f\r"  # what Ruby's `String#split` and `strip` treat as white space
FLAGS = re.IGNORECASE | re.ASCII


@dataclass(frozen=True)
class ParsedAgent:
    """What the parser found. `err` is set when it could not tell the editor."""

    os: str
    editor: str
    ai_model: str | None = None
    err: str | None = None


def search(pattern: str, text: str, flags: int = FLAGS) -> re.Match | None:
    """Ruby's `text.match(/pattern/i)`: an unanchored search."""
    return re.search(pattern, text, flags)


def blank(text: str | None) -> bool:
    """Rails' `blank?` for a string or nil."""
    return text is None or not text.strip()


def words(text: str) -> list[str]:
    """Ruby's `String#split` with no argument: runs of non-white-space, ASCII white space only."""
    return re.findall(rf"[^{ASCII_SPACE}]+", text)


def is_ai_category(category: object) -> bool:
    return isinstance(category, str) and category.casefold() == "ai coding"


def product_of(token: str | None) -> str:
    """The part of a `product/version` token before the first slash."""
    return (token or "").split("/", 1)[0]


def version_of(token: str | None) -> str | None:
    """The part after the first slash, or None when there is no slash."""
    _, slash, version = (token or "").partition("/")
    return version if slash else None


# --- Product chains ------------------------------------------------------------------------------


def alias_pattern(alias: str) -> str:
    """The alias as a regex: each word escaped, any white space between them."""
    return r"\s+".join(re.escape(word) for word in words(alias))


def normalize_aliases(chain: str, aliases: dict[str, str]) -> str:
    """Replace each alias, longest first, where it is a whole word followed by `/`, space or end."""
    for alias, canonical in sorted(aliases.items(), key=lambda pair: -len(pair[0])):
        pattern = rf"(?<!\S){alias_pattern(alias)}(?=/|\s|\Z)"
        chain = re.sub(pattern, lambda _, canonical=canonical: canonical, chain, flags=FLAGS)
    return chain


def normalize_continue_host(chain: str) -> str:
    """`Continue/1.0 Visual Studio Code 1.9/` and `Continue VS Code/` become the host's name."""
    for host, canonical in sorted(CONTINUE_HOST_ALIASES.items(), key=lambda pair: -len(pair[0])):
        host_pattern = alias_pattern(host)
        for pattern in (
            rf"(?<!\S)Continue/.*?\s+{host_pattern}(?:\s+\d[\w.-]*)?(?=/)",
            rf"(?<!\S)Continue\s+{host_pattern}(?:\s+\d[\w.-]*)?(?=/)",
        ):
            chain = re.sub(pattern, lambda _, canonical=canonical: canonical, chain, flags=FLAGS)
    return chain


def user_agent_products(product_chain: str | None, category: object = None) -> list[str]:
    """The ordered `product/version` tokens after the platform, with aliases made canonical."""
    chain = (product_chain or "").strip(ASCII_SPACE)
    chain = chain.removeprefix('\\"').removeprefix('"').removesuffix("\\")
    chain = normalize_continue_host(chain)
    chain = normalize_aliases(chain, PRODUCT_ALIASES)
    if is_ai_category(category):
        chain = normalize_aliases(chain, AI_PRODUCT_ALIASES)
    return [token.removeprefix('\\"').removesuffix("\\") for token in words(chain)]


# --- Kinds of token ------------------------------------------------------------------------------


def runtime_product(token: str | None) -> bool:
    """`node/18`, `python/3.12`, or a bare `go1.22`, `java17`, `node`, `python3`."""
    token = token or ""
    if search(r"\Anode/v?\d", token) or search(r"\Apython/v?\d{1,2}(?:\.|\Z)", token):
        return True
    return "/" not in token and bool(search(r"\A(?:go|java|node|python)(?:\d|\Z)", token))


def meaningful_product(token: str | None) -> bool:
    """A token that can name an editor: not blank, middleware, a connector, a runtime or `(...)`."""
    product = product_of(token)
    return (
        not blank(product)
        and not product.startswith("(")
        and product.lower() != "wakatime"
        and product.lower() not in MIDDLEWARES
        and product.lower() not in CONNECTORS
        and not runtime_product(token)
    )


def plugin_product(token: str | None) -> bool:
    """A plugin: a known alias, `wakatime.nvim`, or a name ending `-wakatime` or `-hackatime`."""
    product = product_of(token)
    return (
        product.lower() in PLUGIN_EDITOR_ALIASES
        or product.casefold() == "wakatime.nvim"
        or bool(search(r"[-_](?:waka|hacka)time\Z", product))
    )


def plugin_base(token: str | None) -> str:
    """The editor a plugin belongs to: its alias, `neovim` for `wakatime.nvim`, or its name cut."""
    product = product_of(token)
    aliased = PLUGIN_EDITOR_ALIASES.get(product.lower())
    if aliased is not None:
        return aliased
    if product.casefold() == "wakatime.nvim":
        return "neovim"
    return re.sub(r"[-_](?:waka|hacka)time\Z", "", product, count=1, flags=FLAGS).lower()


def plugin_matches_product(plugin: str | None, product: str) -> bool:
    base = plugin_base(plugin)
    variants = AI_AGENT_PRODUCT_VARIANTS.get(product, ())
    return (
        base == product
        or product in SHARED_PLUGIN_EDITOR_PRODUCTS.get(base, ())
        or base in variants
    )


def generic_host_plugin(plugin: str | None) -> bool:
    return plugin_base(plugin) in GENERIC_HOST_PLUGIN_BASES


def decorator_product(product: str) -> bool:
    """`mozilla`, `web`, a bare version such as `1.2` or `v3-4a`, or a single `+ _ . \\ -`."""
    return product in ("mozilla", "web") or bool(
        search(r"\A(?:v?\d+(?:[._-]\d+)*[a-z]?|[+_.\\-])\Z", product)
    )


def later_editor_evidence(tokens: list[str]) -> bool:
    return any(meaningful_product(token) or plugin_product(token) for token in tokens)


def normalize_editor(editor: str) -> str:
    """One name for the editors that go by several."""
    if editor in ("claude", "claudecode"):
        return "claude-code"
    if editor == "godotengine" or search(r"\Agodot\d+(?:[._-]\d+)+\Z", editor, re.ASCII):
        return "godot"
    if editor == "github-copilot-cli":
        return "copilot-cli"
    if editor in ("idea", "intellijideacommunityedition", "intellijideaultimateedition"):
        return "intellijidea"
    if search(r"\Akicadeda\d+(?:[._-]\d+)+\Z", editor, re.ASCII):
        return "kicad"
    renames = {
        "ktexteditor": "kate",
        "robloxstudio": "roblox-studio",
        "visual studio code": "vscode",
        "vs-code": "vscode",
        "vs_code": "vscode",
        "vscode-insiders": "vscode",
    }
    return renames.get(editor, editor)


# --- AI model ------------------------------------------------------------------------------------


def semantic_version(version: str) -> bool:
    return bool(search(r"\Av?\d+(?:\.\d+){1,3}(?:[-+][\w.-]+)?\Z", version))


def concatenated_client_version(version: str) -> bool:
    """`1.2.3Foo/local`: a client version with its build tag and a `/local` or `/unknown`."""
    return bool(search(r"\Av?\d+(?:\.\d+){1,3}[A-Z][\w.-]*/(?:local|unknown)\Z", version, re.ASCII))


def likely_ai_model_product(token: str) -> bool:
    """A product whose name starts like a model: gpt, opus, sonnet, o1, claude-..."""
    pattern = (
        r"\A(?:composer|deepseek|glm|gpt|nemotron|o[1-9](?:\Z|[-_.])|opus|sonnet|haiku"
        r"|gemini(?:\Z|[-_.])|claude(?:\Z|[-_.]))"
    )
    return bool(search(pattern, product_of(token).lower(), re.ASCII))


def ai_agent_product(token: str) -> bool:
    return product_of(token).lower() in AI_AGENT_PRODUCTS


def client_version_product(token: str) -> bool:
    """The standalone client of Claude (2.1.x), Codex (0.x) or Gemini (1.x), not a model."""
    version = version_of(token) or ""
    patterns = {"claude": r"\A2\.1(?:\.|\Z)", "codex": r"\A0\.", "gemini": r"\A1\."}
    pattern = patterns.get(product_of(token).lower())
    return pattern is not None and bool(search(pattern, version))


def matching_later_ai_agent_version(first: str, later: list[str]) -> bool:
    """The first token is a client like `claude/2.1.3`, and a later one repeats its version."""
    first_version = version_of(first)
    if blank(product_of(first)) or blank(first_version):
        return False
    variants = AI_AGENT_PRODUCT_VARIANTS.get(product_of(first).lower(), ())
    return any(
        product_of(token).lower() in variants and version_of(token) == first_version
        for token in later
    )


def editor_first_product_chain(products: list[str]) -> bool:
    """The chain starts with the editor, as in `cursor vscode-wakatime` (not with a model)."""
    if len(products) < 2:
        return False
    first, second = products[0], products[1]
    if plugin_product(second):
        if plugin_product(first):
            return False
        if generic_host_plugin(second):
            return True
        return plugin_matches_product(second, product_of(first).lower())
    if len(products) < 3:
        return False
    if "/" in second or not ai_agent_product(second):
        return False
    plugin = next((token for token in products[2:] if plugin_product(token)), None)
    return plugin is not None and (
        len(products) == 3 or plugin_matches_product(plugin, product_of(first).lower())
    )


def model_first_product_chain(products: list[str]) -> bool:
    """Whether the chain starts with a model token, as the AI transcript parser writes it."""
    meaningful = [token for token in products if meaningful_product(token)]
    if len(meaningful) < 2:
        return False
    first_token, second_token = meaningful[0], meaningful[1]
    first_original = product_of(first_token)
    first = first_original.lower()
    second = product_of(second_token).lower()
    generic_host_after_model = (
        plugin_product(second_token)
        and generic_host_plugin(second_token)
        and likely_ai_model_product(first_token)
    )
    if editor_first_product_chain(meaningful) and not generic_host_after_model:
        return False
    # Plugin products identify editors. They are never model tokens.
    if plugin_product(first_token):
        return False
    # A duplicated user agent: the standalone client, then its own agent product at that version.
    if matching_later_ai_agent_version(first_token, meaningful[1:]):
        return False
    if client_version_product(first_token):
        return False
    # A normal editor chain ends with its own plugin, unless a distinct agent product comes first.
    matching_plugin = next(
        (
            index
            for index, token in enumerate(meaningful)
            if plugin_product(token) and plugin_matches_product(token, first)
        ),
        None,
    )
    if matching_plugin is not None:
        variants = AI_AGENT_PRODUCT_VARIANTS.get(first, ())
        distinct_agent = next(
            (
                index
                for index in range(1, len(meaningful))
                if product_of(meaningful[index]).lower() in variants
            ),
            None,
        )
        if distinct_agent is None or distinct_agent >= matching_plugin:
            return False
    # Claude, Codex and Gemini are model families and standalone clients: lowercase means model.
    if (
        first in AI_MODEL_PRODUCTS_WITH_EDITOR_NAME_COLLISIONS
        and first_original == first
        and not blank(second)
    ):
        return True
    # AI parsers prepend their own product even when a transcript has no model.
    if first in AI_AGENT_PRODUCTS:
        return False
    # A two-product `editor vscode-wakatime` chain is normal for VS Code forks.
    if len(meaningful) == 2 and plugin_product(second_token):
        plugin_version = version_of(second_token)
        return not plugin_matches_product(second_token, first) and (
            (plugin_version or "").casefold() == "unknown" or likely_ai_model_product(first_token)
        )
    return True


def standalone_model_product_chain(products: list[str]) -> bool:
    meaningful = [token for token in products if meaningful_product(token)]
    return (
        len(meaningful) == 1 and product_of(meaningful[0]).lower() in STANDALONE_AI_MODEL_PRODUCTS
    )


def embedded_ai_model(products: list[str]) -> str | None:
    """A model carried as the version of `copilot` or `gemini`, as in `gemini/gemini-2.5-pro`."""
    token = next((token for token in products if meaningful_product(token)), None)
    version = version_of(token)
    if blank(version) or version.lower() in ("local", "unknown"):
        return None
    product = product_of(token).lower()
    if product == "copilot":
        return (
            None if semantic_version(version) or concatenated_client_version(version) else version
        )
    if product == "gemini":
        names_a_model = search(r"gemini|gemma|flash|pro|openai-compatible|\$\$", version)
        return version if names_a_model or not semantic_version(version) else None
    return None


def extract_ai_model(products: list[str], category: object) -> str | None:
    """The AI model of an `ai coding` heartbeat, removed from `products` if it is a token there."""
    if not is_ai_category(category):
        return None
    if model_first_product_chain(products) or standalone_model_product_chain(products):
        index = next((i for i, token in enumerate(products) if meaningful_product(token)), None)
        return None if index is None else products.pop(index)
    return embedded_ai_model(products)


# --- Editor --------------------------------------------------------------------------------------


def editor_from_legacy_plugin_chain(products: list[str]) -> str | None:
    """`python/3.8 ... python-wakatime/x`: the old plugin, whose editor is in its name."""
    if product_of(products[0] if products else None).casefold() != "python":
        return None
    plugin = next((t for t in products if product_of(t).casefold() == "python-wakatime"), None)
    return None if plugin is None else normalize_editor(plugin_base(plugin))


def editor_from_matching_product_and_plugin(products: list[str]) -> str | None:
    """Walking back from the last plugin, the nearest earlier product that plugin belongs to."""
    for plugin_index in reversed(range(len(products))):
        plugin = products[plugin_index]
        if not plugin_product(plugin):
            continue
        matching = next(
            (
                token
                for token in reversed(products[:plugin_index])
                if meaningful_product(token)
                and plugin_matches_product(plugin, product_of(token).lower())
            ),
            None,
        )
        if matching is not None:
            return normalize_editor(product_of(matching).lower())
    return None


def first_editor_token(products: list[str]) -> str:
    """The first token that is neither plumbing nor a decorator with real evidence after it."""
    for index, token in enumerate(products):
        product = product_of(token)
        if blank(product) or product.startswith("("):
            continue
        lowered = product.lower()
        if lowered == "wakatime" or lowered in MIDDLEWARES or lowered in CONNECTORS:
            continue
        if runtime_product(token):
            continue
        if decorator_product(lowered) and later_editor_evidence(products[index + 1 :]):
            continue
        if plugin_product(product):
            candidate = plugin_base(product)
            if candidate in OS_PRODUCTS:
                continue
            return normalize_editor(candidate)
        return normalize_editor(lowered)
    return ""


def extract_editor(products: list[str]) -> str:
    """The editor a chain of products names, or "" when none does."""
    meaningful = [token for token in products if meaningful_product(token)]
    legacy = editor_from_legacy_plugin_chain(meaningful)
    if legacy is not None:
        return legacy
    if meaningful and not blank(meaningful[0]) and plugin_product(meaningful[0]):
        specific = editor_from_matching_product_and_plugin(meaningful[1:])
        if not blank(specific):
            return specific
    if editor_first_product_chain(meaningful):
        first = product_of(meaningful[0]).lower()
        if plugin_product(meaningful[1]):
            plugin_editor = plugin_base(meaningful[1])
            if plugin_editor in AI_AGENT_PRODUCT_VARIANTS.get(first, ()):
                return normalize_editor(plugin_editor)
        return normalize_editor(first)
    return first_editor_token(products)


# --- Operating system ----------------------------------------------------------------------------


def direct_user_agent_os(user_agent: str) -> str:
    """The OS a user agent names in passing, by the first of these that appears."""
    tests = (
        (r"wsl2?", "wsl"),
        (r"\bandroid\b", "android"),
        (r"\bcros(?:\b|[_-])|chrome\s*os", "chromeos"),
        (r"windows|win_", "windows"),
        (r"macintosh|mac[_ -]?os|darwin", "macos"),
        (r"linux", "linux"),
    )
    return next((os for pattern, os in tests if search(pattern, user_agent)), "")


def normalize_os(platform: str, user_agent: str) -> str:
    """The OS of the parenthesised platform of a wakatime-cli user agent."""
    if search(r"-wsl2-", user_agent):
        return "wsl"
    tests = (
        (r"android", "android"),
        (r"\Achrome\s+os\Z", "chromeos"),
        (r"\Awin(?:11-wakatime|32)\Z", "windows"),
        (r"\A(?:darwin|macintosh)(?:;|\Z)", "macos"),
        (r"\A(?:iphone|ipad)\Z", "ios"),
    )
    for pattern, os in tests:
        if search(pattern, platform):
            return os
    # `$` is Ruby's end of line, so it also matches before a newline: MULTILINE here.
    no_os = (
        r"\A(?:blender(?:-|$)|c# client\Z|none(?:-|$)|os_name\Z|python client\Z|termux-wakatime\Z"
        r"|vs\s?code(?:/|,|$)|web\Z|webstorm\Z)"
    )
    if search(no_os, platform, FLAGS | re.MULTILINE):
        return ""
    candidate = re.split(r"[\s)_-]", platform.removeprefix("("), flags=re.ASCII)[0].lower()
    if candidate in ("win", "windows"):
        return "windows"
    if candidate in ("darwin", "mac", "macos"):
        return "macos"
    return candidate


def direct_os_product(token: str) -> bool:
    return bool(search(r"\A(?:windows|win|linux|darwin|macos|mac)(?:[/_-].*)?\Z", token))


def editor_from_platform(platform: str) -> str | None:
    """The few editors that write themselves where the platform goes, such as `vscode`."""
    if search(r"\Avs\s?code(?:/|,|\Z)", platform):
        return "vscode"
    if search(r"\Atermux-wakatime\Z", platform):
        return "termux"
    if search(r"\Awebstorm\Z", platform):
        return "webstorm"
    return None


# --- The other formats ---------------------------------------------------------------------------


def legacy_onshape(user_agent: str) -> ParsedAgent | None:
    pattern = r"\Aonshape-wakatime-plugin_(?:chrome|firefox|microsoft\s+edge|opera)/"
    if not search(pattern, user_agent):
        return None
    return ParsedAgent(direct_user_agent_os(user_agent), "onshape")


def legacy_os_editor(user_agent: str) -> ParsedAgent | None:
    """`linux/vscode ...`: the OS first, then the editor."""
    found = search(r"\A(?P<os>windows|linux|darwin|macos|mac)/(?P<remainder>.+)\Z", user_agent)
    if not found:
        return None
    cut = r"\s+\(|\s+(?=(?:windows|linux|darwin|macos|mac|python)/)"
    editor = re.split(cut, found["remainder"], maxsplit=1, flags=FLAGS)[0]
    if blank(editor):
        return None
    return ParsedAgent(normalize_os(found["os"], user_agent), normalize_editor(editor.lower()))


def legacy_version_editor(user_agent: str) -> ParsedAgent | None:
    """`1.2.3/editor`."""
    found = search(r"\Av?\d+(?:\.\d+)+/(?P<editor>[a-z][\w.-]+)\Z", user_agent)
    return found and ParsedAgent("", normalize_editor(found["editor"].lower()))


def legacy_wakatime_editor(user_agent: str) -> ParsedAgent | None:
    """`wakatime/editor`, unless that is `unset` or a version."""
    found = search(r"\Awakatime/(?P<editor>[a-z][\w.-]+)\Z", user_agent)
    if not found:
        return None
    editor = found["editor"].lower()
    if editor == "unset" or search(r"\Av?\d", editor):
        return None
    return ParsedAgent("", normalize_editor(editor))


def legacy_platform_product(user_agent: str) -> ParsedAgent | None:
    """`editor/1.0 (Linux ...)`: an editor, then a parenthesised platform."""
    pattern = r"\A(?P<editor>[a-z][\w.-]*)(?:/\S+)?\s+\((?P<platform>[^)]+)\)(?:\s+.*)?\Z"
    found = search(pattern, user_agent)
    if not found or decorator_product(found["editor"].lower()):
        return None
    os = direct_user_agent_os(found["platform"])
    if blank(os):
        return None
    return ParsedAgent(os, normalize_editor(found["editor"].lower()))


def browser_of(user_agent: str) -> str | None:
    tests = (
        (r"\b(?:edg|edga|edge)/", "edge"),
        (r"\b(?:opr|opera)/", "opera"),
        (r"\bfirefox/", "firefox"),
        (r"\b(?:chrome|chromium)/", "chrome"),
        (r"\Ahbuilder x/", "hbuilder-x"),
        (r"\bsafari/", "safari"),
    )
    return next((name for pattern, name in tests if search(pattern, user_agent)), None)


def browser_os(user_agent: str) -> str:
    tests = (
        (r"android", "android"),
        (r"windows|win_", "windows"),
        (r"mac(?:intosh|os|_| )|darwin", "macos"),
        (r"\bcros(?:\b|[_-])|chrome\s*os", "chromeos"),
        (r"linux", "linux"),
    )
    return next((os for pattern, os in tests if search(pattern, user_agent)), "")


def editor_from_browser_plugin_chain(products: list[str]) -> str | None:
    """A browser extension's own editor, from the last plugin that is not the browser's."""
    for index in reversed(range(len(products))):
        plugin = products[index]
        if not plugin_product(plugin) or product_of(plugin).lower() in MIDDLEWARES:
            continue
        base = plugin_base(plugin)
        if base in GENERIC_HOST_PLUGIN_BASES or base in BROWSER_PLUGIN_BASES:
            continue
        matching = next(
            (
                token
                for token in reversed(products[:index])
                if meaningful_product(token)
                and plugin_matches_product(plugin, product_of(token).lower())
            ),
            None,
        )
        if matching is not None:
            return normalize_editor(product_of(matching).lower())
        return normalize_editor(base)
    return None


def without_parentheses(user_agent: str) -> str:
    return re.sub(r"\([^)]*\)", " ", user_agent)


def parse_browser_or_legacy(user_agent: str, category: object) -> ParsedAgent:
    """Everything that is not `wakatime/<version> (<platform>) ...`."""
    for legacy in (
        legacy_onshape,
        legacy_os_editor,
        legacy_version_editor,
        legacy_wakatime_editor,
    ):
        found = legacy(user_agent)
        if found:
            return found
    browser = browser_of(user_agent)
    if browser:
        products = user_agent_products(without_parentheses(user_agent), category)
        editor = editor_from_browser_plugin_chain(products)
        return ParsedAgent(browser_os(user_agent), browser if editor is None else editor)
    found = legacy_platform_product(user_agent)
    if found:
        return found
    return parse_product_chain(user_agent, category)


def parse_product_chain(user_agent: str, category: object) -> ParsedAgent:
    """A user agent that is only products, perhaps with parenthesised noise."""
    os = direct_user_agent_os(user_agent)
    products = [
        token
        for token in user_agent_products(without_parentheses(user_agent), category)
        if not direct_os_product(token)
    ]
    meaningful = [token for token in products if meaningful_product(token)]
    has_parseable_product = any("/" in token or plugin_product(token) for token in products)
    has_bare_editor = (
        len(meaningful) == 1 and product_of(meaningful[0]).lower() in BARE_EDITOR_PRODUCTS
    )
    if not (has_parseable_product or has_bare_editor):
        return ParsedAgent(os, "", None, FAILED)
    ai_model = extract_ai_model(products, category)
    # An editor name with spaces before its plugin product cannot be split reliably, so the plugin
    # suffix gives the editor.
    malformed_leading_product = (
        not is_ai_category(category)
        and len(meaningful) > 1
        and not blank(products[0] if products else None)
        and "/" not in products[0]
        and not plugin_product(products[0])
    )
    if len(products) == 1 and product_of(products[0]).lower() in MIDDLEWARES:
        editor = normalize_editor(product_of(products[0]).lower())
    elif malformed_leading_product:
        plugin = next((token for token in products if plugin_product(token)), None)
        editor = normalize_editor("" if plugin is None else plugin_base(plugin))
    else:
        editor = extract_editor(products)
    if not blank(editor):
        return ParsedAgent(os, editor, ai_model)
    return ParsedAgent(os, "", None, FAILED)


# --- Entry point ---------------------------------------------------------------------------------


def derived_columns(user_agent: object, category: object) -> dict[str, str | None]:
    """The `editor`, `operating_system` and `ai_model` columns a source row's user agent gives.

    For a source that carries only `user_agent`, as wakatime-cli does. Nothing is derived when the
    user agent is missing, is not text, or does not parse (`err` set): upstream's caller is not
    vendored, so how it uses a partial result such as an OS without an editor is not known, and a
    NULL is never wrong (architecture.md section 3, rule 1). NUL bytes are dropped first, as the
    model drops them from the stored values.
    """
    if not isinstance(user_agent, str):
        return {}
    category = category.replace("\0", "") if isinstance(category, str) else category
    parsed = parse(user_agent.replace("\0", ""), category)
    if parsed.err:
        return {}
    return {
        "editor": parsed.editor or None,
        "operating_system": parsed.os or None,
        "ai_model": parsed.ai_model,
    }


WAKATIME_AGENT = r"\Awakatime/\S*\s+\(([^)]+)\)(?:\s+(.*))?\Z"


def parse(user_agent: str | None, category: object = None) -> ParsedAgent:
    """The OS, editor and (for the `ai coding` category) AI model a user agent names.

    `err` is set when the editor could not be told. Like upstream, an unexpected failure inside the
    parser is reported as a failed parse and never raised.

    A file has a few dozen distinct user agents and millions of rows, and parsing one takes about
    0.7 ms, so a result is kept for the last `PARSE_CACHE` pairs of user agent and category (T076:
    1 million rows took 6 minutes, 90 percent of it here). A category that is not text is not a
    key, because it may not be hashable, and is parsed each time.
    """
    if blank(user_agent):
        return ParsedAgent("", "", None, FAILED)
    if category is None or isinstance(category, str):
        return _parse_kept(user_agent, category)
    return _parse_guarded(user_agent, category)


def _parse_guarded(user_agent: str, category: object) -> ParsedAgent:
    try:
        return parse_unguarded(user_agent, category)
    except Exception:  # upstream's `rescue => e`
        return ParsedAgent("", "", None, FAILED)


PARSE_CACHE = 4096
_parse_kept = lru_cache(maxsize=PARSE_CACHE)(_parse_guarded)


def parse_unguarded(user_agent: str, category: object) -> ParsedAgent:
    """`parse` without the safety net, so a test can see an unexpected failure."""
    found = search(WAKATIME_AGENT, user_agent)
    if not found:
        return parse_browser_or_legacy(user_agent, category)
    platform, chain = found[1], found[2]
    products = user_agent_products(chain, category)
    if products and runtime_product(products[0]):
        products.pop(0)
    ai_model = extract_ai_model(products, category)
    platform_editor = editor_from_platform(platform)
    editor = extract_editor(products)
    if platform_editor:
        os = direct_user_agent_os(chain or "")
    else:
        os = normalize_os(platform, user_agent)
    return ParsedAgent(os, editor or platform_editor or "", ai_model)
