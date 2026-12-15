import signal
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_monitor import FakeClock, endpoint

from portsweep import linux_process
from portsweep import management as mgmt
from portsweep.inventory import Inventory, Owner, OwnerStatus
from portsweep.linux_process import LinuxProcess
from portsweep.linux_process import open_process as open_linux_process
from portsweep.windows_process import (
    PROTECTION_LEVEL_NONE,
    WAIT_TIMEOUT,
    WindowsProcess,
)


def inventory(*rows, coverage="Available"):
    return Inventory(rows, FakeClock.wall, coverage)


def prepare(*rows, protocol=None, pid=None):
    return mgmt.prepare(inventory(*rows), (mgmt.Request(5432, protocol),), pid)


class Handle:
    def __init__(self, *, exited=False, timeout=False):
        self.exited = exited
        self.timeout = timeout
        self.signals = []
        self.verifications = 0

    def wait(self, seconds):
        return self.exited if not seconds else not self.timeout

    def terminate(self, force):
        self.signals.append(force)

    def verify(self):
        self.verifications += 1


def test_different_owners_require_explicit_selection():
    tcp, udp = endpoint(), endpoint(protocol="udp", pid=12)
    with pytest.raises(mgmt.ActionError, match="Multiple owners"):
        prepare(tcp, udp)
    assert prepare(tcp, udp, protocol="tcp").target.pid == tcp.pid
    assert prepare(tcp, udp, protocol="udp").target.pid == udp.pid
    assert prepare(tcp, udp, pid=udp.pid).target.pid == udp.pid
    with pytest.raises(mgmt.ActionError, match="not a uniquely verified owner"):
        prepare(tcp, udp, pid=52)


def test_shared_tcp_port_retains_both_owners_in_the_approved_footprint():
    selected, peer = endpoint(), endpoint(pid=81)
    with pytest.raises(mgmt.ActionError, match="Multiple owners"):
        prepare(selected, peer, protocol="tcp")
    plan = prepare(selected, peer, protocol="tcp", pid=selected.pid)
    assert plan.affected == (selected,)
    assert {owner[-2] for owner in plan.owners} == {selected.pid, peer.pid}


def test_indexed_requests_preserve_wildcard_protocol_and_exact_ownership():
    tcp = endpoint()
    udp = endpoint(protocol="udp", pid=tcp.pid)
    plan = mgmt.prepare(
        inventory(tcp, udp),
        (mgmt.Request(tcp.port), mgmt.Request(tcp.port, "udp")),
        tcp.pid,
    )
    assert plan.affected == (tcp, udp)
    with pytest.raises(mgmt.ActionError, match="no longer owns every"):
        mgmt.prepare(
            inventory(tcp),
            (mgmt.Request(tcp.port), mgmt.Request(tcp.port, "udp")),
            tcp.pid,
        )


def test_partial_requires_pid_on_linux(monkeypatch):
    row = endpoint()
    monkeypatch.setattr(mgmt.sys, "platform", "linux")
    with pytest.raises(mgmt.ActionError, match="partial"):
        mgmt.prepare(inventory(row, coverage="Partial"), (mgmt.Request(row.port),))
    assert (
        mgmt.prepare(
            inventory(row, coverage="Partial"), (mgmt.Request(row.port),), row.pid
        ).target.pid
        == row.pid
    )


def test_unresolved_owner_and_shared_impact_fail_closed():
    row = endpoint()
    unresolved = replace(endpoint(pid=81), owner=Owner(OwnerStatus.DENIED))
    with pytest.raises(mgmt.ActionError, match="ownership is unresolved"):
        prepare(row, unresolved, pid=row.pid)
    extra = endpoint(port=9000)
    unknown_other_port = replace(unresolved, port=9000)
    with pytest.raises(mgmt.ActionError, match="unresolved shared owner"):
        prepare(row, extra, unknown_other_port)


@pytest.mark.parametrize(
    ("name", "executable", "message"),
    [
        ("sample", None, "metadata"),
        ("svchost.exe", "C:/safe/demo.exe", "protected"),
        ("demo.exe", "C:/safe/postgres.exe", "protected"),
        ("vmms.exe", "C:/safe/demo.exe", "protected"),
        ("Virtual Machine Management", "C:/Windows/System32/VMMS.EXE", "protected"),
        ("Host Compute", "C:/Windows/System32/vmcompute.exe", "protected"),
        ("Host Worker", "C:/Windows/System32/vmwp.exe", "protected"),
        ("WSL Host", "C:/Program Files/WSL/wslhost.exe", "protected"),
        ("WSL Service", "C:/Program Files/WSL/wslservice.exe", "protected"),
        (
            "Docker Helper",
            "C:/Program Files/Docker/Docker/com.docker.service",
            "protected",
        ),
        (None, "demo.exe", "metadata"),
    ],
)
def test_protected_names_and_missing_metadata(name, executable, message):
    row = endpoint()
    plan = prepare(row)
    target = replace(plan.target, name=name, executable=executable)
    with pytest.raises(mgmt.ActionError, match=message):
        with mgmt.pin(replace(plan, target=target)):
            pytest.fail("protected target was pinned")


def test_self_and_parent_protections(monkeypatch):
    plan = prepare(endpoint())
    with pytest.raises(mgmt.ActionError, match="itself"):
        mgmt._check_local_protections(
            replace(plan, target=replace(plan.target, pid=mgmt.os.getpid()))
        )
    monkeypatch.setattr(
        mgmt.psutil,
        "Process",
        lambda: SimpleNamespace(parents=lambda: [SimpleNamespace(pid=plan.target.pid)]),
    )
    with pytest.raises(mgmt.ActionError, match="ancestor"):
        mgmt._check_local_protections(plan)


def test_cannot_use_unsupported_platform(monkeypatch):
    plan = prepare(endpoint())
    monkeypatch.setattr(mgmt.sys, "platform", "darwin")
    with pytest.raises(mgmt.ActionError, match="stable process backend"):
        with mgmt.pin(plan):
            pytest.fail("unsupported platform was allowed")


@pytest.mark.parametrize("force,selected", [(False, signal.SIGTERM), (True, 9)])
def test_linux_sends_only_the_explicit_signal(monkeypatch, force, selected):
    observed = []
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(
        signal,
        "pidfd_send_signal",
        lambda fd, sig: observed.append((fd, sig)),
        raising=False,
    )
    monkeypatch.setattr(LinuxProcess, "wait", lambda *_: False)
    LinuxProcess(17, None).terminate(force)
    assert observed == [(17, selected)]


def test_linux_has_no_numeric_pid_fallback(monkeypatch):
    monkeypatch.delattr(mgmt.os, "pidfd_open", raising=False)
    with pytest.raises(mgmt.ActionError, match="Stable Linux process handles"):
        with open_linux_process(SimpleNamespace(pid=11)):
            pytest.fail("Unexpected fallback without pidfd support")


def test_linux_pinned_process_rejects_a_changed_executable(monkeypatch, tmp_path):
    approved = tmp_path / "observed-image"
    current = tmp_path / "current-image"
    approved.touch()
    current.touch()
    target = SimpleNamespace(pid=11, created=100.0, executable=str(approved))
    process = SimpleNamespace(
        create_time=lambda: target.created,
        uids=lambda: (1000, 1000, 1000),
        exe=lambda: str(current),
    )
    monkeypatch.setattr(linux_process.psutil, "Process", lambda _: process)
    monkeypatch.setattr(linux_process.psutil, "PROCFS_PATH", "/proc", raising=False)
    monkeypatch.setattr(linux_process.os, "getuid", lambda: 1000, raising=False)
    monkeypatch.setattr(linux_process.os, "geteuid", lambda: 1000, raising=False)
    readlink = linux_process.os.readlink

    def namespace_link(path, *args, **kwargs):
        if linux_process.Path(path).parent.name == "ns":
            return "same-namespace"
        return readlink(path, *args, **kwargs)

    monkeypatch.setattr(linux_process.os, "readlink", namespace_link)
    monkeypatch.setattr(
        linux_process.Path, "read_text", lambda _: "0::/user-1000.slice/session.scope"
    )
    handle = LinuxProcess(-1, target)
    monkeypatch.setattr(handle, "wait", lambda _: False)
    with pytest.raises(mgmt.ActionError, match="executable changed"):
        handle.verify()


@pytest.mark.parametrize(
    "change,reason",
    [
        (
            lambda row, extra: [endpoint(row.process.created + 1), extra],
            "identity changed",
        ),
        (lambda row, extra: [row], "impact changed"),
        (
            lambda row, extra: [row, extra, endpoint(pid=89)],
            "ownership or impact changed",
        ),
        (lambda row, extra: [row, extra, endpoint(port=7700)], "impact changed"),
    ],
)
def test_confirmation_is_invalidated_by_identity_or_endpoint_changes(
    monkeypatch, change, reason
):
    row, extra = endpoint(), endpoint(protocol="udp", port=8787)
    plan = prepare(row, extra)
    monkeypatch.setattr(mgmt, "snapshot", lambda: inventory(*change(row, extra)))
    handle = Handle()
    with pytest.raises(mgmt.ActionError, match=reason):
        mgmt.execute(plan, handle, force=True, timeout=2)
    assert not handle.signals


def test_already_exited_short_circuits(monkeypatch):
    plan = prepare(endpoint())
    monkeypatch.setattr(mgmt, "snapshot", lambda: pytest.fail("unexpected snapshot"))
    with pytest.raises(mgmt.AlreadyExited):
        mgmt.execute(plan, Handle(exited=True), force=False, timeout=5)


@pytest.mark.parametrize(
    ("timeout", "after", "status", "restart"),
    [
        (False, inventory(), "released", False),
        (False, inventory(coverage="Partial"), "unverified", False),
        (False, inventory(endpoint(pid=88)), "still_bound", True),
        (True, inventory(endpoint()), "timed_out", False),
    ],
)
def test_post_action_distinguishes_outcomes(
    monkeypatch, timeout, after, status, restart
):
    row, extra = endpoint(), endpoint(protocol="udp", port=8787)
    plan = prepare(row, extra, protocol="tcp")
    monkeypatch.setattr(mgmt, "snapshot", lambda: inventory(row, extra))
    monkeypatch.setattr(mgmt, "collect", lambda **kwargs: after)
    handle = Handle(timeout=timeout)
    outcome = mgmt.execute(plan, handle, force=False, timeout=1)
    assert handle.signals == [False] and handle.verifications == 1
    assert (outcome.status, outcome.possible_restart) == (status, restart)
    assert outcome.seconds >= outcome.verification_seconds >= 0


def test_action_permission_denial_does_not_claim_release(monkeypatch):
    row = endpoint()
    monkeypatch.setattr(mgmt, "snapshot", lambda: inventory(row))
    handle = Handle()
    monkeypatch.setattr(
        handle, "terminate", lambda force: (_ for _ in ()).throw(PermissionError())
    )
    monkeypatch.setattr(
        mgmt, "collect", lambda **kwargs: pytest.fail("must not claim success")
    )
    with pytest.raises(PermissionError):
        mgmt.execute(prepare(row), handle, force=True, timeout=1)


@pytest.mark.parametrize(
    "protection", ["critical", "ppl", "windows", "service", "owner"]
)
def test_native_windows_protections_fail_closed(monkeypatch, tmp_path, protection):
    windows = tmp_path / "Windows"
    windows.mkdir()
    path = (windows if protection == "windows" else tmp_path) / "demo.exe"
    path.touch()
    target = replace(prepare(endpoint()).target, executable=str(path))
    monkeypatch.setattr(
        mgmt.psutil,
        "Process",
        lambda pid: SimpleNamespace(create_time=lambda: target.created),
    )

    def critical(handle, out):
        out._obj.value = protection == "critical"
        return True

    def level(handle, kind, out, size):
        out._obj.value = 1 if protection == "ppl" else PROTECTION_LEVEL_NONE
        return True

    def directory(buffer, size):
        buffer.value = str(windows)
        return len(buffer.value)

    def owner(handle):
        if protection == "owner":
            raise mgmt.ActionError("different owner token")

    api = SimpleNamespace(
        wait=lambda *_: WAIT_TIMEOUT,
        critical=critical,
        protection=level,
        windows_dir=directory,
        verify_owner=owner,
        service_pid=lambda _: protection == "service",
    )
    with pytest.raises(mgmt.ActionError):
        WindowsProcess(api, 1, target).verify()


def test_windows_force_uses_the_same_handle_and_action():
    requests = []
    api = SimpleNamespace(
        wait=lambda *_: WAIT_TIMEOUT,
        terminate=lambda handle, code: requests.append((handle, code)) or True,
    )
    bound = WindowsProcess(api, 17, None)
    bound.terminate(False)
    bound.terminate(True)
    assert requests == [(17, 1), (17, 1)]
