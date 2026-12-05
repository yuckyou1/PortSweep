"""Repeat real Textual interactions against synthetic rows and disposable sockets."""

import argparse
import asyncio
import itertools
import json
import os
import socket
import sqlite3
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import psutil

from portsweep import dashboard_data, docker_cli, inventory, management, snapshots
from portsweep.dashboard import Dashboard
from portsweep.dashboard_dialogs import Details, Impact

parser = argparse.ArgumentParser()
parser.add_argument("--seconds", type=int, default=1800)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
process = psutil.Process()
real_collect = inventory.collect
opened = closed = 0
real_connect = sqlite3.connect


class TrackedConnection(sqlite3.Connection):
    def close(self):
        global closed
        super().close()
        closed += 1


def connect(*args, **kwargs):
    global opened
    conn = real_connect(*args, factory=TrackedConnection, **kwargs)
    opened += 1
    return conn


sqlite3.connect = connect


def observed(count):
    for number in range(count):
        pid = 100000 + number // 5
        owner = inventory.ProcessInfo(
            pid, 100.0, "soak-fixture", "/fixture/soak", None, 65536
        )
        yield inventory.Endpoint(
            "tcp",
            socket.AF_INET,
            "127.0.0.1",
            10000 + number,
            pid,
            inventory.Scope.LOOPBACK,
            inventory.Owner(inventory.OwnerStatus.VERIFIED, owner),
        )


fixture = {n: tuple(observed(n)) for n in (100, 500, 1000, 5000)}
current_count, fail = 100, False
live_rows = ()
calls = 0
refresh_ms = []


def collect(**kwargs):
    global calls
    start = time.perf_counter()
    calls += 1
    try:
        if fail:
            return inventory.Inventory(
                (), time.time(), "Failed", ("Controlled collector failure.",)
            )
        return inventory.Inventory(
            fixture[current_count] + live_rows, time.time(), "Available"
        )
    finally:
        refresh_ms.append((time.perf_counter() - start) * 1000)


def preview(group):
    snapshot = collect()
    plan = management.prepare(
        snapshot,
        (management.Request(group.endpoints[0].port, "tcp"),),
        group.process.pid,
    )
    return dashboard_data.Preview(
        plan,
        ("Synthetic preview. Actions are disabled in the soak harness.",),
        time.monotonic() + 35,
    )


def forbidden(*args, **kwargs):
    raise AssertionError("The soak harness must never authorize termination")


inventory.collect = collect
dashboard_data.context_projects = lambda host: []
dashboard_data.context_docker = lambda host: (docker_cli.DockerView(), [])
dashboard_data.preview_process = preview
dashboard_data.execute_preview = forbidden


async def wait_until(predicate):
    async with asyncio.timeout(8):
        while not predicate():
            await asyncio.sleep(0.01)


async def soak(path, stream):
    global current_count, fail, live_rows
    dashboard_data.history_path = lambda: path
    metadata = replace(
        snapshots.SnapshotSummary(
            "soak-test",
            "soak-test",
            time.time(),
            time.time(),
            0.0,
            snapshots.VERSION,
            sys.platform,
            snapshots.FULL_SCOPE,
            "Available",
            0,
            0,
        )
    )
    example = snapshots.Snapshot(metadata, snapshots.Context(), (), ())
    body = dashboard_data.snapshot_store.encode(example)
    with dashboard_data.storage.open_history(path, write=True, create=True) as database:
        dashboard_data.snapshot_store.save(database, example, body)
    app = Dashboard("phase-f-soak", interval=4)

    def report(kind, elapsed, cycle, **extra):
        line = {
            "kind": kind,
            "elapsed_s": round(elapsed, 3),
            "cycle": cycle,
            "rss_bytes": process.memory_info().rss,
            "cpu_s": round(sum(process.cpu_times()[:2]), 3),
            "threads": process.num_threads(),
            "handles": process.num_handles() if os.name == "nt" else process.num_fds(),
            "jobs": len(app.jobs),
            "sqlite_opened": opened,
            "sqlite_closed": closed,
            "collector_calls": calls,
            **extra,
        }
        print(json.dumps(line), file=stream, flush=True)

    async with app.run_test(size=(120, 40)) as pilot:
        await wait_until(lambda: app.frame is not None)
        start = time.monotonic()
        report("start", 0, 0)
        cycle = 0
        dimensions = itertools.cycle(((80, 24), (100, 30), (120, 40), (160, 50)))
        while time.monotonic() - start < args.seconds:
            cycle += 1
            cycle_start = time.monotonic()
            current_count = (100, 500, 1000, 5000)[cycle % 4]
            await pilot.resize_terminal(*next(dimensions))
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen()
                port = listener.getsockname()[1]
                if cycle % 3 == 0:
                    live_rows = tuple(
                        row
                        for row in real_collect(port=port, details=False).endpoints
                        if row.pid == os.getpid()
                    )
                fail = cycle % 5 == 0
                before = time.perf_counter()
                app.request_inventory()
                await wait_until(lambda: "inventory" not in app.jobs)
                wait_ms = (time.perf_counter() - before) * 1000
                if fail:
                    assert app.collection_error and app.frame is not None
                    fail = False
                    app.request_inventory()
                    await wait_until(lambda: "inventory" not in app.jobs)
                    assert not app.collection_error
                await pilot.press("down", "enter")
                if isinstance(app.screen, Details):
                    await pilot.press("escape")
                if cycle % 2 == 0 and app.current_item() and app.current_item().process:
                    await pilot.press("k")
                    await wait_until(lambda: "preview" not in app.jobs)
                    if isinstance(app.screen, Impact):
                        await pilot.press("escape")
                if cycle % 3 == 0:
                    await pilot.press(
                        "slash",
                        "1",
                        "0",
                        "0",
                        "0",
                        "0",
                        "backspace",
                        "backspace",
                        "backspace",
                        "backspace",
                        "backspace",
                        "enter",
                    )
                    await pilot.press("s")
                    if len(app.screen_stack) > 1:
                        await pilot.press("escape")
                await pilot.press("2", "3", "4")
                await wait_until(lambda: "snapshots" not in app.jobs)
                await pilot.press("1", "p", "p")
            live_rows = ()
            apply_s = time.monotonic() - cycle_start
            report(
                "sample",
                time.monotonic() - start,
                cycle,
                refresh_ui_ms=round(wait_ms, 3),
                interaction_s=round(apply_s, 3),
                inventory_size=current_count,
            )
            await asyncio.sleep(
                min(3, max(0, args.seconds - (time.monotonic() - start)))
            )
        shutdown = time.monotonic()
        await pilot.press("q")
    duration = time.monotonic() - start
    report(
        "complete",
        duration,
        cycle,
        shutdown_ms=round((time.monotonic() - shutdown) * 1000, 3),
    )
    print(f"Completed {duration:.3f} seconds and {cycle} dashboard cycles.", flush=True)


with (
    tempfile.TemporaryDirectory(prefix="portsweep-phase-f-soak-") as directory,
    args.output.open("w", encoding="utf-8") as output,
):
    asyncio.run(soak(Path(directory) / "state" / "history.sqlite3", output))
