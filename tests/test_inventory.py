import socket
from contextlib import nullcontext
from types import SimpleNamespace

import psutil
import pytest

from portsweep import inventory
from portsweep.inventory import Owner, OwnerStatus, ProcessInfo, Scope, classify_address


def connection(
    address="127.0.0.1",
    port=8000,
    *,
    pid=10,
    family=socket.AF_INET,
    kind=socket.SOCK_STREAM,
    status=psutil.CONN_LISTEN,
):
    return SimpleNamespace(
        family=family, type=kind, laddr=(address, port), status=status, pid=pid
    )


def fake_owner(pid, observed):
    return Owner(
        OwnerStatus.VERIFIED,
        ProcessInfo(pid, observed - 60, "python", None, None, 1024),
    )


@pytest.mark.parametrize(
    ("address", "family", "canonical", "scope"),
    [
        ("127.45.0.1", socket.AF_INET, "127.45.0.1", Scope.LOOPBACK),
        ("0.0.0.0", socket.AF_INET, "0.0.0.0", Scope.WILDCARD),
        ("192.0.2.1", socket.AF_INET, "192.0.2.1", Scope.SPECIFIC),
        ("::1", socket.AF_INET6, "::1", Scope.LOOPBACK),
        ("::", socket.AF_INET6, "::", Scope.WILDCARD),
        ("2001:DB8:0::1", socket.AF_INET6, "2001:db8::1", Scope.SPECIFIC),
        ("FE80::00AA%12", socket.AF_INET6, "fe80::aa%12", Scope.SPECIFIC),
        ("fe80::1%Eth0", socket.AF_INET6, "fe80::1%Eth0", Scope.SPECIFIC),
        ("::ffff:127.0.0.1", socket.AF_INET6, "::ffff:7f00:1", Scope.LOOPBACK),
        ("::ffff:0.0.0.0", socket.AF_INET6, "::ffff:0:0", Scope.WILDCARD),
        ("::ffff:192.0.2.1", socket.AF_INET6, "::ffff:c000:201", Scope.SPECIFIC),
        ("::1", socket.AF_INET, "::1", Scope.UNKNOWN),
        ("malformed", socket.AF_INET6, "malformed", Scope.UNKNOWN),
    ],
)
def test_binding_classification(address, family, canonical, scope):
    assert classify_address(address, family) == (canonical, scope)


def test_collect_deduplicates_same_owner_but_preserves_other_owners_and_families(
    monkeypatch,
):
    tcp = connection()
    rows = [
        tcp,
        tcp,
        connection(pid=11),
        connection(port=8001),
        connection(pid=None),
        connection("::1", family=socket.AF_INET6),
        connection("0.0.0.0", kind=socket.SOCK_DGRAM, status=psutil.CONN_NONE),
        connection(
            "::",
            family=socket.AF_INET6,
            kind=socket.SOCK_DGRAM,
            status=psutil.CONN_NONE,
        ),
        connection(status=psutil.CONN_ESTABLISHED),
        connection(port=0),
        connection(family=socket.AF_UNIX if hasattr(socket, "AF_UNIX") else -1),
    ]
    queries = []
    process_lookups = []

    def connections(*, kind):
        queries.append(kind)
        return rows

    def read_owner(pid, observed):
        process_lookups.append(pid)
        return fake_owner(pid, observed)

    monkeypatch.setattr(inventory.psutil, "net_connections", connections)
    monkeypatch.setattr(inventory, "read_owner", read_owner)
    result = inventory.collect()
    assert queries == ["inet"]
    assert process_lookups == [10, 11]
    assert len(result.endpoints) == 7
    assert {row.protocol for row in result.endpoints} == {"tcp", "udp"}
    assert {row.family for row in result.endpoints} == {socket.AF_INET, socket.AF_INET6}
    assert [
        row.pid
        for row in result.endpoints
        if row.protocol == "tcp" and row.family == socket.AF_INET and row.port == 8000
    ] == [None, 10, 11]
    assert result.endpoints[0].owner.status == OwnerStatus.MISSING_PID
    result = inventory.collect(protocol="udp", port=8000)
    assert len(result.endpoints) == 2
    assert all(row.protocol == "udp" for row in result.endpoints)
    assert process_lookups == [10, 11, 10]


def test_batched_port_filter_resolves_only_relevant_owners(monkeypatch):
    queries = []
    owners = []

    def connections(*, kind):
        queries.append(kind)
        return [
            connection(port=3000, pid=10),
            connection(port=5432, pid=10),
            connection(port=6379, pid=11),
            connection(port=3000, pid=12, kind=socket.SOCK_DGRAM),
        ]

    def read_owner(pid, observed, *, details):
        owners.append((pid, details))
        return fake_owner(pid, observed)

    monkeypatch.setattr(inventory.psutil, "net_connections", connections)
    monkeypatch.setattr(inventory, "read_owner", read_owner)
    result = inventory.collect(
        protocol="tcp", ports=frozenset({3000, 5432}), details=False
    )
    assert queries == ["inet"]
    assert owners == [(10, False)]
    assert [row.port for row in result.endpoints] == [3000, 5432]


def test_candidate_collection_can_omit_all_process_metadata(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("candidate enumeration looked up a process")

    monkeypatch.setattr(
        inventory.psutil, "net_connections", lambda *, kind: [connection()]
    )
    monkeypatch.setattr(inventory, "read_owner", forbidden)
    (row,) = inventory.collect(protocol="tcp", resolve_owners=False).endpoints
    assert row.port == 8000 and row.pid == 10 and row.process is None
    assert row.owner.status == OwnerStatus.UNAVAILABLE


class FakeProcess:
    def __init__(self, created=100.0):
        self.created = created
        self._proc = self

    def create_time(self):
        return self.created

    def oneshot(self):
        return nullcontext()

    def name(self):
        return "postgres"

    def exe(self):
        raise psutil.AccessDenied()

    def username(self):
        return ""

    def memory_info(self):
        return SimpleNamespace(rss=2048)


def test_missing_metadata_preserves_verified_fields(monkeypatch):
    monkeypatch.setattr(inventory.psutil, "Process", lambda pid: FakeProcess())
    owner = inventory.read_owner(10, 200.0)
    assert owner.status == OwnerStatus.VERIFIED
    assert owner.process == ProcessInfo(10, 100.0, "postgres", None, None, 2048)


@pytest.mark.parametrize("native_available", [True, False])
def test_name_and_executable_never_use_command_line_fallback(
    monkeypatch, native_available
):
    class Process(FakeProcess):
        def __init__(self):
            super().__init__()
            self._proc = (
                SimpleNamespace(name=lambda: "native-name", exe=lambda: "native-path")
                if native_available
                else None
            )

        def name(self):
            pytest.fail("public name wrapper can request process arguments")

        def exe(self):
            pytest.fail("public executable wrapper can request process arguments")

    monkeypatch.setattr(inventory.psutil, "Process", lambda pid: Process())
    detail = inventory.read_owner(10, 200.0)
    assert detail.status == OwnerStatus.VERIFIED
    assert detail.process.name == ("native-name" if native_available else None)
    assert detail.process.executable == ("native-path" if native_available else None)
    assert inventory.read_owner(10, 200.0, details=False).process.executable is None


@pytest.mark.parametrize(
    ("first", "second", "status"),
    [
        (100.0, 150.0, OwnerStatus.CHANGED),
        (201.0, 201.0, OwnerStatus.CHANGED),
        (100.0, psutil.NoSuchProcess(10), OwnerStatus.GONE),
        (100.0, psutil.AccessDenied(10), OwnerStatus.DENIED),
        (float("nan"), 100.0, OwnerStatus.UNAVAILABLE),
    ],
)
def test_unverified_owner_drops_metadata(monkeypatch, first, second, status):
    responses = iter([first, second])

    def process(pid):
        result = next(responses)
        if isinstance(result, Exception):
            raise result
        return FakeProcess(result)

    monkeypatch.setattr(inventory.psutil, "Process", process)
    assert inventory.read_owner(10, 200.0) == Owner(status)


def test_disappearing_during_field_read_keeps_endpoint(monkeypatch):
    class Disappeared(FakeProcess):
        def name(self):
            raise psutil.NoSuchProcess(10)

    monkeypatch.setattr(
        inventory.psutil, "net_connections", lambda **kwargs: [connection()]
    )
    monkeypatch.setattr(inventory.psutil, "Process", lambda pid: Disappeared())
    (endpoint,) = inventory.collect().endpoints
    assert endpoint.pid == 10
    assert endpoint.owner.status == OwnerStatus.GONE


@pytest.mark.parametrize(
    ("platform", "error", "coverage", "note"),
    [
        ("darwin", psutil.AccessDenied(), "Denied", "macOS"),
        ("win32", PermissionError(), "Denied", "denied"),
        ("win32", OSError(), "Failed", "could not be read"),
        (
            "win32",
            RuntimeError("GetExtendedTcpTable failed"),
            "Failed",
            "could not be read",
        ),
        ("darwin", NotImplementedError(), "Unsupported", "unavailable"),
        ("linux", None, "Partial", "namespace"),
        ("darwin", None, "Partial", "best effort"),
        ("win32", None, "Available", ""),
    ],
)
def test_backend_capabilities(monkeypatch, platform, error, coverage, note):
    def connections(*, kind):
        if error:
            raise error
        return []

    monkeypatch.setattr(inventory.sys, "platform", platform)
    monkeypatch.setattr(inventory.psutil, "net_connections", connections)
    result = inventory.collect()
    assert result.coverage == coverage
    assert note in " ".join(result.notes)
    assert result.usable == (error is None)
    assert result.endpoints == ()
