"""Shared pytest configuration.

Unit tests run with internet sockets disabled (`--disable-socket` in pyproject);
tests marked `integration` or `eval` are the only ones allowed to reach the network.
"""

import pytest

pytest_plugins = ["pytester"]

NETWORK_MARKERS = ("integration", "eval")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if any(item.get_closest_marker(name) for name in NETWORK_MARKERS):
            item.add_marker(pytest.mark.enable_socket)
