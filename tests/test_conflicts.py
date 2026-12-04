import json
import socket
from dataclasses import replace

import pytest

from portsweep import cli, conflict_cli
from portsweep.conflicts import PortView, Status, parse_address
from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    classify_address,
)


def binding(address="127.0.0.1", *, port=3000, protocol="tcp", pid=41, name="node"):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    address, scope = classify_address(address, family)
    process = ProcessInfo(
        pid, 10.0, name, r"C:\private\demo.exe", "private-account", 1024
    )
    return Endpoint(
        protocol,
        family,
        address,
        port,
        pid,
        scope,
        Owner(OwnerStatus.VERIFIED, process),
    )


def inventory(*rows, coverage="Available"):
    return Inventory(
        rows,
        20.0,
        coverage,
        ("Restricted sockets may be omitted.",) if coverage == "Partial" else (),
    )


@pytest.mark.parametrize(
    ("bound", "requested", "status"),
    [
        ("0.0.0.0", "127.0.0.1", Status.OBSERVED),
        ("127.0.0.1", "0.0.0.0", Status.OBSERVED),
        ("127.0.0.1", "127.0.0.2", Status.CLEAR),
        ("192.0.2.8", "127.0.0.1", Status.CLEAR),
        ("::", "::1", Status.OBSERVED),
        ("::", "127.0.0.1", Status.AMBIGUOUS),
        ("127.0.0.1", "::", Status.AMBIGUOUS),
        ("::1", "127.0.0.1", Status.CLEAR),
        ("::ffff:127.0.0.1", "127.0.0.1", Status.OBSERVED),
        ("0.0.0.0", "::ffff:127.0.0.1", Status.OBSERVED),
        ("fe80::1%7", "fe80::1%07", Status.OBSERVED),
        ("fe80::1%7", "fe80::1%8", Status.CLEAR),
        ("fe80::1%eth0", "fe80::1%7", Status.AMBIGUOUS),
        ("fe80::1", "fe80::1%7", Status.AMBIGUOUS),
        ("fe80::1", "fe80::1", Status.AMBIGUOUS),
        ("::", "fe80::1%7", Status.OBSERVED),
        ("unknown", "127.0.0.1", Status.AMBIGUOUS),
    ],
)
def test_passive_address_matching(bound, requested, status):
    view = PortView(inventory(binding(bound)), "tcp", parse_address(requested))
    assert view.assess(3000).status == status


def test_shared_owners_are_ambiguous_but_missing_pid_does_not_hide_single_bind():
    first = binding()
    unknown = replace(first, pid=None, owner=Owner(OwnerStatus.MISSING_PID))
    assert (
        PortView(inventory(first, binding(pid=42)), "tcp").assess(3000).status
        == Status.AMBIGUOUS
    )
    assert (
        PortView(inventory(first, unknown), "tcp").assess(3000).status
        == Status.AMBIGUOUS
    )
    assert PortView(inventory(unknown), "tcp").assess(3000).status == Status.OBSERVED
    assert (
        PortView(inventory(first, binding("127.0.0.2")), "tcp").assess(3000).status
        == Status.OBSERVED
    )


@pytest.mark.parametrize(
    ("coverage", "expected", "code"),
    [
        ("Available", "no_matching_binding", 0),
        ("Partial", "insufficient_visibility", 3),
        ("Denied", "insufficient_visibility", 3),
        ("Unsupported", "unsupported_assessment", 3),
        ("Failed", "operational_failure", 2),
    ],
)
def test_check_status_and_exit_codes(coverage, expected, code, monkeypatch, capsys):
    monkeypatch.setattr(
        conflict_cli, "collect", lambda **kwargs: inventory(coverage=coverage)
    )
    assert cli.main(["check", "3000", "--json"]) == code
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["status"] == expected
    assert payload["coverage"]["status"] == coverage.lower()
    assert payload["assessments"][0]["status"] == expected
    assert bool(captured.err) is (coverage == "Failed")


def test_multi_port_check_uses_one_collection_and_preserves_exit_precedence(
    monkeypatch, capsys
):
    calls = []

    def collect(**kwargs):
        calls.append(kwargs)
        return inventory(
            binding("::", port=3000),
            binding(port=5432),
            binding(port=6379, protocol="udp"),
            coverage="Partial",
        )

    monkeypatch.setattr(conflict_cli, "collect", collect)
    options = [
        "check",
        "3000",
        "5432",
        "6379",
        "5432",
        "--json",
        "--address",
        "127.0.0.1",
    ]
    assert cli.main(options) == 1
    assert calls == [
        {"protocol": "tcp", "ports": frozenset({3000, 5432, 6379}), "details": False}
    ]
    result = json.loads(capsys.readouterr().out)
    assert result["schema_version"] == 1 and result["requested_address"] == "127.0.0.1"
    assert result["status"] == "observed_binding" and result["exit_code"] == 1
    assert [item["port"] for item in result["assessments"]] == [3000, 5432, 6379]
    assert [item["status"] for item in result["assessments"]] == [
        "ambiguous_conflict",
        "observed_binding",
        "insufficient_visibility",
    ]
    assert result["assessments"][0]["bindings"][0]["relation"] == "possible"


@pytest.mark.parametrize("identifiers", [False, True])
def test_check_json_redacts_identifiers_by_default(identifiers, monkeypatch, capsys):
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setattr(conflict_cli, "collect", lambda **kwargs: inventory(binding()))
    args = ["check", "3000", "--json"]
    if identifiers:
        args.append("--include-local-identifiers")
    assert cli.main(args) == 1
    out = capsys.readouterr().out
    assert "\x1b" not in out and "private" not in out
    doc = json.loads(out)
    assert doc["local_identifiers_included"] is identifiers
    (row,) = doc["assessments"][0]["bindings"]
    assert row["pid"] == (41 if identifiers else None)
    assert row["address"] == ("127.0.0.1" if identifiers else None)
    assert row["process_name"] == ("node" if identifiers else None)


@pytest.mark.parametrize(
    "args",
    [
        ["check"],
        ["check", "0"],
        ["check", "65536"],
        ["check", "3000/tcp"],
        ["check", "3000", "--address", "localhost"],
        ["check", "3000", "--address", "[::1]"],
        ["check", "3000", "--address", "fe80::1%a\x1b"],
        ["check", "3000", "--address", "::%7"],
        ["check", "3000", "--tcp", "--udp"],
        ["check", "3000", "--include-local-identifiers"],
        ["check", *(["3000"] * 257)],
        ["free", "3000", "--suggest", "--count", "0"],
        ["free", "3000", "--suggest", "--count", "11"],
        ["free", "3000", "--suggest", "--range", "50-500"],
        ["free", "3000", "--suggest", "--range", "3200-3100"],
        ["free", "3000", "--suggest", "--range", "3000-4024"],
        ["free", "3000", "--suggest", "--range", "3000/udp-3001"],
        ["free", "3000", "--range", "3000-3001"],
        ["free", "3000", "--address", "127.0.0.1"],
        ["free", "3000", "--suggest", "--pid", "42"],
        ["free", "3000", "--yes"],
    ],
)
def test_invalid_arguments_exit_two(args, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2
    assert "error:" in capsys.readouterr().err


def test_candidates_exclude_direct_and_possible_matches_and_bound_output():
    view = PortView(
        inventory(
            binding(port=3000),
            binding(port=3001),
            binding("::", port=3002),
            binding("127.0.0.2", port=3003),
            binding(port=3004, protocol="udp"),
            coverage="Partial",
        ),
        "tcp",
        parse_address("127.0.0.1"),
    )
    assert view.candidates(3000, (3000, 3010), 3) == [3003, 3004, 3005]
    assert len(view.candidates(65535, count=10)) == 10
    assert view.candidates(22, count=1) == [1024]
    assert not PortView(inventory(coverage="Denied"), "tcp").candidates(3000)


def test_checks_and_suggestions_collect_passively(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("passive operation attempted network activity")

    for name in ("bind", "connect", "connect_ex", "listen", "send", "sendto"):
        monkeypatch.setattr(socket.socket, name, forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(
        conflict_cli,
        "collect",
        lambda **kwargs: inventory(binding(), binding(port=3001)),
    )
    assert cli.main(["check", "3000", "--address", "127.0.0.1"]) == 1
    assert "PID 41 / node / Verified" in capsys.readouterr().out
    assert (
        cli.main(["free", "3000", "--suggest", "--range", "3000-3004", "--count", "2"])
        == 0
    )
    out = capsys.readouterr().out
    assert "Candidate ports (TCP): 3002, 3003" in out
    assert "unreserved" in out and "OS port exclusions" in out
