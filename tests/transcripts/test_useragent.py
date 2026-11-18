"""The user agent of a Claude heartbeat and the model token in it, traced by hand from the Go.

`aiModelUserAgentToken` (pkg/ai/ai.go) is traced case by case in the comments. The parsed result is
held to `heartline.ingest.useragent`, which is what Hackatime's parser gives for the string.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.ingest.useragent import derived_columns
from heartline.transcripts.lines import LogLine
from heartline.transcripts.useragent import (
    PLUGIN_VERSION,
    claude_user_agent,
    first_claude_version,
    model_token,
    normalize_plugin_versions,
    plugin_string,
    prepend_agent,
    render_user_agent,
)


@pytest.mark.parametrize(
    ("model", "effort", "token"),
    [
        # Parts [claude, opus, 4, 5]: the first digit starts part `4`, so the product is the part
        # before it and the version is the rest joined with dashes.
        ("claude-opus-4-5", "", "opus/4-5"),
        # The effort is added as `-high`, which is then part of the version.
        ("claude-sonnet-4-5", "high", "sonnet/4-5-high"),
        # A name that already ends with the effort, in any case, is not given it twice.
        ("claude-sonnet-4-5-high", "high", "sonnet/4-5-high"),
        ("claude-sonnet-4-5-HIGH", "high", "sonnet/4-5-HIGH"),
        ("sonnet-4", "4", "sonnet/4"),
        # Spaces become dashes. Parts [Claude, Opus, 4.5]: `4.5` starts with a digit.
        ("Claude Opus 4.5", "", "Opus/4.5"),
        ("  claude   opus  4 ", "", "opus/4"),
        # Parts [claude, 3, 5, sonnet, 20241022]: part `3` starts with a digit, product `claude`.
        ("claude-3-5-sonnet-20241022", "", "claude/3-5-sonnet-20241022"),
        # A digit inside a part: product is the letters before it.
        ("gpt4", "", "gpt/4"),
        ("gpt-4o", "", "gpt/4o"),
        ("llama3-70b", "", "llama/3-70b"),
        # `v` alone before the digit takes the part before it, unless it is the first part.
        ("model-v4", "", "model/4"),
        ("v4", "", "v/4"),
        # No digit, no token. A digit at the start of the first part, no token.
        ("sonnet", "", ""),
        ("4-5", "", ""),
        ("", "", ""),
        ("   ", "high", ""),
        ("/", "high", ""),
        # An effort that is only separators is nothing.
        ("claude-opus-4-5", "-_/.", "opus/4-5"),
        ("claude-opus-4-5", " extra high ", "opus/4-5-extra-high"),
        # `product/version` with a digit first in the version is kept whole.
        ("vendor/4.1-x", "", "vendor/4.1-x"),
        ("vendor/4.1", "beta", "vendor/4.1-beta"),
        # With a slash and no digit after it, the part after the last slash is split as usual.
        ("anthropic/claude-opus-4-5", "", "opus/4-5"),
        ("a/b/claude-opus-4-5", "", "opus/4-5"),
        ("/claude-opus-4-5/", "", "opus/4-5"),
        ("a/-claude-opus-4-5-", "", "opus/4-5"),
        # Underscores split like dashes, and runs of separators are one.
        ("claude__opus--4_5", "", "opus/4-5"),
    ],
)
def test_the_model_token(model, effort, token):
    assert model_token(model, effort) == token


def test_the_plugin_string_is_the_hooks_with_an_empty_version_left_empty():
    assert plugin_string("2.0.1") == "claude-code/2.0.1 claude-code-wakatime/4.1.0"
    assert plugin_string("") == "claude-code/ claude-code-wakatime/4.1.0"
    assert PLUGIN_VERSION == "4.1.0"


def line(number, **fields):
    return LogLine.model_validate(fields).model_copy(update={"line_number": number})


def test_the_claude_version_is_the_first_one_among_the_first_twenty_lines():
    lines = [line(1, type="summary"), line(2, version="2.0.1"), line(3, version="2.0.9")]
    assert first_claude_version(lines) == "2.0.1"
    assert first_claude_version([line(20, version="2.1.0")]) == "2.1.0"
    # Line 21 is not looked at, and neither is a transcript with no version.
    assert first_claude_version([line(21, version="2.1.0")]) == ""
    assert first_claude_version([line(1, type="user")]) == ""
    assert first_claude_version([]) == ""


def test_an_empty_version_is_no_version():
    assert first_claude_version([line(1, version=""), line(2, version="2.0.3")]) == "2.0.3"


PLUGIN = plugin_string("2.0.1")


@pytest.mark.parametrize(
    ("model", "effort", "version", "plugin", "expected"),
    [
        # The plugin's first product is `claude-code`, so the model token goes in front of it. The
        # version in the string is the plugin's, not the line's (2.0.9): `cli` is not used here.
        (
            "claude-sonnet-4-5",
            "",
            "2.0.9",
            PLUGIN,
            "sonnet/4-5 claude-code/2.0.1 claude-code-wakatime/4.1.0",
        ),
        (
            "claude-opus-4-5",
            "high",
            "",
            PLUGIN,
            "opus/4-5-high claude-code/2.0.1 claude-code-wakatime/4.1.0",
        ),
        # No model token: the plugin as it is.
        ("sonnet", "", "2.0.1", PLUGIN, PLUGIN),
        ("", "", "2.0.1", PLUGIN, PLUGIN),
        # A field equal to the token in another case is not repeated.
        ("claude-opus-4-5", "", "", "claude-code/1 OPUS/4-5 x/2", "opus/4-5 claude-code/1 x/2"),
        # A plugin that starts with the model, not with `claude-code`, is not the hook's string.
        ("claude-opus-4-5", "", "", "OPUS/4-5 claude-code/1 x/2", "opus/4-5 claude-code/unknown"),
        # An empty version in the plugin stays empty here (render says `unknown`).
        (
            "claude-opus-4-5",
            "",
            "2.0.1",
            plugin_string(""),
            "opus/4-5 claude-code/ claude-code-wakatime/4.1.0",
        ),
        # No plugin: the token and `claude-code/<version>` of the line, `unknown` for none.
        ("claude-opus-4-5", "", "2.0.1", "", "opus/4-5 claude-code/2.0.1"),
        ("claude-opus-4-5", "", "", "", "opus/4-5 claude-code/unknown"),
        ("claude-opus-4-5", "", "  ", "", "opus/4-5 claude-code/unknown"),
        ("sonnet", "", "2.0.1", "", "claude-code/2.0.1"),
        ("sonnet", "", "", "", "claude-code/unknown"),
        # A plugin whose first product is something else is dropped for the same string.
        (
            "claude-opus-4-5",
            "",
            "2.0.1",
            "vscode/1.0 claude-code-wakatime/4.1.0",
            "opus/4-5 claude-code/2.0.1",
        ),
    ],
)
def test_the_user_agent_of_a_claude_heartbeat(model, effort, version, plugin, expected):
    assert claude_user_agent(model, effort, version, plugin) == expected


def test_a_prepended_agent_leads_and_is_not_repeated():
    assert prepend_agent("a/1 b/2", "m/3") == "m/3 a/1 b/2"
    assert prepend_agent("a/1 M/3 b/2", "m/3") == "m/3 a/1 b/2"
    assert prepend_agent("  a/1   b/2 ", "m/3") == "m/3 a/1 b/2"
    assert prepend_agent("a/1 b/2", "") == "a/1 b/2"
    assert prepend_agent("", "m/3") == "m/3"


def test_an_empty_version_becomes_unknown_in_every_product():
    assert normalize_plugin_versions("claude-code/ x/2 y/") == "claude-code/unknown x/2 y/unknown"
    assert (
        normalize_plugin_versions("  a/1   b/2  ") == "a/1   b/2"
    )  # nothing to fill: only trimmed
    assert normalize_plugin_versions("") == ""


def test_the_rendered_user_agent_is_what_wakatime_cli_sends():
    plugin = claude_user_agent("claude-opus-4-5", "", "2.0.1", plugin_string(""))
    rendered = render_user_agent(
        plugin,
        cli_version="2.28.4",
        os_name="linux",
        core="6.1.0",
        platform="x86_64",
        go_version="go1.25.1",
    )
    assert rendered == (
        "wakatime/2.28.4 (linux-6.1.0-x86_64) go1.25.1 "
        "opus/4-5 claude-code/unknown claude-code-wakatime/4.1.0"
    )


def test_an_empty_plugin_is_unknown_zero_and_the_machine_defaults_say_unknown():
    assert render_user_agent("", cli_version="2.28.4", os_name="linux") == (
        "wakatime/2.28.4 (linux-unknown-unknown) go1 Unknown/0"
    )


@pytest.mark.parametrize(
    ("model", "effort", "os_name", "derived_os", "ai_model"),
    [
        ("claude-sonnet-4-5", "", "linux", "linux", "sonnet/4-5"),
        ("claude-opus-4-5", "high", "windows", "windows", "opus/4-5-high"),
        # wakatime-cli says `darwin`, and Hackatime's parser calls it `macos`.
        ("claude-haiku-4-5", "", "darwin", "macos", "haiku/4-5"),
        ("sonnet", "", "linux", "linux", None),  # no token: Hackatime derives no model
    ],
)
def test_hackatime_derives_the_editor_the_os_and_the_model_from_it(
    model, effort, os_name, derived_os, ai_model
):
    plugin = claude_user_agent(model, effort, "2.0.1", plugin_string("2.0.1"))
    rendered = render_user_agent(plugin, cli_version="2.28.4", os_name=os_name)
    assert derived_columns(rendered, "ai coding") == {
        "editor": "claude-code",
        "operating_system": derived_os,
        "ai_model": ai_model,
    }


@given(st.text(max_size=40), st.text(max_size=20))
def test_a_model_token_is_empty_or_a_product_and_a_version(model, effort):
    token = model_token(model, effort)
    assert token == "" or "/" in token


@given(st.text(alphabet="abcXYZ 019-_/.", max_size=30))
def test_a_token_is_stable_when_it_is_taken_again(model):
    # The token of a token is itself: it is already `product/version` with a digit first, or has
    # no digit and is empty.
    token = model_token(model, "")
    assert model_token(token, "") == token
