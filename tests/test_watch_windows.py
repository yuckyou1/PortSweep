import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from portsweep import storage

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows integration")


@pytest.fixture
def state():
    with TemporaryDirectory(prefix="portsweep-windows-test-") as directory:
        env = dict(os.environ, LOCALAPPDATA=directory, NO_COLOR="1", COLUMNS="110")
        yield env, Path(directory) / "PortSweep" / "history.sqlite3"


def run_cli(env, *args):
    return subprocess.run(
        [sys.executable, "-I", "-m", "portsweep", *args],
        env=env,
        check=True,
        capture_output=True,
        text=True,
        # Allow for interpreter startup on a busy runner. Watch duration is set by the CLI arguments.
        timeout=60,
    ).stdout


@pytest.mark.parametrize(
    "family,address", [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")]
)
def test_established_loopback_and_udp_history_across_processes(state, family, address):
    env, path = state
    with (
        socket.socket(family, socket.SOCK_STREAM) as listener,
        socket.socket(family, socket.SOCK_STREAM) as client,
        socket.socket(family, socket.SOCK_DGRAM) as udp,
    ):
        listener.bind((address, 0))
        listener.listen()
        client.connect(listener.getsockname())
        accepted, peer = listener.accept()
        with accepted:
            port = str(listener.getsockname()[1])
            udp.bind((address, 0))
            udp_port = str(udp.getsockname()[1])
            output = run_cli(
                env, "watch", "--tcp", "--port", port, "--duration", "0.1", "--record"
            )
            assert "TCP observed (1)" in output
            output = run_cli(env, "history", "--port", port, "--days", "7")
            assert "TCP activity observed" in output
            assert "1 with a match" in output
            output = run_cli(
                env,
                "watch",
                "--udp",
                "--port",
                udp_port,
                "--duration",
                "0.1",
                "--record",
            )
            assert "UDP not measured" in output
            output = run_cli(env, "history", "--port", udp_port)
            assert "UDP activity not measured" in output
            assert "Last TCP match" not in output
            with storage.open_history(path) as db:
                assert storage.database_status(db)["sessions"] == 2
                assert (
                    db.execute(
                        "SELECT count(*) FROM endpoint WHERE port=?", (peer[1],)
                    ).fetchone()[0]
                    == 0
                )


@contextmanager
def child_listener(port):
    code = """import os, socket, sys
with socket.socket() as listener:
    listener.bind(('127.0.0.1', int(sys.argv[1])))
    listener.listen()
    print(os.getpid(), listener.getsockname()[1], flush=True)
    sys.stdin.readline()
"""
    with subprocess.Popen(
        [sys.executable, "-I", "-c", code, str(port)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            pid, bound_port = child.stdout.readline().split()
            yield int(pid), bound_port
        finally:
            child.communicate(input="\n", timeout=10)


def test_restart_is_distinct_and_confirmed_prune_keeps_recent_instance(state):
    env, path = state
    with child_listener(0) as (first_pid, port):
        out = run_cli(
            env,
            "watch",
            "--port",
            port,
            "--tcp",
            "--duration",
            "1.2",
            "--interval",
            "1",
            "--record",
        )
        assert "No TCP match sampled" in out and "unused" not in out.lower()
    with child_listener(port) as (second_pid, _):
        run_cli(env, "watch", "--port", port, "--tcp", "--duration", "0.1", "--record")
    history = run_cli(env, "history", "--port", port)
    assert f"PID {first_pid}" in history and f"PID {second_pid}" in history
    assert "No TCP activity observed during available samples" in history
    assert "unused" not in history.lower()
    with storage.open_history(path, write=True) as db, db:
        ids = db.execute(
            "SELECT id, created FROM process_instance ORDER BY id"
        ).fetchall()
        assert len(ids) == 2 and ids[0]["created"] != ids[1]["created"]
        # Age the first fixture so pruning can be exercised without delaying the test.
        older_by = 40 * 86400
        db.execute("UPDATE sample SET utc=utc-? WHERE session_id=1", (older_by,))
        db.execute(
            "UPDATE session SET started=started-?, ended=ended-? WHERE id=1",
            (older_by, older_by),
        )
        assert storage.database_status(db)["observations"] == 3
    assert "Samples: 2" in run_cli(env, "storage", "prune", "--days", "30", "--dry-run")
    with storage.open_history(path) as db:
        assert storage.database_status(db)["observations"] == 3
    assert "Selected records pruned" in run_cli(
        env, "storage", "prune", "--days", "30", "--yes"
    )
    with storage.open_history(path) as db:
        (summary,) = storage.summaries(db, time.time() - 86400, int(port))
        assert summary["pid"] == second_pid
        assert storage.database_status(db)["observations"] == 1
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
