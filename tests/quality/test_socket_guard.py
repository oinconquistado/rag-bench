"""Guard: unit tests never touch the network; integration tests may."""

import socket
from pathlib import Path

import pytest
from pytest_socket import SocketBlockedError

CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


@pytest.mark.filterwarnings("ignore:A test tried to use socket")
def test_unit_test_cannot_open_an_internet_socket() -> None:
    with pytest.raises(SocketBlockedError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)


@pytest.mark.integration
def test_integration_test_may_open_an_internet_socket() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.close()


def test_integration_marker_enables_sockets(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(
        "import socket, pytest\n"
        "@pytest.mark.integration\n"
        "def test_net():\n"
        "    socket.socket(socket.AF_INET, socket.SOCK_STREAM).close()\n"
        "def test_unit():\n"
        "    socket.socket(socket.AF_INET, socket.SOCK_STREAM).close()\n"
    )
    result = pytester.runpytest("--disable-socket", "-p", "no:cacheprovider")
    result.assert_outcomes(passed=1, failed=1)
