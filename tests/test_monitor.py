import socket
from types import SimpleNamespace

import psutil
import pytest

from portsweep import inventory
from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    Scope,
)
from portsweep.monitor import Sampler


def tcp(address, *, family=socket.AF_INET, pid=11, peer=()):
    return SimpleNamespace(
        family=family,
        type=socket.SOCK_STREAM,
        laddr=(address, 5432),
        pid=pid,
        raddr=peer,
        status=psutil.CONN_ESTABLISHED if peer else psutil.CONN_LISTEN,
    )


def owner(pid, observed, *, details=False):
    assert not details
    return Owner(
        OwnerStatus.VERIFIED, ProcessInfo(pid, observed - 60, "demo", None, None, 2048)
    )


@pytest.mark.parametrize(
    "family,wildcard,local,peer",
    [
        (socket.AF_INET, "0.0.0.0", "127.0.0.1", ("127.0.0.2", 1234)),
        (socket.AF_INET6, "::", "::1", ("::2", 1234)),
        (
            socket.AF_INET6,
            "::ffff:0.0.0.0",
            "::ffff:127.0.0.1",
            ("::ffff:127.0.0.2", 1234),
        ),
    ],
)
def test_socket_attribution_single_inventory(
    monkeypatch, family, wildcard, local, peer
):
    listener = tcp(wildcard, family=family)
    conn = tcp(local, family=family, peer=peer)
    calls = []

    def connections(*, kind):
        calls.append(kind)
        return [listener, conn, conn, tcp(local, family=family, peer=(peer[0], 1235))]

    monkeypatch.setattr(inventory.sys, "platform", "win32")
    monkeypatch.setattr(inventory.psutil, "net_connections", connections)
    monkeypatch.setattr(inventory, "read_owner", owner)
    snapshot = inventory.collect(observe_activity=True)
    assert calls == ["inet"]
    assert list(snapshot.activity.values()) == [2]
    assert str(peer) not in repr(snapshot)


@pytest.mark.parametrize(
    "listeners,pid,platform,expected",
    [
        ([("127.0.0.1", 11), ("127.0.0.1", 12)], 11, "win32", [1, 0]),
        ([("0.0.0.0", 11), ("127.0.0.1", 11)], 11, "win32", [None, None]),
        ([("127.0.0.1", 11), ("127.0.0.1", None)], 11, "win32", [None, None]),
        ([("127.0.0.1", 11)], None, "win32", [None]),
        ([("127.0.0.1", 11)], 12, "win32", [None]),
        ([("127.0.0.1", 11), ("0.0.0.0", 12)], 11, "linux", [None, 1]),
    ],
)
def test_shared_endpoints_and_partial_coverage(
    monkeypatch, listeners, pid, platform, expected
):
    rows = [tcp(addr, pid=listener_pid) for addr, listener_pid in listeners]
    rows.append(tcp("127.0.0.1", pid=pid, peer=("127.0.0.2", 1234)))
    monkeypatch.setattr(inventory.sys, "platform", platform)
    monkeypatch.setattr(inventory.psutil, "net_connections", lambda **kwargs: rows)
    monkeypatch.setattr(inventory, "read_owner", owner)
    assert list(inventory.collect(observe_activity=True).activity.values()) == expected


def test_cross_family_wildcard_never_creates_match(monkeypatch):
    rows = [
        tcp("::", family=socket.AF_INET6),
        tcp("127.0.0.1", peer=("127.0.0.2", 1234)),
    ]
    monkeypatch.setattr(inventory.sys, "platform", "win32")
    monkeypatch.setattr(inventory.psutil, "net_connections", lambda **kwargs: rows)
    monkeypatch.setattr(inventory, "read_owner", owner)
    assert list(inventory.collect(observe_activity=True).activity.values()) == [None]


def test_missing_established_peer_blocks_negative(monkeypatch):
    listener = tcp("127.0.0.1")
    established = tcp("127.0.0.1")
    established.status = psutil.CONN_ESTABLISHED
    monkeypatch.setattr(inventory.sys, "platform", "win32")
    monkeypatch.setattr(
        inventory.psutil, "net_connections", lambda **kwargs: [listener, established]
    )
    monkeypatch.setattr(inventory, "read_owner", owner)
    assert list(inventory.collect(observe_activity=True).activity.values()) == [None]


class FakeClock:
    value = 0.0
    wall = 1700000000.0

    def monotonic(self):
        return self.value

    def time(self):
        return self.wall + self.value

    def sleep(self, seconds):
        self.value += seconds


def endpoint(
    created=1699999900.0,
    *,
    protocol="tcp",
    address="0.0.0.0",
    scope=Scope.WILDCARD,
    port=5432,
    pid=11,
):
    return Endpoint(
        protocol,
        socket.AF_INET,
        address,
        port,
        pid,
        scope,
        Owner(
            OwnerStatus.VERIFIED,
            ProcessInfo(
                pid,
                created,
                "sample-server",
                "sensitive path",
                "sensitive account",
                12345,
            ),
        ),
    )


def snapshot(row=None, *, coverage="Available"):
    return Inventory(
        (row,) if row else (),
        FakeClock.wall,
        coverage,
        activity={row: 0} if row else {},
    )


def test_scheduler_skips_overrun_without_overlap():
    clock = FakeClock()

    def collector():
        clock.sleep(2.6)
        return snapshot()

    sampler = Sampler(collector, 1, 5, clock=clock)
    samples = list(sampler)
    assert [(row.slot, row.skipped) for row in samples] == [(0, 0), (2, 1)]
    assert sampler.finish("completed").trailing_gaps == 2


def test_failure_resets_baseline_and_restart_is_distinct():
    old = endpoint()
    new = endpoint(old.process.created + 5)
    data = iter(
        [snapshot(old), snapshot(coverage="Failed"), snapshot(old), snapshot(new)]
    )
    samples = list(Sampler(lambda: next(data), 1, 4, clock=FakeClock()))
    assert not samples[1].inventory.usable
    assert not samples[1].comparable and not samples[2].comparable
    assert (samples[3].appeared, samples[3].disappeared, samples[3].scope_changes) == (
        1,
        1,
        0,
    )


def test_scope_changes_between_comparable_samples():
    data = iter(
        [
            snapshot(endpoint()),
            snapshot(endpoint(address="127.0.0.1", scope=Scope.LOOPBACK)),
        ]
    )
    first, second = list(Sampler(lambda: next(data), 1, 2, clock=FakeClock()))
    assert not first.comparable
    assert (second.appeared, second.disappeared, second.scope_changes) == (1, 1, 1)
    assert second.new_endpoints[0].address == "127.0.0.1"
    assert second.missing_endpoints[0].address == "0.0.0.0"


def test_clock_step_during_collection_invalidates_negative_only():
    clock = FakeClock()
    row = endpoint()

    def adjusted():
        clock.wall -= 120
        return snapshot(row)

    (sample,) = list(Sampler(adjusted, 1, 0.5, clock=clock))
    assert sample.clock_changed
    assert sample.activity(row) is None
    assert sample.elapsed == 0


def test_resume_skips_poll_slots_without_replaying():
    class ResumeClock(FakeClock):
        def sleep(self, seconds):
            self.value += seconds + 3

    sampler = Sampler(snapshot, 1, 5, clock=ResumeClock())
    assert [(item.slot, item.skipped) for item in sampler] == [(0, 0), (4, 3)]
