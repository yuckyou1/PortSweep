"""Measure the installed headless dashboard against live and synthetic inventory."""

import asyncio
import json
import math
import platform
import socket
import time
from dataclasses import replace
from importlib.metadata import version
from statistics import median
from unittest.mock import patch

import psutil


def timings(action):
    samples = []
    for _ in range(8):
        started = time.perf_counter()
        action()
        samples.append((time.perf_counter() - started) * 1000)
    samples.sort()
    return [
        round(median(samples), 2),
        round(samples[math.ceil(0.95 * len(samples)) - 1], 2),
    ]


async def wait_until(predicate):
    async with asyncio.timeout(20):
        while not predicate():
            await asyncio.sleep(0.004)


def fixture(inventory, size):
    endpoints = []
    for index in range(size):
        pid = 1000 + index // 5
        process = inventory.ProcessInfo(
            pid, 100.0, f"fixture-{pid}", "/fixture/demo", None, index * 4096
        )
        endpoints.append(
            inventory.Endpoint(
                "tcp" if index % 2 else "udp",
                socket.AF_INET,
                "127.0.0.1",
                10000 + index,
                pid,
                inventory.Scope.LOOPBACK,
                inventory.Owner(inventory.OwnerStatus.VERIFIED, process),
            )
        )
    return inventory.Inventory(tuple(endpoints), time.time(), "Available")


def cpu_time(process):
    return sum(process.cpu_times()[:2])


async def cpu_window(process, seconds):
    started = time.perf_counter()
    initial_cpu = cpu_time(process)
    await asyncio.sleep(seconds)
    return (cpu_time(process) - initial_cpu) / (time.perf_counter() - started) * 100


async def live(dashboard, process):
    app = dashboard("paired", interval=4)
    started = time.perf_counter()
    async with app.run_test(size=(120, 40)):
        mounted = (time.perf_counter() - started) * 1000
        await wait_until(lambda: app.frame is not None)
        result = {
            "mount_ms": mounted,
            "first_ms": (time.perf_counter() - started) * 1000,
            "rss_bytes": process.memory_info().rss,
            "inventory": len(app.frame.endpoints),
            "coverage": app.frame.coverage,
        }
        app.paused = True
        result["idle_cpu_pct_1core"] = await cpu_window(process, 6)
        app.paused = False
        result["refresh_cpu_pct_1core"] = await cpu_window(process, 10)
        closing = time.perf_counter()
    result["shutdown_ms"] = (time.perf_counter() - closing) * 1000
    return result


async def controlled(dashboard, data_table, process, size):
    started = time.perf_counter()
    app = dashboard("paired", interval=120)
    async with app.run_test(size=(120, 40)) as pilot:
        await wait_until(lambda: app.frame is not None)
        result = {"first_ms": (time.perf_counter() - started) * 1000}

        def search():
            app.query_text = "" if app.query_text else "port:10001"
            app.paint()

        def sort():
            key = "pid" if app.filters.sort == "memory" else "memory"
            app.filters = replace(app.filters, sort=key)
            app.paint()

        def filter_protocol():
            protocol = "tcp" if app.filters.protocol is None else None
            app.filters = replace(app.filters, protocol=protocol)
            app.paint()

        result["search_ms"] = timings(search)
        result["sort_ms"] = timings(sort)
        result["filter_ms"] = timings(filter_protocol)
        result["mounted_rows"] = app.widget("#table", data_table).row_count
        started = time.perf_counter()
        await pilot.press("2")
        await wait_until(lambda: "projects" not in app.jobs)
        result["view_ms"] = (time.perf_counter() - started) * 1000
        await pilot.press("1")
        started = time.perf_counter()
        await pilot.resize_terminal(80, 24)
        result["resize_ms"] = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        app.request_inventory(manual=True)
        await wait_until(lambda: "inventory" not in app.jobs)
        result["refresh_ms"] = (time.perf_counter() - started) * 1000
        result["rss_bytes"] = process.memory_info().rss
        closing = time.perf_counter()
    result["shutdown_ms"] = (time.perf_counter() - closing) * 1000
    return result


async def main():
    started = time.perf_counter()
    from textual.widgets import DataTable

    from portsweep import dashboard_data, inventory
    from portsweep.dashboard import Dashboard

    imported = (time.perf_counter() - started) * 1000
    process = psutil.Process()
    result = {
        "system": platform.platform(),
        "logical_cpu_count": psutil.cpu_count(),
        "host_memory_bytes": psutil.virtual_memory().total,
        "python": platform.python_version(),
        "versions": {
            name: version(name) for name in ("portsweep", "psutil", "rich", "textual")
        },
        "import_ms": imported,
        "live": await live(Dashboard, process),
        "synthetic": {},
    }
    for size in (100, 500, 1000, 5000):
        with (
            patch.object(inventory, "collect", return_value=fixture(inventory, size)),
            patch.object(dashboard_data, "context_projects", return_value=[]),
        ):
            result["synthetic"][size] = await controlled(
                Dashboard, DataTable, process, size
            )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
