import subprocess
import sys
from contextlib import ExitStack, contextmanager
from dataclasses import replace

import pytest
from test_watch_windows import run_cli
from test_watch_windows import state as state

from portsweep import cli, management, management_cli
from portsweep.windows_process import WindowsAPI

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows native process-handle integration"
)

CHILD = """
import socket, sys
with socket.socket() as tcp, socket.socket(type=socket.SOCK_DGRAM) as udp:
    tcp.bind(('127.0.0.1', int(sys.argv[1])))
    tcp.listen()
    udp.bind(('127.0.0.1', 0))
    print(tcp.getsockname()[1], udp.getsockname()[1], flush=True)
    sys.stdin.readline()
"""


@pytest.fixture(autouse=True)
def interactive_management_session():
    api = WindowsAPI()
    try:
        api.verify_owner(api.current())
    except management.ActionError as exc:
        if any(
            reason in str(exc)
            for reason in (
                "outside the caller's interactive Windows session",
                "does not have an interactive Windows logon token",
                "has a Windows service logon token",
            )
        ):
            pytest.skip(
                "Windows management requires an interactive, non-service session"
            )
        raise


@contextmanager
def disposable(port=0):
    # Use the real interpreter, so Popen.pid is also the socket owner.
    with subprocess.Popen(
        [sys._base_executable, "-I", "-c", CHILD, str(port)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            tcp, udp = child.stdout.readline().split()
            yield child, tcp, udp
        finally:
            if child.poll() is None:
                try:
                    child.communicate(input="\n", timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.communicate(timeout=5)


def test_live_kill_dry_run_decline_and_authorized_release(state, monkeypatch, capsys):
    env, _ = state
    monkeypatch.setenv("LOCALAPPDATA", env["LOCALAPPDATA"])
    with disposable() as (child, tcp, udp), disposable() as (unrelated, _, _):
        args = ["kill", tcp, "--tcp", "--pid", str(child.pid), "--no-color"]
        preview = run_cli(env, *args, "--dry-run")
        assert f"127.0.0.1:{tcp}" in preview and f"127.0.0.1:{udp}" in preview
        assert "Windows termination is immediate" in preview
        assert child.poll() is None
        monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
        monkeypatch.setattr(management_cli, "_read", lambda _: "")
        assert cli.main(args) == 0 and child.poll() is None
        assert "Cancelled" in capsys.readouterr().out
        output = run_cli(env, *args, "--yes")
        assert "Termination requested" in output
        assert "requested bindings are no longer observed" in output
        assert f"{tcp}/tcp" in output and f"{udp}/udp" in output
        assert child.wait(timeout=5) is not None and unrelated.poll() is None


def test_live_identity_change_aborts_before_action(state, monkeypatch, capsys):
    env, _ = state
    monkeypatch.setenv("LOCALAPPDATA", env["LOCALAPPDATA"])
    with disposable() as (child, tcp, _):
        live = management.snapshot()
        changed = replace(
            live,
            endpoints=tuple(
                replace(
                    row,
                    owner=replace(
                        row.owner,
                        process=replace(row.process, created=row.process.created + 1),
                    ),
                )
                if row.pid == child.pid
                else row
                for row in live.endpoints
            ),
        )
        observations = iter((live, changed))
        monkeypatch.setattr(management, "snapshot", lambda: next(observations))
        assert cli.main(["kill", tcp, "--tcp", "--pid", str(child.pid), "--yes"]) == 1
        result = capsys.readouterr()
        assert (
            "identity changed" in result.err
            and "Termination requested" not in result.out
        )
        assert child.poll() is None


def test_live_cleanup_acts_only_on_selected_instance(state, monkeypatch, capsys):
    env, _ = state
    monkeypatch.setenv("LOCALAPPDATA", env["LOCALAPPDATA"])
    with disposable() as (chosen, tcp, _), disposable() as (other, other_port, _):
        for port in (tcp, other_port):
            run_cli(
                env,
                "watch",
                "--tcp",
                "--port",
                port,
                "--record",
                "--duration",
                "2.4",
                "--interval",
                "1",
            )
        args = [
            "cleanup",
            "--min-samples",
            "2",
            "--min-span",
            "1",
            "--max-age",
            "60",
            "--no-color",
        ]
        preview = run_cli(env, *args)
        assert "Preview only" in preview
        assert str(chosen.pid) in preview and str(other.pid) in preview
        assert chosen.poll() is None and other.poll() is None
        monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
        prompts = iter((str(chosen.pid), "yes"))
        monkeypatch.setattr(management_cli, "_read", lambda _: next(prompts))
        assert cli.main(args) == 0
        result = capsys.readouterr()
        assert f"PID {chosen.pid} outcome" in result.out
        assert f"PID {other.pid} outcome" not in result.out
        assert chosen.wait(timeout=5) is not None and other.poll() is None


def test_live_rebind_after_action_reports_replacement():
    with ExitStack() as stack:
        child, port, _ = stack.enter_context(disposable())
        request = management.Request(int(port), "tcp")
        plan = management.prepare(management.snapshot(), (request,), child.pid)

        def rebind():
            assert child.wait(timeout=5) is not None
            new, _, _ = stack.enter_context(disposable(int(port)))
            assert new.pid != child.pid

        with management.pin(plan) as handle:
            outcome = management.execute(
                plan, handle, force=False, timeout=5, on_sent=rebind
            )
        assert outcome.status == "still_bound" and outcome.possible_restart
        assert any(
            row.pid != child.pid and row.port == int(port) for row in outcome.bindings
        )


def test_live_rapid_restarts_never_inherit_the_pinned_action():
    with ExitStack() as stack:
        original, port, _ = stack.enter_context(disposable())
        request = management.Request(int(port), "tcp")
        plan = management.prepare(management.snapshot(), (request,), original.pid)
        with management.pin(plan) as handle:
            original.communicate(input="\n", timeout=5)
            for _ in range(3):
                with disposable(int(port)) as (replacement, _, _):
                    with pytest.raises(management.AlreadyExited):
                        management.execute(plan, handle, force=True, timeout=1)
                    assert replacement.poll() is None
