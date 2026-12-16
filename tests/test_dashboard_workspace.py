import asyncio
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic

import pytest

pytest.importorskip("textual")

from rich.console import Console
from test_dashboard import until
from textual.widgets import DataTable, Input

from portsweep import (
    dashboard_data,
    dashboard_jobs,
    dashboard_resources,
    diagnose_collect,
    inventory,
)
from portsweep.dashboard import Dashboard
from portsweep.dashboard_dialogs import Details, Impact
from portsweep.dashboard_jobs import Jobs
from portsweep.dashboard_views import (
    CHANGES,
    DIAGNOSTICS,
    DOCKER,
    NETWORK,
    OVERVIEW,
    PROCESSES,
    PROJECTS,
    STORAGE,
    _UtilizationBar,
)
from portsweep.diagnose_model import Observation


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "examples"))
    from dashboard_demo import install_fixtures

    for module, attributes in (
        (inventory, ("collect",)),
        (
            dashboard_data,
            (
                "context_projects",
                "context_docker",
                "snapshot_summaries",
                "compare_snapshots",
                "preview_process",
                "execute_preview",
                "save_snapshot",
            ),
        ),
        (
            dashboard_resources,
            (
                "collect_host",
                "collect_processes",
                "collect_process_projects",
                "classify_network",
                "collect_lifecycle",
                "collect_storage",
                "collect_disk",
                "collect_stats",
                "collect_history",
                "collect_diagnostics",
            ),
        ),
    ):
        for name in attributes:
            monkeypatch.setattr(module, name, getattr(module, name))
    return install_fixtures()


def test_eight_views_resize_keyboard_and_optional_collectors(demo):
    async def run():
        app = Dashboard("fixture", interval=120, initial_view=OVERVIEW)
        async with app.run_test(size=(80, 24)) as pilot:
            await until(
                lambda: (
                    app.frame
                    and app.sources["host"].value
                    and app.sources["lifecycle"].value
                )
            )
            assert app.widget("#overview-content").region.height > 0
            assert (
                app.sources["diagnostics"].state
                == app.sources["docker-storage"].state
                == "idle"
            )
            for width, height in (
                (60, 20),
                (80, 24),
                (100, 30),
                (120, 40),
                (160, 50),
                (200, 60),
            ):
                await pilot.resize_terminal(width, height)
                await pilot.pause()
                assert all(
                    button.region.right <= width for button in app.query("#nav Button")
                )
                nav = app.query_one(f"#view-{OVERVIEW}")
                assert nav.label.plain == "0 Overview"
                assert nav.content_size.width >= len(nav.label.plain)
                assert app.active == OVERVIEW
                assert app.widget("#keys").region.bottom == height
                assert "? Help" in app.widget("#keys").content.plain
            await pilot.press("1", "g")
            assert app.active == NETWORK and app.network_bindings
            assert all(app.is_binding_key(key) for key, _ in app.entries)
            await pilot.press("6")
            await until(
                lambda: app.active == PROCESSES and app.sources["processes"].value
            )
            assert any("build-worker" in entry.cells[0] for _, entry in app.entries)
            await pilot.press("/", "b", "u", "i", "l", "d", "q", "backspace", "enter")
            assert app.queries[PROCESSES] == "build" and app.active == PROCESSES
            table = app.widget("#table", DataTable)
            assert table.row_count == 1
            await pilot.press("enter")
            assert isinstance(app.screen, Details) and "build-worker" in app.screen.body
            await pilot.press("escape", "k")
            assert not isinstance(app.screen, Impact) and "preview" not in app.jobs
            await pilot.press("2")
            await until(lambda: app.active == PROJECTS and app.projects)
            await pilot.press("3")
            await until(
                lambda: (
                    app.active == DOCKER
                    and app.sources["lifecycle"].value.capture.details_requested
                )
            )
            assert any("unhealthy" in entry.cells for _, entry in app.entries)
            await pilot.press("5")
            assert (
                app.active == STORAGE and app.sources["docker-storage"].state == "idle"
            )
            await pilot.press("d", "m")
            await until(
                lambda: (
                    app.sources["docker-storage"].value
                    and app.sources["virtual-disk"].value
                )
            )
            assert {"docker-storage", "virtual-disk"} <= app.sources.keys()
            assert any("Default WSL" in entry.cells[0] for _, entry in app.entries)
            await pilot.press("7")
            assert (
                app.active == DIAGNOSTICS and app.sources["diagnostics"].state == "idle"
            )
            await pilot.press("r")
            await until(lambda: app.sources["diagnostics"].value)
            await pilot.press("f")
            assert all(entry.cells[1] == "warning" for _, entry in app.entries)
            await pilot.press("4")
            await until(lambda: app.active == CHANGES and app.saved)
            await pilot.press("g")
            await until(lambda: app.history_mode and app.sources["history"].value)
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            assert app.widget("#table", DataTable).max_scroll_x == 0
            assert app.widget("#search", Input).region.height == 1

    asyncio.run(run())


def test_overview_draws_only_collected_trends_and_labels_warnings(demo, monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    collect = dashboard_resources.collect_host
    values = iter((35, 95))

    def host(budget, *, gate=None):
        result = collect(budget, gate=gate)
        sections = result.data.sections.copy()
        used = next(values)
        for section, data in (
            ("cpu", {"used_percent": used, "sample_seconds": 0.2}),
            (
                "memory",
                {
                    "physical": {
                        "used_percent": used,
                        "available_bytes": 100 - used,
                        "total_bytes": 100,
                    }
                },
            ),
            ("filesystems", {"volumes": ()}),
        ):
            sections[section] = replace(sections[section], data=data)
        return replace(result, data=replace(result.data, sections=sections))

    monkeypatch.setattr(dashboard_resources, "collect_host", host)

    async def run():
        app = Dashboard("fixture", interval=120, initial_view=OVERVIEW)

        def render():
            console = Console(
                width=100, color_system="truecolor", force_terminal=True, no_color=False
            )
            content = app.widget("#overview-content").content
            return [
                segment for line in console.render_lines(content) for segment in line
            ]

        async with app.run_test(size=(105, 30)) as pilot:
            await until(lambda: len(app.samples["cpu"]) == 1)
            assert "waiting for samples" in "".join(
                segment.text for segment in render()
            )
            await pilot.press("r")
            await until(lambda: len(app.samples["cpu"]) == 2)
            assert list(app.samples["cpu"]) == list(app.samples["memory"]) == [35, 95]
            segments = render()
            readable = "".join(segment.text for segment in segments)
            assert readable.count("▃█") == 2
            assert "High sample" in readable and "Low available" in readable
            assert any(
                segment.text == "95%"
                and segment.style.color.triplet.hex == app.current_theme.warning
                for segment in segments
                if segment.style and segment.style.color
            )
            assert "FILESYSTEM" in readable and "—" in readable
            await pilot.press("p", "1", "/")
            await until(lambda: "Esc Back" in app.widget("#keys").content.plain)
            await pilot.press("escape")
            await until(lambda: "p Resume" in app.widget("#keys").content.plain)

    asyncio.run(run())


@pytest.mark.parametrize("width", (16, 23, 38, 51))
def test_utilization_bar_uses_the_rendered_column_width(width):
    console = Console(width=width)
    [line] = console.render_lines(_UtilizationBar(93.8, ""), pad=False)
    bar = "".join(segment.text for segment in line)
    filled = round(width * 0.938)
    assert bar == "━" * filled + "─" * (width - filled)


def test_deep_cancellation_keeps_quick_findings_and_navigation(demo):
    demo["deep_delay"] = 30

    async def run():
        app = Dashboard("fixture", interval=120)
        async with app.run_test(size=(100, 30)) as pilot:
            await until(lambda: app.frame)
            await pilot.press("7", "r")
            await until(lambda: app.sources["diagnostics"].value)
            retained = app.sources["diagnostics"].value
            await pilot.press("d")
            await until(lambda: "diagnostics" in app.scheduler.running)
            assert "Showing previous quick findings" in str(
                app.widget("#controls").content
            )
            await pilot.press("1")
            assert app.active == NETWORK and "diagnostics" in app.jobs
            await pilot.press("7", "x")
            await until(lambda: "diagnostics" not in app.jobs)
            assert app.sources["diagnostics"].state == "cancelled"
            assert app.sources["diagnostics"].value is retained
            controls = str(app.widget("#controls").content)
            assert "Stale" in controls and "Showing previous quick findings" in controls

    asyncio.run(run())


def test_failed_refresh_keeps_last_host_sample_without_adding_history(demo):
    async def run():
        app = Dashboard("fixture", interval=120, initial_view=OVERVIEW, monochrome=True)
        async with app.run_test(size=(100, 30)) as pilot:
            await until(lambda: app.sources["host"].value)
            old = app.sources["host"].value
            assert len(app.samples["cpu"]) == 1
            await pilot.press("p")
            app.auto_refresh()
            assert "host" not in app.jobs
            demo["host_failed"] = True
            await pilot.press("r")
            await until(lambda: app.sources["host"].state == "timed_out")
            assert app.sources["host"].value is old and len(app.samples["cpu"]) == 1
            assert "Stale" in str(app.widget("#refresh-state").content) and app.no_color

    asyncio.run(run())


def test_retired_worker_holds_slot_and_late_output_cannot_apply():
    entered, release = Event(), Event()
    applied = []

    def wait(budget):
        entered.set()
        assert release.wait(4)
        return "late"

    async def run():
        queue = Jobs(Event(), lambda: None)
        assert queue.submit(
            "first", wait, lambda *args: applied.append(args), 0.05, "docker"
        )
        assert queue.submit(
            "second",
            lambda budget: "current",
            lambda *args: applied.append(args),
            1,
            "docker",
        )
        await until(entered.is_set)
        await asyncio.sleep(0.07)
        queue.tick()
        assert applied == [(None, "Collection timed out.", "timed_out")]
        assert "second" in queue.waiting and "first" in queue.running
        assert not queue.submit("first", wait, lambda *args: None, 1, "docker")
        release.set()
        await until(lambda: not queue.names)
        assert applied[-1] == ("current", None, None) and len(applied) == 2
        queue.close()

    try:
        asyncio.run(run())
    finally:
        release.set()


def test_worker_start_failure_releases_slot_for_next_refresh(monkeypatch):
    launch = dashboard_jobs.Thread.start

    def fail_once(thread):
        if thread.name == "portsweep-top-first":
            raise RuntimeError("synthetic worker limit")
        return launch(thread)

    monkeypatch.setattr(dashboard_jobs.Thread, "start", fail_once)
    applied = []

    async def run():
        queue = Jobs(Event(), lambda: None)
        assert queue.submit(
            "first", lambda _: 1, lambda *args: applied.append(args), 1, "docker"
        )
        assert queue.submit(
            "second", lambda _: 2, lambda *args: applied.append(args), 1, "docker"
        )
        await until(lambda: not queue.names)
        assert applied[0][2] == "unavailable"
        assert applied[1] == (2, None, None)
        queue.close(grace=0.01)

    asyncio.run(run())


def test_read_limit_and_exclusive_diagnostics_leave_the_authorized_lane_available():
    release_reads, release_diagnostic = Event(), Event()

    async def run():
        queue = Jobs(Event(), lambda: None)
        for index in range(4):
            name = f"read-{index}"
            assert queue.submit(
                name, lambda _: release_reads.wait(4), lambda *_: None, 4, name
            )
        assert queue.running.keys() == {"read-0", "read-1", "read-2"}
        assert queue.submit(
            "deep",
            lambda _: release_diagnostic.wait(4),
            lambda *_: None,
            4,
            "diagnostics",
        )
        assert queue.submit(
            "approved", lambda _: None, lambda *_: None, 4, "authorized"
        )
        assert "approved" in queue.running
        assert queue.waiting.keys() == {"read-3", "deep"}
        release_reads.set()
        await until(lambda: queue.running.keys() == {"deep"})
        assert "read-3" in queue.waiting
        release_diagnostic.set()
        await until(lambda: not queue.names)
        queue.close()

    try:
        asyncio.run(run())
    finally:
        release_reads.set()
        release_diagnostic.set()


def test_malformed_observation_is_unavailable_and_refresh_can_recover(
    monkeypatch, demo
):
    original = dashboard_resources.collect_host
    monkeypatch.setattr(dashboard_resources, "collect_host", lambda *_, **__: None)

    async def run():
        app = Dashboard("fixture", interval=120, initial_view=OVERVIEW)
        async with app.run_test(size=(120, 40)) as pilot:
            await until(lambda: app.sources["host"].state == "unavailable")
            assert app.sources["host"].note == "collector response invalid"
            monkeypatch.setattr(dashboard_resources, "collect_host", original)
            await pilot.press("r")
            await until(lambda: app.sources["host"].state == "current")

    asyncio.run(run())


@pytest.mark.parametrize(
    ("keys", "job"),
    [
        ("0", "host"),
        ("6", "processes"),
        ("2m", "process-projects"),
        ("3", "lifecycle"),
        ("3", "container-stats"),
        ("5d", "docker-storage"),
        ("5m", "virtual-disk"),
        ("7d", "diagnostics"),
        ("4g", "history"),
        ("1", "developer"),
    ],
)
def test_quitting_stops_expensive_workers_without_late_delivery(
    monkeypatch, demo, keys, job
):
    adapters = {
        "host": "collect_host",
        "processes": "collect_processes",
        "process-projects": "collect_process_projects",
        "lifecycle": "collect_lifecycle",
        "container-stats": "collect_stats",
        "docker-storage": "collect_storage",
        "virtual-disk": "collect_disk",
        "diagnostics": "collect_diagnostics",
        "history": "collect_history",
        "developer": "classify_network",
    }
    stopped = Event()

    def collect(budget, *args, **kwargs):
        if budget.stop.wait(3):
            stopped.set()
        return Observation("available", "too late", 1)

    monkeypatch.setattr(dashboard_resources, adapters[job], collect)

    async def run():
        app = Dashboard("fixture", interval=120)
        async with app.run_test(size=(120, 40)) as pilot:
            await until(lambda: app.frame)
            await pilot.press(*keys)
            if job == "container-stats":
                await until(lambda: app.sources["lifecycle"].value and app.entries)
                await pilot.press("/", *"preview-green", "enter", "m")
            elif job == "developer":
                app.collect_development(force=True)
            await until(lambda: job in app.scheduler.running)
            await pilot.press("q")
        await until(stopped.is_set)
        assert app.sources[job].value is None

    asyncio.run(run())


def test_native_gate_rejects_duplicate_expired_provider_until_physically_finished():
    gate = diagnose_collect.SourceGate()
    release, finished = Event(), Event()

    def blocked(_):
        try:
            assert release.wait(3)
        finally:
            finished.set()
        return Observation("available", "late", 1)

    try:
        assert (
            diagnose_collect._parallel({"cpu": (0.01, blocked)}, gate=gate)[
                "cpu"
            ].status
            == "timed_out"
        )
        second = diagnose_collect._parallel(
            {"cpu": (1, lambda _: pytest.fail("second worker"))}, gate=gate
        )
        assert second["cpu"].limitations == ("previous_source_call_still_unwinding",)
    finally:
        release.set()
    assert finished.wait(2)
    deadline = monotonic() + 2
    while monotonic() < deadline:
        if gate.claim("cpu"):
            gate.release("cpu")
            return
        Event().wait(0.01)
    pytest.fail("physical worker did not release its source")


def test_large_lifecycle_table_caps_materialized_rows_and_sanitizes_metadata(
    monkeypatch, demo
):
    original = dashboard_resources.collect_lifecycle

    def large(*args, **kwargs):
        result = original(*args, **kwargs)
        row = result.data.capture.records[0]
        records = tuple(
            replace(row, identifier=f"{i:064x}", name=f"fixture-{i:04d}[red]\x1b[2J")
            for i in range(5000)
        )
        payload = replace(
            result.data, capture=replace(result.data.capture, records=records)
        )
        return replace(result, data=payload)

    monkeypatch.setattr(dashboard_resources, "collect_lifecycle", large)

    async def run():
        app = Dashboard("fixture", interval=120)
        async with app.run_test(size=(120, 40)) as pilot:
            await until(lambda: app.frame)
            await pilot.press("3")
            await until(lambda: app.active == DOCKER and len(app.entries) == 5000)
            table = app.widget("#table", DataTable)
            assert table.row_count == 100
            await pilot.press("right_square_bracket")
            assert app.page == 1 and table.row_count == 100
            await pilot.press("/", *"fixture-4999", "enter")
            assert table.row_count == 1
            await pilot.press("enter")
            assert "[red]" in str(
                app.screen.query_one(".sheet-body").children[0].content
            )
            assert "\x1b[2J" not in str(
                app.screen.query_one(".sheet-body").children[0].content
            )

    asyncio.run(run())


def test_docker_stats_for_shallow_record_follow_listing_generation(monkeypatch, demo):
    original = dashboard_resources.collect_lifecycle

    def shallow(*args, **kwargs):
        result = original(*args, **kwargs)
        row = next(row for row in result.data.capture.records if row.state == "running")
        lifecycle = replace(result.data.capture, records=(replace(row, detail=None),))
        return replace(result, data=replace(result.data, capture=lifecycle))

    def sampled(_, row, observed):
        return Observation(
            "available",
            dashboard_resources.ContainerStats(
                row.identifier,
                dict.fromkeys(
                    (
                        "cpu_percent",
                        "memory_bytes",
                        "memory_limit_bytes",
                        "network_received_bytes",
                        "network_sent_bytes",
                        "block_read_bytes",
                        "block_written_bytes",
                    ),
                    1,
                ),
                "fixture-start",
                observed,
            ),
            1,
        )

    monkeypatch.setattr(dashboard_resources, "collect_lifecycle", shallow)
    monkeypatch.setattr(dashboard_resources, "collect_stats", sampled)

    async def run():
        app = Dashboard("fixture", interval=120)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.press("3")
            await until(lambda: app.entries and "lifecycle" not in app.jobs)
            await pilot.press("m")
            await until(lambda: app.sources["container-stats"].value)
            assert "Stats " in app.entries[0][1].detail
            await pilot.press("r")
            await until(lambda: "lifecycle" not in app.jobs)
            assert "Stats " not in app.entries[0][1].detail

    asyncio.run(run())
