import json
import subprocess
import sys
from contextlib import contextmanager

import pytest

from portsweep import cli, snapshot_cli, snapshot_store, storage

pytestmark = pytest.mark.skipif(
    sys.platform not in ("win32", "linux"),
    reason="Windows and Linux socket and identity fixture",
)

_SERVER = """
import socket, sys
with socket.socket() as tcp, socket.socket(type=socket.SOCK_DGRAM) as udp:
    tcp.bind(("127.0.0.1", int(sys.argv[1])))
    tcp.listen()
    port = tcp.getsockname()[1]
    udp.bind(("127.0.0.1", int(sys.argv[2])))
    udp_port = udp.getsockname()[1]
    print(port, udp_port, flush=True)
    if sys.stdin.readline().strip() == "wildcard":
        udp.close()
        # The socket has no receive loop and sends no traffic.
        with socket.socket(type=socket.SOCK_DGRAM) as passive:
            passive.bind(("0.0.0.0", udp_port))
            print("bound", flush=True)
            sys.stdin.readline()
"""


@contextmanager
def disposable(tcp=0, udp=0):
    with subprocess.Popen(
        [sys._base_executable, "-I", "-c", _SERVER, str(tcp), str(udp)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            tcp_port, udp_port = map(int, child.stdout.readline().split())
            yield child, tcp_port, udp_port
        finally:
            if child.poll() is None:
                try:
                    child.communicate(input="\n", timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.communicate(timeout=5)


@pytest.fixture
def path(tmp_path, monkeypatch):
    state = tmp_path / "profile" / "history.sqlite3"
    monkeypatch.setattr(snapshot_cli, "_state_path", lambda: state)
    return state


def save(name, capsys):
    assert cli.main(["snapshot", "save", name, "--no-color"]) == 0
    capsys.readouterr()


def diff(capsys, *names):
    code = cli.main(["diff", *names, "--json"])
    result = json.loads(capsys.readouterr().out)
    inconclusive = (
        not result["coverage"]["comparable_socket_visibility"]
        or result["summary"]["inconclusive_ownership"]
    )
    assert code == (5 if inconclusive else 0)
    return result


def relevant(result, tcp, udp):
    return {
        (
            (row["after"] or row["before"])["port"],
            (row["after"] or row["before"])["protocol"],
        ): row
        for row in result["changes"]
        if (
            (row["after"] or row["before"])["port"],
            (row["after"] or row["before"])["protocol"],
        )
        in ((tcp, "tcp"), (udp, "udp"))
    }


def test_live_stack_start_and_stop_reports_only_observations(path, capsys):
    save("before", capsys)
    with disposable() as (child, tcp, udp):
        save("running", capsys)
        result = relevant(diff(capsys, "before"), tcp, udp)
        assert {(tcp, "tcp"), (udp, "udp")} <= result.keys()
        assert {row["classification"] for row in result.values()} == {"newly_observed"}
        with storage.open_history(path) as db:
            current = snapshot_store.lookup(db, "running")
        matched = [
            row
            for row in current.bindings
            if row.key.port in (tcp, udp)
            and any(owner.pid == child.pid for owner in row.owners)
        ]
        assert {row.key.slot for row in matched} == {(tcp, "tcp"), (udp, "udp")}
        assert len(set.union(*(set(row.identities) for row in matched))) == 1
    document = diff(capsys, "running")
    result = relevant(document, tcp, udp)
    assert len(result) == 2
    assert all(
        row["classification"] == "not_observed_in_target" for row in result.values()
    )
    expected = (
        "comparable_socket_visibility"
        if document["coverage"]["comparable_socket_visibility"]
        else "limited_socket_visibility"
    )
    assert all(row["evidence"] == expected for row in result.values())


def test_live_same_process_rebinds_passive_udp_socket(path, capsys):
    with disposable() as (child, tcp, udp):
        save("loopback", capsys)
        child.stdin.write("wildcard\n")
        child.stdin.flush()
        assert child.stdout.readline().strip() == "bound"
        save("wildcard", capsys)
        result = diff(capsys, "loopback", "wildcard")
        transitions = [
            row
            for row in result["changes"]
            if (row["after"] or row["before"])["port"] == udp
            and (row["after"] or row["before"])["protocol"] == "udp"
        ]
        if sys.platform == "win32":
            (transition,) = transitions
            assert transition["classification"] == "binding_address_changed"
            assert "potentially_broader_local_binding" in transition["flags"]
            assert transition["before"]["binding_scope"] == "Loopback"
            assert transition["after"]["binding_scope"] == "Wildcard"
        else:
            assert {row["classification"] for row in transitions} == {
                "newly_observed",
                "not_observed_in_target",
            }
        assert any("external reachability" in note for note in result["limitations"])


def test_live_same_port_new_process_instance_without_restart_claim(path, capsys):
    with disposable() as (first, tcp, udp):
        save("first", capsys)
    with disposable(tcp) as (second, again, _):
        assert first.pid != second.pid and again == tcp
        save("second", capsys)
        result = relevant(diff(capsys, "first", "second"), tcp, udp)
        assert result[(tcp, "tcp")]["classification"] == "process_instance_changed"
        assert "restart" not in json.dumps(result[(tcp, "tcp")])
        assert second.poll() is None
