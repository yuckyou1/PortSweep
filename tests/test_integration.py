import os
import socket
import sys

import psutil
import pytest

from portsweep.cli import main
from portsweep.inventory import Scope, collect


@pytest.fixture
def passive_collection(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("inventory attempted network I/O or collected private process data")

    for method in (
        "connect",
        "connect_ex",
        "send",
        "sendall",
        "sendto",
        "recv",
        "recvfrom",
    ):
        monkeypatch.setattr(socket.socket, method, unexpected)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected)
    monkeypatch.setattr(psutil.Process, "cmdline", unexpected)
    monkeypatch.setattr(psutil.Process, "environ", unexpected)


@pytest.mark.parametrize(
    "family,address", [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")]
)
def test_live_tcp_and_udp_loopback(family, address, capsys, passive_collection):
    with (
        socket.socket(family, socket.SOCK_STREAM) as tcp,
        socket.socket(family, socket.SOCK_DGRAM) as udp,
    ):
        tcp.bind((address, 0))
        tcp.listen()
        udp.bind((address, 0))
        tcp_port, udp_port = tcp.getsockname()[1], udp.getsockname()[1]
        result = collect()
        if sys.platform == "darwin" and result.coverage == "Denied":
            pytest.skip("macOS denies unprivileged psutil system-wide enumeration")
        assert result.usable, result.notes
        for protocol, port in (("tcp", tcp_port), ("udp", udp_port)):
            matches = [
                row
                for row in result.endpoints
                if row.protocol == protocol
                and row.port == port
                and row.family == family
                and row.address == address
                and row.pid == os.getpid()
            ]
            assert len(matches) == 1
            endpoint = matches[0]
            assert endpoint.scope == Scope.LOOPBACK
            assert endpoint.process is not None
            assert endpoint.process.name
            assert endpoint.process.created < result.observed
            assert endpoint.process.rss > 0
            assert main(["inspect", f"{port}/{protocol}", "--no-color"]) == 0
            out = capsys.readouterr().out
            assert f"PID: {os.getpid()}" in out
            assert str(Scope.LOOPBACK) in out


def test_live_wildcard_udp_binding(passive_collection):
    # Bind just long enough to inspect the kernel table. Never receive or send.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.bind(("0.0.0.0", 0))
        result = collect(protocol="udp", port=udp.getsockname()[1])
        if sys.platform == "darwin" and result.coverage == "Denied":
            pytest.skip("macOS denies unprivileged psutil system-wide enumeration")
        assert any(
            row.pid == os.getpid() and row.scope == Scope.WILDCARD
            for row in result.endpoints
        )
