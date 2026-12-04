import socket
from importlib.metadata import version

import pytest

from portsweep import cli
from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    Scope,
)


@pytest.fixture
def mock_inventory(monkeypatch):
    first = ProcessInfo(41, 120, "postgres", r"C:\demo\postgres.exe", "demo", 2048)
    second = ProcessInfo(42, 80, "python", None, None, 1024)
    first_owner = Owner(OwnerStatus.VERIFIED, first)
    second_owner = Owner(OwnerStatus.VERIFIED, second)
    rows = (
        Endpoint(
            "udp",
            socket.AF_INET,
            "0.0.0.0",
            53,
            None,
            Scope.WILDCARD,
            Owner(OwnerStatus.MISSING_PID),
        ),
        Endpoint(
            "tcp", socket.AF_INET, "127.0.0.1", 2000, 42, Scope.LOOPBACK, second_owner
        ),
        Endpoint(
            "tcp", socket.AF_INET, "192.0.2.2", 5432, 41, Scope.SPECIFIC, first_owner
        ),
        Endpoint("tcp", socket.AF_INET6, "::1", 5432, 42, Scope.LOOPBACK, second_owner),
        Endpoint("udp", socket.AF_INET6, "::", 65000, 41, Scope.WILDCARD, first_owner),
    )

    def collect(*, protocol=None, port=None, details=None):
        matching = tuple(
            row
            for row in rows
            if (port is None or port == row.port)
            and (protocol is None or protocol == row.protocol)
        )
        return Inventory(matching, 200, "Available")

    monkeypatch.setattr(cli, "collect", collect)
    monkeypatch.setenv("COLUMNS", "112")


def test_help_lists_implemented_commands(capsys):
    assert cli.main([]) == 0
    result = capsys.readouterr().out
    assert all(command in result for command in ("scan", "inspect", "doctor"))


def test_version_reports_installed_package(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"portsweep {version('portsweep')}"


@pytest.mark.parametrize(
    "args",
    [
        ["inspect"],
        ["inspect", "0"],
        ["inspect", "65536"],
        ["inspect", "80/http"],
        ["inspect", "::"],
        ["scan", "--tcp", "--udp"],
        ["scan", "--sort", "unknown"],
        ["report"],
    ],
)
def test_usage_errors(args, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2
    assert "error:" in capsys.readouterr().err


def test_summary_deduplicates_memory(mock_inventory, capsys):
    assert cli.main(["scan"]) == 0
    out = capsys.readouterr().out
    assert "TCP listeners: 3  UDP bindings: 2  Associated processes: 2" in out
    assert "Non-loopback: 3  Wildcard: 2  Unknown scope: 0  Unresolved owners: 1" in out
    assert "3.0 KiB (2/2 processes)" in out
    assert "whole processes" in out


@pytest.mark.parametrize(
    ("argument", "present", "absent"),
    [
        ("--tcp", "2000", "65000"),
        ("--udp", "65000", "2000"),
        ("--non-loopback", "65000", "2000"),
    ],
)
def test_scan_filters(argument, present, absent, mock_inventory, capsys):
    assert cli.main(["scan", argument]) == 0
    out = capsys.readouterr().out
    assert present in out
    assert absent not in out


@pytest.mark.parametrize(
    ("sort", "first", "second"),
    [
        ("port", "0.0.0.0", "127.0.0.1"),
        ("memory", "192.0.2.2", "127.0.0.1"),
        ("uptime", "127.0.0.1", "192.0.2.2"),
    ],
)
def test_scan_sort_order(sort, first, second, mock_inventory, capsys):
    assert cli.main(["scan", "--sort", sort]) == 0
    out = capsys.readouterr().out
    assert out.index(first) < out.index(second)
    if sort != "port":
        assert out.index("0.0.0.0") > out.index(second)


def test_inspect_shared_port_and_missing_fields(mock_inventory, capsys):
    assert cli.main(["inspect", "5432/TCP"]) == 0
    out = capsys.readouterr().out
    assert "192.0.2.2:5432" in out and "[::1]:5432" in out
    assert "PID: 41" in out and "PID: 42" in out
    assert "Service hint: PostgreSQL" in out and "conventional TCP port 5432" in out
    assert "Executable: unavailable" in out and "Owner: demo" in out


def test_empty_results_and_backend_failure(mock_inventory, capsys, monkeypatch):
    assert cli.main(["inspect", "65535"]) == 0
    assert "No visible endpoints match" in capsys.readouterr().out
    monkeypatch.setattr(
        cli, "collect", lambda **kwargs: Inventory((), 200, "Available")
    )
    assert cli.main(["scan"]) == 0
    assert "No visible endpoints match" in capsys.readouterr().out
    monkeypatch.setattr(cli, "collect", lambda **kwargs: Inventory((), 200, "Denied"))
    assert cli.main(["scan"]) == 1
    out = capsys.readouterr()
    assert not out.out
    assert "portsweep doctor" in out.err


@pytest.mark.parametrize("width", ["38", "72", "112"])
def test_width_color_and_terminal_control_handling(width, monkeypatch, capsys):
    process = ProcessInfo(42, 100, "[bold]x\x1b[2J\u202e", None, None, None)
    row = Endpoint(
        "tcp",
        socket.AF_INET6,
        "fe80::abc%12",
        443,
        42,
        Scope.SPECIFIC,
        Owner(OwnerStatus.VERIFIED, process),
    )
    monkeypatch.setattr(
        cli, "collect", lambda **kwargs: Inventory((row,), 200, "Available")
    )
    monkeypatch.setenv("COLUMNS", width)
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert cli.main(["scan", "--no-color"]) == 0
    out = capsys.readouterr().out
    assert "fe80::abc%12" in out
    assert "443" in out and "[bold]" in out
    assert "\x1b" not in out and "\u202e" not in out
    assert max(map(len, out.splitlines())) <= int(width)


def test_no_color_environment_overrides_force_color(
    mock_inventory, monkeypatch, capsys
):
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert cli.main(["scan"]) == 0
    assert "\x1b" not in capsys.readouterr().out


@pytest.mark.parametrize("width", ["38", "76"])
@pytest.mark.parametrize(
    ("metric", "value"), [("memory", "2.0 KiB"), ("uptime", "2m 0s")]
)
def test_sort_metric_visible_on_narrow_terminals(
    width, metric, value, mock_inventory, monkeypatch, capsys
):
    monkeypatch.setenv("COLUMNS", width)
    assert cli.main(["scan", "--sort", metric, "--no-color"]) == 0
    assert value in capsys.readouterr().out


def test_doctor_reports_restricted_platform_without_creating_state(
    monkeypatch, capsys, tmp_path
):
    expected = tmp_path / "PortSweep"
    monkeypatch.setattr(cli.diagnostics, "_state_directory", lambda: expected)
    monkeypatch.setattr(
        cli.diagnostics,
        "collect",
        lambda *, probe: Inventory((), 200, "Denied", ("Limited socket visibility.",)),
    )
    assert cli.main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "Socket collection: Denied" in out
    assert "Limited socket visibility" in out
    assert "History storage: SQLite" in out and "history.sqlite3" in out.replace(
        "\n", ""
    )
    assert not expected.exists()
