import json
import os
import socket
import subprocess
import sys
from collections import namedtuple
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Event
from time import monotonic
from types import SimpleNamespace as NS

import psutil
import pytest

from portsweep import (
    cli,
    inventory,
    resource_view,
    resources,
    system_cli,
    windows_process,
)
from portsweep.projects import Attribution


def budget(seconds=10):
    return resources.Budget(monotonic() + seconds, Event())


def sample(pid, *, when=None, parent=None, name="node", exe=None, rss=1024):
    return resources.ProcessSample(
        inventory.ProcessInfo(
            pid, when if when is not None else float(pid), name, exe, None, rss
        ),
        parent,
        2.0,
        monotonic() - 1,
    )


def fake_process(pid, *, created=1.0, rss=1024, cpu=4, name="node"):
    return NS(
        _proc=NS(name=lambda: name, exe=lambda: sys.executable),
        create_time=lambda: created,
        oneshot=nullcontext,
        ppid=lambda: 1,
        memory_info=lambda: NS(rss=rss),
        memory_full_info=lambda: NS(uss=512),
        cpu_times=lambda: NS(user=cpu, system=0),
    )


def collect(**options):
    return resources.processes(
        budget(),
        **{
            "memory": True,
            "cpu": False,
            "ancestry": False,
            "executable": False,
            "private": False,
            "needle": None,
            **options,
        },
    )


def raises(error):
    raise error


def test_windows_ancestry_snapshot_keeps_per_process_identity_checks(monkeypatch):
    calls = []
    identities = {10: iter((1.0, 1.0)), 20: iter((2.0, 2.0)), 30: iter((3.0, 30.0))}

    def process(pid):
        row = fake_process(pid)
        row.create_time = lambda: next(identities[pid])
        row.ppid = lambda: pytest.fail("parent snapshot was ignored")
        return row

    def parents(pids, active):
        assert active()
        calls.append(pids)
        return {20: 10, 30: 10}

    monkeypatch.setattr(resources.sys, "platform", "win32")
    monkeypatch.setattr(psutil, "pids", lambda: [10, 20, 30])
    monkeypatch.setattr(psutil, "Process", process)
    monkeypatch.setattr(windows_process, "parent_pids", parents)
    result = collect(ancestry=True)
    assert calls == [{10, 20, 30}]
    assert [(row.identity, row.parent) for row in result.rows] == [
        ((10, 1.0), None),
        ((20, 2.0), 10),
    ]
    assert result.counts["identity_changed"] == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Toolhelp process snapshot")
def test_native_windows_parent_snapshot_for_disposable_child():
    with subprocess.Popen(
        [sys.executable, "-I", "-u", "-c", "print('ready'); input()"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            assert child.stdout.readline().strip() == "ready"
            observed = windows_process.parent_pids({child.pid}, lambda: True)
            assert observed == {child.pid: os.getpid()}
        finally:
            child.stdin.close()
            child.wait(timeout=5)


def test_host_physical_and_paging_distinguish_zero_and_invalid(monkeypatch):
    monkeypatch.setattr(
        psutil, "virtual_memory", lambda: NS(total=32, available=8, used=10)
    )
    monkeypatch.setattr(psutil, "swap_memory", lambda: NS(total=0, free=0))
    section = resources.host_memory(budget())
    assert section.status == "available"
    assert section.data["physical"] == {
        "total_bytes": 32,
        "available_bytes": 8,
        "used_bytes": 24,
        "used_percent": 75,
    }
    assert section.data["paging"]["used_bytes"] == 0
    monkeypatch.setattr(psutil, "swap_memory", lambda: NS(total=0, free=1))
    section = resources.host_memory(budget())
    assert section.status == "partial"
    assert section.data["paging"]["used_bytes"] is None


def test_host_cpu_excludes_overlapping_fields_and_io_wait():
    win = namedtuple("win", "user system idle interrupt dpc")
    linux = namedtuple("linux", "user system idle iowait guest guest_nice")
    assert (
        resources.host_cpu_percent(win(0, 0, 0, 0, 0), win(2, 3, 5, 4, 7), "win32")
        == 50
    )
    assert (
        resources.host_cpu_percent(
            linux(0, 0, 0, 0, 0, 0), linux(2, 3, 2, 3, 20, 20), "linux"
        )
        == 50
    )
    assert (
        resources.host_cpu_percent(win(0, 0, 1, 0, 0), win(1, 1, 0, 0, 0), "win32")
        is None
    )
    assert (
        resources.host_cpu_percent(win(0, 0, 0, 0, 0), win(0, 0, 0, 0, 0), "win32")
        is None
    )


def test_interruptible_wait_and_worker_budget():
    cancelled = budget()
    cancelled.stop.set()
    assert not cancelled.wait(0.2)
    assert not cancelled.active()
    entered, released, stopped = Event(), Event(), Event()

    def delayed(deadline):
        entered.set()
        released.wait(2)
        if deadline.stop.is_set():
            stopped.set()

    try:
        assert resources.bounded(delayed, 0.01) is None
        assert entered.is_set()
    finally:
        released.set()
    assert stopped.wait(2)


def test_process_one_identity_per_pid_and_bounded_work(monkeypatch):
    monkeypatch.setattr(psutil, "pids", lambda: [*range(4096, 0, -1), 1, 2, -1])
    seen = []

    def process(pid):
        seen.append(pid)
        return fake_process(pid)

    monkeypatch.setattr(psutil, "Process", process)
    result = collect()
    assert result.counts["enumerated"] == 4096
    assert len(result.rows) == resources.MAX_PROCESSES
    assert result.counts["omitted"] == 4096 - resources.MAX_PROCESSES
    assert len(seen) == 2 * resources.MAX_PROCESSES
    assert len({row.identity for row in result.rows}) == len(result.rows)


def test_process_filters_before_private_reads_and_does_not_read_arguments(monkeypatch):
    monkeypatch.setattr(psutil, "pids", lambda: range(1, 40))
    queried = []

    def process(pid):
        result = fake_process(pid, name="Node" if pid > 30 else "other")
        result.cmdline = result.environ = result.username = lambda: pytest.fail(
            "sensitive data read"
        )
        result.memory_full_info = lambda: queried.append(pid) or NS(uss=123)
        return result

    monkeypatch.setattr(psutil, "Process", process)
    result = collect(private=True, needle="node")
    assert result.counts["filtered"] == 30
    assert result.counts["private_attempted"] == len(queried) == 9
    assert all(row.private is None and row.unique == 123 for row in result.rows)
    assert all(
        row.info.username is None and row.info.executable is None for row in result.rows
    )


def test_process_identity_and_access_failures(monkeypatch):
    monkeypatch.setattr(psutil, "pids", lambda: [1, 2, 3, 4])
    first, reused = fake_process(1), fake_process(1, created=2)
    reads = iter((first, reused))

    def process(pid):
        if pid == 1:
            return next(reads)
        if pid == 2:
            raise psutil.AccessDenied(pid)
        if pid == 3:
            raise psutil.NoSuchProcess(pid)
        result = fake_process(pid)
        result.memory_info = lambda: raises(psutil.AccessDenied(pid))
        return result

    monkeypatch.setattr(psutil, "Process", process)
    result = collect()
    assert (
        result.counts["identity_changed"]
        == result.counts["unreadable"]
        == result.counts["exited"]
        == 1
    )
    assert len(result.rows) == 1 and result.rows[0].info.rss is None


@pytest.mark.parametrize(
    ("end", "status"),
    [
        (fake_process(1, created=3), "identity_changed"),
        (psutil.NoSuchProcess(1), "exited"),
        (fake_process(1, cpu=1), "counter_reset"),
        (fake_process(1, cpu=-1), "unavailable"),
        (fake_process(1, cpu=float("nan")), "unavailable"),
        (fake_process(1, cpu=30), "sampled"),
    ],
)
def test_cpu_second_sample_checks_identity_and_counters(monkeypatch, end, status):
    monkeypatch.setattr(
        psutil,
        "Process",
        lambda pid: raises(end) if isinstance(end, Exception) else end,
    )
    result = resources._next_process(sample(1))
    assert result.cpu_status == status
    if status == "sampled":
        assert result.cpu_percent > 100
        assert result.cpu_seconds == 30
    else:
        assert result.cpu_percent is None


def test_reuse_after_second_cpu_read_discards_measurement(monkeypatch):
    observed = iter((fake_process(1), fake_process(1, created=2)))
    monkeypatch.setattr(psutil, "Process", lambda pid: next(observed))
    result = resources._next_process(sample(1))
    assert result.cpu_status == "identity_changed"
    assert result.cpu_percent is None


def test_disk_capacity_only_once_and_rejects_untrusted_paths(monkeypatch, tmp_path):
    fixture = tmp_path / "fixture"
    fixture.touch()

    class Local:
        @contextmanager
        def directory(self, path):
            if path.name == "unsafe":
                raise resources.UnsafePath("private path")
            with fixture.open("rb") as handle:
                yield handle.fileno()

    monkeypatch.setattr(resources.sys, "platform", "linux")
    monkeypatch.setattr(resources, "LocalFilesystem", Local)
    queried = []
    monkeypatch.setattr(
        os,
        "fstatvfs",
        lambda fd: (
            queried.append(fd)
            or NS(
                f_frsize=1024,
                f_bsize=4096,
                f_blocks=80,
                f_bfree=40,
                f_bavail=30,
            )
        ),
        raising=False,
    )
    report = resources.filesystem_metrics(
        [tmp_path, tmp_path / "alias", tmp_path / "unsafe"], budget()
    )
    assert report.status == "partial"
    assert len(queried) == 1
    assert report.data["volumes"][0].data == {
        "total_bytes": 81920,
        "available_bytes": 30720,
        "used_bytes": 40960,
        "used_percent": 57.14,
    }
    assert report.data["unavailable"] == [
        {"request": 3, "reason": "path_not_verified_local"}
    ]


def test_disk_unsupported_never_opens_path(monkeypatch):
    monkeypatch.setattr(resources.sys, "platform", "darwin")
    monkeypatch.setattr(resources, "LocalFilesystem", lambda: pytest.fail("opened"))
    assert resources.filesystem_metrics([Path(".")], budget()).status == "unsupported"


def test_group_distinguishes_families_and_trees_and_deduplicates(tmp_path):
    exe, other = str(tmp_path / "a" / "node"), str(tmp_path / "b" / "node")
    rows = (
        sample(1, exe=exe, rss=0),
        sample(2, exe=exe, parent=1, rss=None),
        sample(3, exe=other, parent=1),
        sample(4, exe=None, parent=4),
        sample(5, exe=None, when=2.0, parent=2),
    )
    context = resource_view.Context()
    opts = {"memory": True, "cpu": False, "private": False}
    groups, _ = resource_view.groups(
        rows + (rows[0],), "application", "count", context, **opts
    )
    assert [len(item.rows) for item in groups] == [2, 1, 1, 1]
    assert groups[0].totals["rss_bytes"] == {"value": 0, "measured": 1}
    groups, edges = resource_view.groups(rows, "tree", "count", context, **opts)
    assert [len(item.rows) for item in groups] == [3, 1, 1]
    assert edges == {
        rows[1].identity: rows[0].identity,
        rows[2].identity: rows[0].identity,
    }


def test_project_direct_marker_evidence_and_infrastructure_exclusions(
    monkeypatch, tmp_path
):
    root = tmp_path / "private-root"
    nested = root / "nested"
    rows = tuple(
        sample(pid, parent=1, name=name, exe=str(tmp_path / name))
        for pid, name in enumerate(
            (
                "node",
                "python",
                "com.docker.backend",
                "postgres",
                "chrome",
                "wsl",
                "systemd",
                "java",
            ),
            1,
        )
    )
    seen = []

    def attribute(info):
        seen.append(info.pid)
        if info.pid == 8:
            return Attribution("ambiguous")
        return Attribution("marker", nested if info.pid == 2 else root)

    monkeypatch.setattr(resource_view, "Attributor", lambda: NS(attribute=attribute))
    context = resource_view.correlate(
        rows, budget(), projects=True, network=False, classify=False
    )
    assert seen == [1, 2, 8]
    assert all(
        context.projects[row.identity][0] == "infrastructure_excluded"
        for row in rows[2:7]
    )
    groups, _ = resource_view.groups(
        rows, "project", "count", context, memory=True, cpu=False, private=False
    )
    assert [len(group.rows) for group in groups] == [6, 1, 1]


@pytest.mark.parametrize(
    "coverage, unknown", [("Available", 0), ("Partial", None), ("Denied", None)]
)
def test_optional_network_is_passive_and_distinguishes_unknown(
    monkeypatch, coverage, unknown
):
    rows = (sample(1), sample(2), sample(3))
    touched = []
    monkeypatch.setattr(
        psutil, "Process", lambda pid: fake_process(pid, created=2 if pid == 2 else 1)
    )

    def collect_network(*, owner_reader):
        owner = owner_reader(1, 4.0)
        endpoint = inventory.Endpoint(
            "tcp", socket.AF_INET, "127.0.0.1", 1234, 1, inventory.Scope.LOOPBACK, owner
        )
        touched.append(owner_reader(3, 4.0).status)
        return inventory.Inventory(
            (endpoint,) if coverage != "Denied" else (), 4.0, coverage
        )

    monkeypatch.setattr(inventory, "collect", collect_network)
    context = resource_view.correlate(
        rows, budget(), projects=False, network=True, classify=False
    )
    assert context.network.get(rows[0].identity) == (
        None if coverage == "Denied" else 1
    )
    assert context.network.get(rows[1].identity) == unknown
    assert rows[2].identity not in context.network
    assert touched == [inventory.OwnerStatus.CHANGED]


@pytest.mark.parametrize(
    "args",
    [
        ("--limit", "1"),
        ("--cpu", "--processes", "--private-memory"),
        ("--memory", "--processes", "--sort", "cpu"),
        ("--disk", "--processes"),
    ],
)
def test_cli_invalid_options(args):
    with pytest.raises(SystemExit) as error:
        cli.main(["system", *args])
    assert error.value.code == 2


def test_new_metrics_collection_is_lazy(monkeypatch, capsys):
    monkeypatch.setattr(
        resources, "host_memory", lambda b: resources.Section("available", {})
    )
    for name in ("processes", "host_cpu", "filesystem_metrics"):
        monkeypatch.setattr(
            resources, name, lambda *a, **kw: pytest.fail("unrequested collection")
        )
    assert cli.main(["system", "--memory", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert list(payload["sections"]) == ["memory"]


def test_ordinary_scan_does_not_import_resource_module():
    script = """
import sys
from portsweep import cli, inventory

inventory.psutil.net_connections = lambda **kwargs: []
assert cli.main(["scan"]) == 0
assert "portsweep.resources" not in sys.modules
assert "portsweep.system_cli" not in sys.modules
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=15)


def test_cli_interrupt_exits_without_partial_json(monkeypatch, capsys):
    monkeypatch.setattr(resources, "bounded", lambda *args: raises(KeyboardInterrupt()))
    assert cli.main(["system", "--memory", "--json"]) == 130
    captured = capsys.readouterr()
    assert not captured.out and "interrupted" in captured.err


def test_cli_privacy_and_terminal_safety(monkeypatch, capsys, tmp_path):
    hostile = "sensitive\x1b[31m\u202e[/bold]"
    row = sample(12345, name=hostile, exe=str(tmp_path / "executable"))
    row = replace(row, info=replace(row.info, username="PrivateUsername"))
    disk = resources.Volume(
        "volume-1", str(tmp_path / "secret"), resources._capacity(64, 32)
    )
    counts = dict.fromkeys(
        ("omitted", "unreadable", "identity_changed", "exited", "filtered"), 0
    )
    counts.update(enumerated=1, attempted=1, verified=1)
    monkeypatch.setattr(
        system_cli,
        "datetime",
        NS(now=lambda tz: datetime(2026, 12, 31, microsecond=123450, tzinfo=tz)),
    )
    monkeypatch.setattr(
        resources,
        "processes",
        lambda *a, **kw: resources.ProcessCapture((row,), counts),
    )
    monkeypatch.setattr(
        resources,
        "filesystem_metrics",
        lambda *args: resources.Section(
            "available",
            {"volumes": [disk], "unavailable": []},
        ),
    )
    args = [
        "system",
        "--memory",
        "--disk",
        "--processes",
        "--group",
        "process",
        "--no-color",
    ]
    assert cli.main([*args, "--json"]) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["schema"] == "portsweep.system" and payload["schema_version"] == 1
    observed = payload["sections"]["processes"]["data"]["groups"][0]["processes"][0]
    assert observed == {"id": "process-1", "rss_bytes": 1024}
    assert "12345" in payload["captured_at"]
    assert '"pid"' not in captured.out
    assert not captured.err
    assert all(
        secret not in captured.out
        for secret in ("sensitive", "PrivateUsername", "executable", "secret")
    )
    monkeypatch.setenv("COLUMNS", "20")
    assert cli.main(args) == 0
    terminal = capsys.readouterr().out
    assert "[/bold]" in terminal.replace("\n", "")
    assert "\x1b" not in terminal and "\u202e" not in terminal


def test_disposable_process_with_no_listener(monkeypatch, capsys):
    with subprocess.Popen(
        [sys.executable, "-I", "-u", "-c", "print('ready'); input()"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            assert child.stdout.readline().strip() == "ready"
            monkeypatch.setattr(psutil, "pids", lambda: [child.pid])
            assert (
                cli.main(
                    [
                        "system",
                        "--memory",
                        "--processes",
                        "--group",
                        "process",
                        "--json",
                    ]
                )
                == 0
            )
            payload = json.loads(capsys.readouterr().out)
            observed = payload["sections"]["processes"]["data"]["groups"][0][
                "processes"
            ][0]
            assert observed["rss_bytes"] > 0
            assert "observed_bindings" not in observed
            assert child.poll() is None
        finally:
            child.communicate("\n", timeout=5)
