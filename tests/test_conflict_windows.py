import json
import socket
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import replace

import pytest
from test_management_windows import (
    disposable,
)
from test_management_windows import (
    interactive_management_session as interactive_management_session,
)
from test_watch_windows import state as state

from portsweep import cli, management, management_cli

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows native conflict resolution integration"
)

HTTP_CHILD = """
import http.server, socket, sys, threading
with http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler) as server:
    with socket.socket(type=socket.SOCK_DGRAM) as udp:
        udp.bind(("127.0.0.1", 0))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(server.server_port, udp.getsockname()[1], flush=True)
        sys.stdin.readline()
        server.shutdown()
        thread.join(timeout=3)
"""


@contextmanager
def disposable_http():
    with subprocess.Popen(
        [sys._base_executable, "-I", "-c", HTTP_CHILD],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            port, udp = child.stdout.readline().split()
            yield child, port, udp
        finally:
            if child.poll() is None:
                try:
                    child.communicate(input="\n", timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.communicate(timeout=5)


def test_live_http_conflict_workflow(state, monkeypatch, capsys):
    env, _ = state
    monkeypatch.setenv("LOCALAPPDATA", env["LOCALAPPDATA"])
    monkeypatch.setenv("COLUMNS", "110")
    with disposable_http() as (child, port, udp), disposable() as (unrelated, _, _):
        assert cli.main(["check", port, "--address", "127.0.0.1"]) == 1
        assert f"PID {child.pid}" in capsys.readouterr().out
        # Retain a bound TCP socket that is not listening. Passive checks can
        # correctly leave its occupation unobserved.
        with socket.socket() as unobserved:
            unobserved.bind(("127.0.0.1", 0))
            spare = str(unobserved.getsockname()[1])
            assert cli.main(["check", port, spare, "--json"]) == 1
            doc = json.loads(capsys.readouterr().out)
            assert [(row["port"], row["status"]) for row in doc["assessments"]] == [
                (int(port), "observed_binding"),
                (int(spare), "no_matching_binding"),
            ]
            assert doc["assessments"][0]["bindings"][0]["pid"] is None
        assert (
            cli.main(["check", udp, "--udp", "--json", "--include-local-identifiers"])
            == 1
        )
        result = json.loads(capsys.readouterr().out)
        assert result["protocol"] == "udp"
        assert result["assessments"][0]["bindings"][0]["pid"] == child.pid
        assert cli.main(["free", port, "--suggest"]) == 0
        candidates = capsys.readouterr().out.splitlines()[0]
        assert str(port) not in candidates.split(": ", 1)[1].split(", ")
        args = ["free", port, "--pid", str(child.pid), "--no-color"]
        assert cli.main([*args, "--dry-run"]) == 0
        preview = capsys.readouterr().out
        assert f"TCP 127.0.0.1:{port}" in preview and f"UDP 127.0.0.1:{udp}" in preview
        assert child.poll() is None
        monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
        responses = iter(("p", ""))
        monkeypatch.setattr(management_cli, "_read", lambda _: next(responses))
        assert cli.main(args) == 0
        assert "Cancelled" in capsys.readouterr().out and child.poll() is None
        responses = iter(("p", "yes"))
        assert cli.main(args) == 0
        result = capsys.readouterr().out
        assert (
            "Original process exited. The requested bindings are no longer observed."
            in result
        )
        assert f"{port}/tcp" in result and f"{udp}/udp" in result
        assert child.wait(timeout=5) is not None and unrelated.poll() is None
        assert cli.main(["check", port, "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["status"] == "no_matching_binding"


def test_live_free_does_not_signal_after_identity_changes(state, monkeypatch, capsys):
    env, _ = state
    monkeypatch.setenv("LOCALAPPDATA", env["LOCALAPPDATA"])
    monkeypatch.setenv("COLUMNS", "110")
    with disposable_http() as (child, port, _):
        before = management.snapshot()
        changed = replace(
            before,
            endpoints=tuple(
                replace(
                    row,
                    owner=replace(
                        row.owner,
                        process=replace(row.process, created=row.process.created + 1),
                    ),
                )
                if row.pid == child.pid and row.process is not None
                else row
                for row in before.endpoints
            ),
        )
        snapshots = iter((before, changed))
        monkeypatch.setattr(management, "snapshot", lambda: next(snapshots))
        responses = iter(("p", "yes"))
        monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
        monkeypatch.setattr(management_cli, "_read", lambda _: next(responses))
        assert cli.main(["free", port, "--pid", str(child.pid)]) == 1
        result = capsys.readouterr()
        assert (
            "identity changed" in result.err
            and "Termination requested" not in result.out
        )
        assert child.poll() is None
