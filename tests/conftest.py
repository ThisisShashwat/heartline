import os
import socket

import pytest
from hypothesis import settings

settings.register_profile("default", max_examples=100)
settings.register_profile("ci", max_examples=200, derandomize=True)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(self, address):
        raise RuntimeError(f"tests must not use the network (connect to {address!r})")

    monkeypatch.setattr(socket.socket, "connect", refuse)
