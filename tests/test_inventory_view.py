import socket
from dataclasses import replace

import pytest

from portsweep import cli
from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    Scope,
    sort_endpoints,
)
from portsweep.inventory_view import ScanFilters, ScanSummary, group_processes

MIB = 2**20


def endpoint(port, process=None, *, protocol="tcp", scope=Scope.LOOPBACK):
    address = "0.0.0.0" if scope == Scope.WILDCARD else "127.0.0.1"
    status = OwnerStatus.MISSING_PID if process is None else OwnerStatus.VERIFIED
    return Endpoint(
        protocol,
        socket.AF_INET,
        address,
        port,
        process.pid if process else None,
        scope,
        Owner(status, process),
    )


NODE = ProcessInfo(20, 50, "Node.EXE", None, None, 100 * MIB)


def test_grouping_counts_verified_instances_and_never_groups_unknown_owners():
    newer = replace(NODE, created=52, rss=140 * MIB)
    namesake = replace(NODE, pid=22, rss=None)
    denied = Owner(OwnerStatus.DENIED)
    rows = [
        endpoint(3000, NODE),
        endpoint(3001, NODE, protocol="udp"),
        endpoint(3002, newer),
        endpoint(3003, namesake),
        replace(endpoint(3004, NODE), owner=denied),
        replace(endpoint(3005, NODE), owner=denied),
    ]
    groups = group_processes(rows)
    assert [group.process for group in groups] == [NODE, newer, namesake, None, None]
    assert [len(group.endpoints) for group in groups] == [2, 1, 1, 1, 1]
    inventory = Inventory(tuple(rows), 100, "Partial")
    summary = ScanSummary.from_endpoints(inventory, rows)
    assert summary.verified == 3
    assert summary.unresolved == 2
    assert (summary.rss, summary.rss_known) == (240 * MIB, 2)
    assert (summary.observed, summary.matching, summary.tcp) == (6, 6, 5)


def test_filters_compose_without_treating_missing_metadata_as_evidence():
    matching = endpoint(3000, NODE, scope=Scope.WILDCARD)
    denied = replace(matching, owner=Owner(OwnerStatus.DENIED))
    rows = (
        matching,
        denied,
        endpoint(3000, NODE),
        replace(matching, protocol="udp"),
        endpoint(3000, replace(NODE, pid=21), scope=Scope.WILDCARD),
        endpoint(5173, NODE, scope=Scope.WILDCARD),
        endpoint(3000, replace(NODE, rss=None), scope=Scope.WILDCARD),
        endpoint(3000, replace(NODE, name="node-proxy"), scope=Scope.WILDCARD),
    )
    inventory = Inventory(rows, 100, "Available")
    filters = ScanFilters(
        protocol="tcp",
        non_loopback=True,
        process="nOdE",
        pid=20,
        port=3000,
        minimum_rss=100 * MIB,
        development=True,
    )
    assert filters.select(inventory) == [matching]
    assert denied in ScanFilters(pid=20).select(inventory)
    assert not ScanFilters(minimum_rss=100 * MIB + 1).select(inventory)
    assert (
        ScanFilters(development=True).select(
            Inventory((endpoint(3000), endpoint(5200, NODE)), 100, "Available")
        )
        == []
    )


def test_name_and_pid_sort_order_with_unknown_values():
    rows = [
        endpoint(1),
        endpoint(2, NODE),
        endpoint(3, replace(NODE, pid=21, name="Ant")),
        endpoint(4, replace(NODE, pid=7, name=None)),
    ]
    assert [row.port for row in sort_endpoints(rows, "name")] == [3, 2, 1, 4]
    assert [row.port for row in sort_endpoints(rows, "pid")] == [4, 2, 3, 1]


@pytest.mark.parametrize("compact", [False, True])
def test_grouped_cli_sorts_and_bounds_large_groups(compact, monkeypatch, capsys):
    rows = [endpoint(2000, replace(NODE, pid=8, name="First"))]
    rows += [endpoint(port, NODE) for port in range(3000, 3012)]
    rows += [endpoint(3100, NODE, protocol="udp", scope=Scope.WILDCARD)]
    inventory = Inventory(
        tuple(rows), 100, "Partial", ("Restricted sockets may be omitted.",)
    )
    monkeypatch.setattr(cli, "collect", lambda **kwargs: inventory)
    monkeypatch.setenv("COLUMNS", "104")
    args = ["scan", "--group", "process", "--sort", "endpoints", "--no-color"]
    if compact:
        args.append("--compact")
    assert cli.main(args) == 0
    output = capsys.readouterr().out
    assert output.index("Node.EXE / PID 20 / 13 endpoints") < output.index(
        "First / PID 8"
    )
    assert "TCP 3000, 3001, 3002, 3003 +8 more ports" in output
    assert "UDP 3100" in output and "Wildcard 1" in output
    assert "Node.js application" in output
    assert "portsweep scan --pid PID" in output
    assert ("+12 more" if compact else "+10 more") in output
    assert "200.0 MiB (2/2 processes)" in output
    assert "Socket visibility: partial." in output
    assert "Restricted sockets may be omitted." in output


def test_new_filters_use_one_collection_and_report_full_observed_count(
    monkeypatch, capsys
):
    inventory = Inventory(
        (
            endpoint(3000, NODE, scope=Scope.WILDCARD),
            endpoint(3000, NODE, protocol="udp", scope=Scope.WILDCARD),
            endpoint(3001),
        ),
        100,
        "Available",
    )
    calls = []

    def collect(**kwargs):
        calls.append(kwargs)
        return inventory

    monkeypatch.setattr(cli, "collect", collect)
    monkeypatch.setenv("COLUMNS", "104")
    assert (
        cli.main(
            [
                "scan",
                "--compact",
                "--tcp",
                "--non-loopback",
                "--pid",
                "20",
                "--port",
                "3000",
                "--process",
                "node",
                "--min-memory",
                "100",
                "--dev",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert calls == [{"details": True}]
    assert "Observed endpoints: 3  Matching endpoints: 1" in output
    assert (
        "TCP listeners: 1  UDP bindings: 0  Associated processes: 1 (verified)"
        in output
    )
    assert "0.0.0.0:3000" in output and "3001" not in output


def test_narrow_compact_groups_escape_names_and_keep_unresolved_owner(
    monkeypatch, capsys
):
    bad_name = replace(NODE, name="[bold]node\x1b[2J\u202e")
    denied = replace(endpoint(3003, NODE), owner=Owner(OwnerStatus.DENIED))
    inventory = Inventory((endpoint(3000, bad_name), denied), 100, "Partial")
    monkeypatch.setattr(cli, "collect", lambda **kwargs: inventory)
    monkeypatch.setenv("COLUMNS", "36")
    assert cli.main(["scan", "--group", "process", "--compact", "--no-color"]) == 0
    output = capsys.readouterr().out
    assert "[bold]node" in output and "\x1b" not in output and "\u202e" not in output
    assert "Access denied" in output.replace("\n", " ")
    assert "Unresolved owners: 1" in output
    assert max(map(len, output.splitlines())) <= 36


@pytest.mark.parametrize(
    "args",
    [
        ("--process", " "),
        ("--min-memory", "-1"),
        ("--min-memory", "nan"),
        ("--min-memory", "inf"),
        ("--pid", "0"),
        ("--port", "3000/tcp"),
        ("--sort", "endpoints"),
        ("--group", "name"),
    ],
)
def test_new_scan_arguments_reject_invalid_values(args, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["scan", *args])
    assert exc.value.code == 2
    assert "error:" in capsys.readouterr().err
