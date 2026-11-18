"""What an export keeps of a user agent: the cli version, OS family, architecture and products."""

import hashlib
import hmac

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.privacy.pseudonymize import Pseudonymizer
from heartline.privacy.useragent import OS_FAMILIES, reduce_user_agent

CASES = [
    # The Hackatime export fixture's agents.
    (
        "wakatime/v2.28.4 (windows-10.0.19045-amd64) go1.24.0 vscode/1.95.0 vscode-wakatime/25.0.0",
        "wakatime/v2.28.4 (windows-amd64) vscode/1.95.0 vscode-wakatime/25.0.0",
    ),
    (
        "wakatime/v2.28.4 (linux-6.1.0-x86_64) go1.24.0 claude-code/2.1.0 claude-code-wakatime/1.0",
        "wakatime/v2.28.4 (linux-x86_64) claude-code/2.1.0 claude-code-wakatime/1.0",
    ),
    (
        "wakatime/v2.28.4 (windows-10.0.19045-amd64) go1.24.0 chrome/119.0 chrome-wakatime/3.0.30",
        "wakatime/v2.28.4 (windows-amd64) chrome/119.0 chrome-wakatime/3.0.30",
    ),
    # A Python-era agent: the platform string, the runtime and a trailing space go.
    (
        "wakatime/13.0.7 (Linux-4.15.0-x86_64-with-Ubuntu-18.04) Python3.6.4 sublime/3.2.1 ",
        "wakatime/13.0.7 (linux-x86_64) sublime/3.2.1",
    ),
    # A model token and a macOS kernel.
    (
        "wakatime/v2.28.4 (darwin-23.1.0-arm64) go1.24.0 opus/4-5 claude-code/2.1.0",
        "wakatime/v2.28.4 (darwin-arm64) opus/4-5 claude-code/2.1.0",
    ),
    # Free text in the parentheses is not an OS and not an architecture.
    ("wakatime/v1.0 (VS Code, Windows 10)", "wakatime/v1.0"),
    ("wakatime/v1.0 (termux-wakatime)", "wakatime/v1.0"),
    # No products at all, and no platform words at all.
    ("wakatime/v2.0 (linux-amd64)", "wakatime/v2.0 (linux-amd64)"),
    ("wakatime/v2.0 ()", "wakatime/v2.0"),
    # An architecture with no OS family in front of it.
    ("wakatime/v2.0 (amd64) vscode/1.0", "wakatime/v2.0 (amd64) vscode/1.0"),
]


@pytest.mark.parametrize(("text", "reduced"), CASES)
def test_the_kernel_the_runtime_and_free_text_are_dropped(text, reduced):
    assert reduce_user_agent(text) == reduced


def test_a_host_name_in_the_platform_is_not_an_os_family():
    reduced = reduce_user_agent("wakatime/v2.0 (johns-macbook-arm64) go1.24 vscode/1.0")
    assert reduced == "wakatime/v2.0 (arm64) vscode/1.0"
    assert "johns" not in reduced


def test_a_word_that_is_not_a_product_is_dropped():
    reduced = reduce_user_agent("wakatime/v2.0 (linux-amd64) go1.24 alice-laptop vscode/1.0")
    assert reduced == "wakatime/v2.0 (linux-amd64) vscode/1.0"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "vscode/1.95.0 vscode-wakatime/25.0.0",
        "wakatime/v2.0",
        "wakatime/v2.0 linux-amd64",
        "wakatime/v 2 (linux-amd64)",
    ],
)
def test_what_is_not_a_wakatime_cli_user_agent_is_none(text):
    assert reduce_user_agent(text) is None


class TestThePseudonymizerMethod:
    SALT = bytes(range(32))

    def test_a_wakatime_agent_is_reduced(self):
        p = Pseudonymizer(self.SALT)
        agent = "wakatime/v2.0 (linux-6.1-amd64) go1.24 vscode/1.0 vscode-wakatime/2.0"
        assert p.user_agent(agent) == "wakatime/v2.0 (linux-amd64) vscode/1.0 vscode-wakatime/2.0"

    def test_anything_else_is_one_pseudonym_of_the_whole_text(self):
        p = Pseudonymizer(self.SALT)
        text = "Mozilla/5.0 (X11; Linux x86_64) johns-laptop"
        digest = hmac.new(self.SALT, f"user_agent\0{text}".encode(), hashlib.sha256).hexdigest()
        assert p.user_agent(text) == f"ua-{digest[:16]}"
        assert "johns" not in p.user_agent(text)

    def test_none_stays_none(self):
        assert Pseudonymizer(self.SALT).user_agent(None) is None


# An agent built from pieces, with a user name and a host name where free text could hold one.
words = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=5, max_size=12).filter(
    lambda word: word not in OS_FAMILIES
)


@given(
    host=words,
    user=words,
    kernel=st.from_regex(r"[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{1,4}", fullmatch=True),
)
def test_names_in_the_platform_and_the_runtime_never_get_through(host, user, kernel):
    agent = f"wakatime/v2.0 ({host}-{kernel}-{user}-amd64) go{kernel} {user}lang vscode/1.0"
    # None of the five-letter-or-longer random words is an OS family or an architecture.
    assert reduce_user_agent(agent) == "wakatime/v2.0 (amd64) vscode/1.0"
