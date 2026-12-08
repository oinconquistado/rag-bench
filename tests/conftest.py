"""Shared pytest configuration.

Unit tests run with internet sockets disabled (`--disable-socket` in pyproject);
tests marked `integration` or `eval` are the only ones allowed to reach the network.
"""

import pytest
from hypothesis import settings

settings.register_profile("ragbench", derandomize=True, deadline=None)
settings.load_profile("ragbench")

pytest_plugins = ["pytester"]

NETWORK_MARKERS = ("integration", "eval")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if any(item.get_closest_marker(name) for name in NETWORK_MARKERS):
            item.add_marker(pytest.mark.enable_socket)
