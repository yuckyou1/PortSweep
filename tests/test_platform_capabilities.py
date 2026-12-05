import os
import select
import signal
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import replace

import pytest
from test_monitor import endpoint

from portsweep import docker, management, projects, snapshot_store, storage
from portsweep.inventory import Inventory
from portsweep.local_fs import UnsafePath

CHILD = """
import socket, sys
with socket.socket() as listener:
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    print(listener.getsockname()[1], flush=True)
    sys.stdin.readline()
"""


@contextmanager
def disposable_listener():
    with subprocess.Popen(
        [sys._base_executable, "-I", "-u", "-c", CHILD],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            ready, _, _ = select.select([child.stdout], [], [], 15)
            assert ready, "The disposable Linux listener did not start"
            yield child, int(child.stdout.readline())
        finally:
            if child.poll() is None:
                try:
                    child.communicate(input="\n", timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.communicate(timeout=5)


@pytest.mark.skipif(
    sys.platform != "linux", reason="native Linux pidfd capability check"
)
@pytest.mark.parametrize("force", [False, True], ids=["sigterm", "sigkill"])
def test_linux_native_user_scope_management(force):
    if os.getuid() == 0:
        pytest.skip("Linux process management requires a non-root user")
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        pytest.skip("The Linux runtime does not expose stable pidfd operations")
    with disposable_listener() as (child, port):
        request = management.Request(port, "tcp")
        plan = management.prepare(management.snapshot(), (request,), child.pid)
        try:
            with management.pin(plan):
                pass
        except management.ActionError as exc:
            if "verified Linux user scope" in str(exc):
                assert child.poll() is None
                pytest.skip(
                    "Runner child lacks a verified Linux user scope; management refused"
                )
            raise

        replaced_identity = replace(plan.target, created=plan.target.created + 1)
        with pytest.raises(management.ActionError, match="identity changed"):
            with management.pin(replace(plan, target=replaced_identity)):
                pytest.fail("A stale Linux process identity was accepted")

        def cancel():
            raise management.ActionError("Authorization cancelled")

        with management.pin(plan) as process:
            with pytest.raises(management.ActionError, match="impact changed"):
                management.execute(
                    replace(plan, affected=()), process, force=force, timeout=5
                )
            with pytest.raises(management.ActionError, match="Authorization cancelled"):
                management.execute(
                    plan, process, force=force, timeout=5, before_signal=cancel
                )
            assert child.poll() is None
            outcome = management.execute(plan, process, force=force, timeout=5)
        assert child.wait(timeout=5) == -(signal.SIGKILL if force else signal.SIGTERM)
        assert not outcome.bindings and outcome.status in {"released", "unverified"}
        assert not any(request.matches(row) for row in management.snapshot().endpoints)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS platform restriction check")
def test_macos_unsupported_capabilities_fail_closed(tmp_path):
    observed = endpoint(pid=2_000_000_000)
    frame = Inventory((observed,), observed.process.created + 1, "Available")
    plan = management.prepare(
        frame, (management.Request(observed.port, observed.protocol),)
    )
    with pytest.raises(management.ActionError, match="stable process backend"):
        with management.pin(plan):
            pytest.fail("macOS unexpectedly opened a process-action backend")
    with pytest.raises(UnsafePath, match="local filesystem could not be verified"):
        projects.Attributor(tmp_path.resolve())
    with pytest.raises(docker.DockerError, match="supported local"):
        docker._local_endpoint("unix:///var/run/docker.sock", None)
    database = tmp_path / "history.sqlite3"
    with pytest.raises(storage.StorageError, match="verified"):
        with snapshot_store.local_path(database):
            pytest.fail("macOS unexpectedly allowed named snapshot storage")
    assert not database.exists()
