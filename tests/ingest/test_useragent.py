"""The user-agent parser, a port of Hackatime's `WakatimeUserAgentParser`.

Every expected value was worked out by hand from the Ruby in
vendor-src/hackatime/app/services/wakatime_user_agent_parser.rb, tracing the branch the input takes.
Upstream's own regression tests are not vendored, so these cases are not copied from them.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.ingest import useragent
from heartline.ingest.useragent import (
    FAILED,
    decorator_product,
    generic_host_plugin,
    meaningful_product,
    normalize_editor,
    parse,
    parse_unguarded,
    plugin_base,
    plugin_matches_product,
    plugin_product,
    runtime_product,
    user_agent_products,
)


@pytest.mark.parametrize(
    ("chain", "tokens"),
    [
        (
            "go1.25.0 vscode/1.100.0 vscode-wakatime/25.0.0",
            ["go1.25.0", "vscode/1.100.0", "vscode-wakatime/25.0.0"],
        ),
        (None, []),
        ("   ", []),
        # A spelled-out editor name is made canonical when it is a whole word.
        ("Visual Studio Code vscode-wakatime/2.0", ["vscode", "vscode-wakatime/2.0"]),
        # The longest alias goes first: "visual studio code - insiders" before "visual studio code".
        ("Visual Studio Code - Insiders/1.9 x/1", ["vscode/1.9", "x/1"]),
        # Not a whole word, so not an alias.
        ("myvs code/1", ["myvs", "code/1"]),
        # A leading `\"` and a trailing backslash come off the chain, and again off each token.
        ('\\"vscode/1 x/2\\', ["vscode/1", "x/2"]),
        # Continue names its host before a slash: the host replaces the whole `Continue/...` part.
        (
            "Continue/1.2.3 VS Code 1.99/continue-hackatime",
            ["vscode/continue-hackatime"],
        ),
        ("Continue VS Code/continue-hackatime", ["vscode/continue-hackatime"]),
    ],
)
def test_user_agent_products(chain, tokens):
    assert user_agent_products(chain) == tokens


def test_ai_aliases_only_apply_to_the_ai_category():
    # "Roo Code" becomes roo-code for `ai coding`, and stays two words otherwise.
    chain = "Roo Code/3.1 roo-code-wakatime/1"
    assert user_agent_products(chain, category="ai coding") == [
        "roo-code/3.1",
        "roo-code-wakatime/1",
    ]
    assert user_agent_products(chain, category="coding") == [
        "Roo",
        "Code/3.1",
        "roo-code-wakatime/1",
    ]
    assert user_agent_products(chain, category="AI Coding")[0] == "roo-code/3.1"


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("node/18.2", True),
        ("node/v20", True),
        ("python/3.12.1", True),
        ("python/3", True),
        ("python/312", False),  # `\d{1,2}` then a dot or the end, and 312 is neither
        ("go1.22.0", True),
        ("java17", True),
        ("node", True),
        ("python3", True),
        ("go", True),
        ("golang", False),
        ("gopher", False),
        ("vscode/1", False),
        (None, False),
    ],
)
def test_runtime_product(token, expected):
    assert runtime_product(token) is expected


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("wakatime/v2", False),
        ("wakatime-cli/1", False),
        ("in", False),
        ("x", False),
        ("(linux)", False),
        ("go1.2", False),
        ("", False),
        ("vscode/1", True),
        ("Cursor/1", True),
    ],
)
def test_meaningful_product(token, expected):
    assert meaningful_product(token) is expected


@pytest.mark.parametrize(
    ("token", "plugin", "base"),
    [
        ("vscode-wakatime/25", True, "vscode"),
        ("Cursor_Hackatime", True, "cursor"),
        ("python-wakatime/1", True, "pycharm"),
        ("wakatime.nvim/1", True, "neovim"),
        ("wakatime-zsh-plugin", True, "zsh"),
        ("oh-my-pi-wakatime/1", True, "pi"),
        ("my_wakatime", True, "my"),
        ("wakatime", False, "wakatime"),
        ("vscode/1", False, "vscode"),
    ],
)
def test_plugins_and_their_editors(token, plugin, base):
    assert plugin_product(token) is plugin
    assert plugin_base(token) == base


@pytest.mark.parametrize(
    ("plugin", "product", "expected"),
    [
        ("cursor-wakatime", "cursor", True),
        ("vscode-wakatime", "cursor", True),  # Cursor is a VS Code fork and shares its plugin
        ("vscode-wakatime", "vim", False),
        ("vim-wakatime", "neovim", True),
        ("claude-code-wakatime", "claude", True),  # `claude-code` is a variant of `claude`
        ("claude-code-wakatime", "codex", False),
    ],
)
def test_a_plugin_matches_its_own_and_shared_products(plugin, product, expected):
    assert plugin_matches_product(plugin, product) is expected


def test_generic_host_plugins():
    assert generic_host_plugin("macos-wakatime")
    assert generic_host_plugin("windows-hackatime")
    assert not generic_host_plugin("vscode-wakatime")


@pytest.mark.parametrize(
    ("product", "expected"),
    [
        ("mozilla", True),
        ("web", True),
        ("5.0", True),
        ("v1.2a", True),
        ("+", True),
        ("\\", True),
        ("-", True),
        ("vscode", False),
        ("1abc", False),
    ],
)
def test_decorator_product(product, expected):
    assert decorator_product(product) is expected


@pytest.mark.parametrize(
    ("editor", "name"),
    [
        ("claude", "claude-code"),
        ("claudecode", "claude-code"),
        ("godotengine", "godot"),
        ("godot4.2", "godot"),
        ("godot4", "godot4"),  # needs a separated number after the first
        ("github-copilot-cli", "copilot-cli"),
        ("idea", "intellijidea"),
        ("kicadeda9.0", "kicad"),
        ("ktexteditor", "kate"),
        ("robloxstudio", "roblox-studio"),
        ("vs_code", "vscode"),
        ("vscode-insiders", "vscode"),
        ("Vim", "Vim"),  # the match is exact, so only a lowercased name is renamed
        ("neovim", "neovim"),
    ],
)
def test_normalize_editor(editor, name):
    assert normalize_editor(editor) == name


CLI = "wakatime/v2.28.4"
AI = "ai coding"


def found(user_agent, category=None):
    """The (os, editor, ai_model, err) of a parse, as a plain tuple."""
    result = parse(user_agent, category)
    return result.os, result.editor, result.ai_model, result.err


@pytest.mark.parametrize(
    ("user_agent", "expected"),
    [
        # VS Code on Windows: the runtime `go1.25.0` is dropped, the plugin matches `vscode`.
        (
            f"{CLI} (windows-10.0.19045-amd64) go1.25.0 vscode/1.100.0 vscode-wakatime/25.0.0",
            ("windows", "vscode", None, None),
        ),
        # Cursor is a VS Code fork and reports the VS Code plugin: the editor is the first product.
        (
            f"{CLI} (darwin-24.1.0-arm64) go1.25.0 cursor/0.45.1 vscode-wakatime/25.0.0",
            ("macos", "cursor", None, None),
        ),
        # `-wsl2-` in the user agent wins over the Linux in the platform.
        (
            f"{CLI} (linux-5.15.153.1-microsoft-standard-wsl2-amd64) go1.25.0 vscode/1.99 "
            "vscode-wakatime/24",
            ("wsl", "vscode", None, None),
        ),
        # Neovim shares the `vim` plugin.
        (
            f"{CLI} (linux-6.8.0-amd64) go1.25.0 neovim/0.10.0 vim-wakatime/11.0",
            ("linux", "neovim", None, None),
        ),
        # An old plugin: `Python3.6.4` is the runtime and the plugin is its own editor.
        (
            "wakatime/13.0.7 (Linux-4.15.0-x86_64-with-Ubuntu-18.04) Python3.6.4 sublime/3.2.1 "
            "sublime-wakatime/3.0.1",
            ("linux", "sublime", None, None),
        ),
        # `python/3.6.4` is a runtime too, so only the alias plugin is left: python-wakatime is
        # PyCharm's.
        (
            "wakatime/13.0.7 (Linux-4.15) Python3.6 python/3.6.4 python-wakatime/13.0.7",
            ("linux", "pycharm", None, None),
        ),
        # `python/dev` is not a runtime (no version digit), so the legacy plugin chain applies.
        (
            "wakatime/13.0.7 (Linux-4.15) python/dev python-wakatime/13.0.7",
            ("linux", "pycharm", None, None),
        ),
        # An editor that writes itself where the platform goes. With no products its OS is "".
        ("wakatime/v1.0 (VS Code, Windows 10)", ("", "vscode", None, None)),
        ("wakatime/v1.0 (termux-wakatime)", ("", "termux", None, None)),
        ("wakatime/v1.0 (webstorm)", ("", "webstorm", None, None)),
        # `Continue` names its host before the slash, and the host replaces it.
        (
            f"{CLI} (darwin-24.1.0-arm64) go1.25.0 Continue/1.2.3 VS Code 1.99.0/"
            "continue-hackatime",
            ("macos", "vscode", None, None),
        ),
        # Platforms that are not an OS: Blender writes itself there.
        (f"{CLI} (blender-4.2) blender/4.2 blender-wakatime/1.0", ("", "blender", None, None)),
        # `Chrome OS` is matched whole (`\Achrome\s+os\z`), so a build number after it is not.
        (f"{CLI} (Chrome OS) chrome/120 chrome-wakatime/3", ("chromeos", "chrome", None, None)),
        (
            f"{CLI} (Chrome OS 14541) chrome/120 chrome-wakatime/3",
            ("chrome", "chrome", None, None),
        ),
        (f"{CLI} (win32) go1.2 zed/0.1 zed-wakatime/1", ("windows", "zed", None, None)),
        (f"{CLI} (Macintosh; Intel) go1.2 zed/0.1 zed-wakatime/1", ("macos", "zed", None, None)),
        (f"{CLI} (iPhone) safari/1 safari-wakatime/1", ("ios", "safari", None, None)),
        (f"{CLI} (android-14) x/1 x-wakatime/1", ("android", "x", None, None)),
    ],
)
def test_wakatime_cli_user_agents(user_agent, expected):
    assert found(user_agent) == expected


@pytest.mark.parametrize(
    ("user_agent", "category", "expected"),
    [
        # A model token comes first, then the client and its plugin. Only an `ai coding`
        # heartbeat takes the model out: the editor is then `claude-code`.
        (
            f"{CLI} (linux-6.8.0-amd64) go1.25.0 opus/4-5 claude-code/2.1.5 "
            "claude-code-wakatime/4.1.0",
            AI,
            ("linux", "claude-code", "opus/4-5", None),
        ),
        # The same text in another category has no model and the first product is the editor.
        (
            f"{CLI} (linux-6.8.0-amd64) go1.25.0 opus/4-5 claude-code/2.1.5 "
            "claude-code-wakatime/4.1.0",
            "coding",
            ("linux", "opus", None, None),
        ),
        # The category is matched without regard to case.
        (
            f"{CLI} (linux-6.8.0-amd64) go1.25.0 opus/4-5 claude-code/2.1.5 "
            "claude-code-wakatime/4.1.0",
            "AI Coding",
            ("linux", "claude-code", "opus/4-5", None),
        ),
        # `gemini` is a model family and a client: a lowercase first token with another product
        # after it is the model.
        (
            f"{CLI} (linux-6.8.0-amd64) go1.25.0 gemini/gemini-2.5-pro gemini-cli-wakatime/1.0",
            AI,
            ("linux", "gemini-cli", "gemini/gemini-2.5-pro", None),
        ),
        # A model carried as the version of `copilot`, left in the chain: the editor is copilot.
        (
            f"{CLI} (linux-6.8.0-amd64) go1.25.0 copilot/gpt-5 github-copilot-wakatime/1.0",
            AI,
            ("linux", "copilot", "gpt-5", None),
        ),
        # A semantic version is the client's, not a model.
        (
            f"{CLI} (linux-6.8.0-amd64) go1.25.0 copilot/1.2.3 github-copilot-wakatime/1.0",
            AI,
            ("linux", "copilot", None, None),
        ),
        # One of the standalone model names, as the only product: model and no editor.
        (
            f"{CLI} (linux-6.8.0-amd64) go1.25.0 claude-code-opus4.8",
            AI,
            ("linux", "", "claude-code-opus4.8", None),
        ),
    ],
)
def test_ai_model_user_agents(user_agent, category, expected):
    assert found(user_agent, category) == expected


@pytest.mark.parametrize(
    ("user_agent", "expected"),
    [
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36",
            ("windows", "chrome", None, None),
        ),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/17.0 Safari/605.1.15",
            ("macos", "safari", None, None),
        ),
        # A browser extension that names a different editor.
        (
            "Mozilla/5.0 (X11; Linux x86_64) Chrome/120.0 figma-wakatime/1.0",
            ("linux", "figma", None, None),
        ),
        # A browser's own plugin names the browser, so the browser is the editor.
        (
            "Mozilla/5.0 (X11; Linux x86_64) Chrome/120.0 chrome-wakatime/3.0",
            ("linux", "chrome", None, None),
        ),
        ("onshape-wakatime-plugin_chrome/1.0 (Linux)", ("linux", "onshape", None, None)),
        ("linux/vscode (Linux) go1.2", ("linux", "vscode", None, None)),
        ("1.2.3/emacs", ("", "emacs", None, None)),
        ("wakatime/vscode", ("", "vscode", None, None)),
        ("Foo/1.0 (Linux; x86_64) bar", ("linux", "foo", None, None)),
        # No OS in the parentheses, so the platform-product branch gives up and the plain product
        # chain finds `Foo`.
        ("Foo/1.0 (nothing here)", ("", "foo", None, None)),
        ("vscode", ("", "vscode", None, None)),
    ],
)
def test_browser_and_legacy_user_agents(user_agent, expected):
    assert found(user_agent) == expected


@pytest.mark.parametrize(
    "user_agent",
    [None, "", "   ", "hello world", "wakatime/unset", "wakatime/1.2"],
)
def test_a_user_agent_with_no_editor_fails(user_agent):
    result = parse(user_agent)
    assert (result.editor, result.ai_model, result.err) == ("", None, FAILED)


TOKENS = [
    "wakatime/v2.28.4",
    "(linux-6.8-amd64)",
    "(windows)",
    "(darwin)",
    "go1.25",
    "node/20",
    "vscode/1.0",
    "vscode-wakatime/1",
    "cursor/1",
    "vim-wakatime/2",
    "neovim/0.10",
    "opus/4-5",
    "claude/2.1.5",
    "claude-code/2.1",
    "claude-code-wakatime/4",
    "gemini/gemini-2.5-pro",
    "gemini-cli-wakatime/1",
    "copilot/gpt-5",
    "github-copilot-wakatime/1",
    "python/3.12",
    "python-wakatime/1",
    "windows-wakatime/1",
    "macos/14",
    "Linux",
    "Chrome/120",
    "Safari/605",
    "Continue/1.2",
    "VS",
    "Code",
    "Visual",
    "Studio",
    "-",
    "+",
    '\\"',
    "mozilla",
    "web",
    "5.0",
    "(",
    ")",
    "x",
    "in",
    "unset",
    "wakatime",
    "wakatime.nvim/1",
    "",
]
CATEGORIES = [None, "coding", "ai coding", "AI Coding", "debugging"]


@given(
    tokens=st.lists(st.sampled_from(TOKENS), max_size=9),
    category=st.sampled_from(CATEGORIES),
)
def test_a_chain_of_known_tokens_never_raises(tokens, category):
    """The Ruby has a `rescue`. An exception here is a porting bug until shown to be a nil case."""
    check_result(parse_unguarded(" ".join(tokens), category))


@given(text=st.text(max_size=80), category=st.sampled_from(CATEGORIES))
def test_arbitrary_text_never_raises(text, category):
    check_result(parse_unguarded(text, category))


def check_result(result):
    assert isinstance(result.os, str)
    assert isinstance(result.editor, str)
    assert result.err in (None, FAILED)
    if result.err:
        assert (result.editor, result.ai_model) == ("", None)


# `parse` keeps what it found for the last 4,096 pairs of user agent and category (T076): a file has
# a few dozen distinct user agents, and parsing one takes about 0.7 ms.
CLAUDE = f"{CLI} (linux-6.8.0-amd64) go1.25.0 opus/4-5 claude-code/2.1.5 claude-code-wakatime/4.1.0"


@given(
    tokens=st.lists(st.sampled_from(TOKENS), max_size=9),
    text=st.text(max_size=60),
    category=st.sampled_from(CATEGORIES),
)
def test_what_is_kept_is_what_the_parser_found(tokens, text, category):
    for agent in (" ".join(tokens), text):
        found = useragent._parse_guarded(agent, category)
        assert parse(agent, category) == found  # the first call parses
        assert parse(agent, category) == found  # the second is the kept one


def test_the_category_is_part_of_what_is_kept():
    # The same text is the editor `claude-code` with a model in `ai coding` and `opus` in `coding`,
    # so one kept result must not serve the other category.
    for category, expected in [(AI, "claude-code"), ("coding", "opus"), (AI, "claude-code")]:
        assert parse(CLAUDE, category).editor == expected
    assert parse(CLAUDE, AI).ai_model == "opus/4-5"
    assert parse(CLAUDE, "coding").ai_model is None


def test_an_agent_that_repeats_is_parsed_once(monkeypatch):
    calls = []
    real = useragent.parse_unguarded
    monkeypatch.setattr(
        useragent,
        "parse_unguarded",
        lambda text, category: calls.append(text) or real(text, category),
    )
    useragent._parse_kept.cache_clear()
    for _ in range(5):
        parse(CLAUDE, AI)
    assert calls == [CLAUDE]
    parse(CLAUDE + " extra", AI)
    parse(CLAUDE, "coding")
    assert len(calls) == 3


@pytest.mark.parametrize("category", [["ai coding"], {"a": 1}, 5, True])
def test_a_category_that_is_not_text_is_parsed_and_not_kept(category):
    # A list cannot be a key. The row is rejected or derived like any other, not a TypeError.
    assert parse(CLAUDE, category) == useragent._parse_guarded(CLAUDE, category)


def test_the_kept_results_are_bounded():
    assert useragent._parse_kept.cache_info().maxsize == useragent.PARSE_CACHE == 4096
