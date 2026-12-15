import asyncio
import socket
import time
from contextlib import contextmanager
from dataclasses import replace
from threading import Event
from types import SimpleNamespace

import pytest

pytest.importorskip("textual")

from textual.widgets import Button, DataTable, Input

from portsweep import dashboard_data as data
from portsweep import docker, inventory, management, storage
from portsweep.dashboard import Dashboard
from portsweep.dashboard_dialogs import Details, FilterDialog, Impact, SnapshotName


def binding(
    port,
    pid,
    *,
    name="node",
    family=socket.AF_INET,
    address="127.0.0.1",
    protocol="tcp",
    created=100.0,
    rss=12345,
):
    _, scope = inventory.classify_address(address, family)
    process = inventory.ProcessInfo(pid, created, name, f"/local/{name}", None, rss)
    return inventory.Endpoint(
        protocol,
        family,
        address,
        port,
        pid,
        scope,
        inventory.Owner(inventory.OwnerStatus.VERIFIED, process),
    )


def frame(*rows, coverage="Available", notes=()):
    return inventory.Inventory(rows, time.time(), coverage, notes)


async def until(condition):
    async with asyncio.timeout(8):
        while not condition():
            await asyncio.sleep(0.01)


def use_fixture(monkeypatch, *rows):
    current = [frame(*rows)]
    monkeypatch.setattr(inventory, "collect", lambda **_: current[0])
    return current


async def select_first(pilot):
    await pilot.press("enter")
    await pilot.pause()
    await pilot.press("escape")


def test_load_search_sort_filter_resize_and_keyboard_isolation(monkeypatch):
    use_fixture(
        monkeypatch,
        binding(3000, 42, name="[bold]\x1b[2Jnode"),
        binding(3001, 49, protocol="udp", rss=22222),
        binding(3002, 42),
    )

    async def scenario():
        app = Dashboard("fixture", interval=100, monochrome=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await until(lambda: app.frame is not None)
            assert app.current_theme.primary == "#eeeeee" and app.no_color
            await pilot.press("slash", "3", "0", "0", "0", "k", "q")
            assert app.query_text == "3000kq" and len(app.screen_stack) == 1
            await pilot.press("backspace", "backspace", "enter")
            assert app.widget("#table", DataTable).row_count == 1
            await pilot.press("enter")
            assert isinstance(app.screen, Details)
            assert "3000" in app.screen.body and "3002" in app.screen.body
            assert "\x1b" not in app.screen.body and "[bold]" in app.screen.body
            await pilot.press("escape", "s")
            assert isinstance(app.screen, FilterDialog)
            menu = app.screen
            await pilot.press("enter", "up", "enter")
            await pilot.click("#apply-filters")
            assert menu.filters.sort == "memory" and app.filters.sort == "port"
            await pilot.press("f")
            await pilot.press("enter", "down", "down", "enter")
            await pilot.click("#apply-filters")
            assert app.filters.protocol == "udp"
            assert app.widget("#table", DataTable).row_count == 0
            for size in ((100, 30), (120, 40), (160, 50), (210, 60), (80, 24)):
                await pilot.resize_terminal(*size)
                await pilot.pause()
                assert app.widget("#keys").region.width == size[0]
            await pilot.press("question_mark")
            assert isinstance(app.screen, Details) and "port:3000" in app.screen.body
            await pilot.press("escape", "ctrl+c")
        assert app.return_value == 130 and app.stop.is_set()

    asyncio.run(scenario())


def test_management_label_cache_tracks_full_footprint_and_resets_on_refresh(
    monkeypatch,
):
    first = binding(3000, 42)
    current = use_fixture(monkeypatch, first, binding(3001, 42))
    observations = []

    def capability(group):
        ports = {row.port for row in group.endpoints}
        observations.append(ports)
        return "Protected" if 3001 in ports else "Requires review"

    monkeypatch.setattr(data, "capability", capability)

    async def scenario():
        app = Dashboard("fixture", interval=120)
        async with app.run_test(size=(120, 40)) as pilot:
            await until(lambda: app.frame is not None)
            await pilot.press("/", *"3000", "enter")
            assert app.management_label(app.current_item()) == "Protected"
            assert observations == [{3000, 3001}]
            current[0] = frame(first)
            app.request_inventory(manual=True)
            await until(lambda: "inventory" not in app.jobs)
            assert app.management_label(app.current_item()) == "Requires review"
            assert observations == [{3000, 3001}, {3000}]

    asyncio.run(scenario())


def test_refresh_coalesces_preserves_selection_and_rejects_reused_pid(monkeypatch):
    first, other = binding(3000, 200), binding(4000, 300)
    current = use_fixture(monkeypatch, first, other)
    release, entered = Event(), Event()
    counts = []

    def capture(**_):
        counts.append(1)
        if len(counts) == 2:
            entered.set()
            assert release.wait(5)
        return current[0]

    monkeypatch.setattr(inventory, "collect", capture)

    async def scenario():
        app = Dashboard("fixture", interval=100)
        async with app.run_test() as pilot:
            await until(lambda: app.frame is not None)
            await select_first(pilot)
            assert app.selection[0] == (200, 100.0)
            await pilot.press("r", "r", "r")
            try:
                await until(entered.is_set)
                assert len(counts) == 2 and app.pending_refresh
                current[0] = frame(
                    replace(other, port=2000),
                    first,
                    coverage="Partial",
                    notes=("Synthetic restriction",),
                )
            finally:
                release.set()
            await until(lambda: len(counts) == 3 and "inventory" not in app.jobs)
            assert app.selection[0] == (200, 100.0) and app.frame.coverage == "Partial"
            current[0] = frame(coverage="Denied", notes=("Synthetic denial",))
            old = app.frame
            await pilot.press("r")
            await until(lambda: app.collection_error is not None)
            assert app.frame is old and "Stale" in str(
                app.widget("#refresh-state").content
            )
            current[0] = frame(binding(3000, 200, created=101.0))
            await pilot.press("r")
            await until(lambda: app.selection_lost)
            assert app.current_item() is None
            await pilot.press("k")
            assert "verified" in app.notice

    asyncio.run(scenario())


def test_unresolved_section_preserves_observations_and_searches_inside(monkeypatch):
    owner = inventory.Owner(inventory.OwnerStatus.DENIED)
    low, high = binding(3000, 42, rss=12), binding(9000, 88, rss=9999)
    tcp = replace(binding(41000, 4), owner=owner)
    udp6 = replace(
        binding(41000, 4, family=socket.AF_INET6, address="fe80::1%12", protocol="udp"),
        owner=owner,
    )
    unnamed = replace(
        binding(41001, 88),
        pid=None,
        owner=inventory.Owner(inventory.OwnerStatus.MISSING_PID),
    )
    use_fixture(monkeypatch, low, tcp, unnamed, high, udp6)
    monkeypatch.setattr(
        data, "preview_process", lambda _: pytest.fail("Unresolved action")
    )

    async def scenario():
        app = Dashboard("fixture", interval=100)
        async with app.run_test(size=(80, 24)) as pilot:
            await until(lambda: app.frame is not None)
            assert app.summary.verified == 2 and app.summary.unresolved == 3
            assert app.entries[0] == (
                data.UNRESOLVED_KEY,
                data.UnresolvedSection(3, False),
            )
            assert app.current_item().process.pid == 88
            await pilot.press("u", "k")
            assert "verified" in app.notice and isinstance(
                app.current_item(), data.UnresolvedSection
            )
            unresolved = [
                item.endpoints[0]
                for key, item in app.entries[1:]
                if item.process is None
            ]
            assert set(unresolved) == {tcp, udp6, unnamed}
            await pilot.press("down", "down", "k", "enter")
            assert isinstance(app.screen, Details)
            assert (
                "[fe80::1%12]:41000" in app.screen.body and "PID 4" in app.screen.body
            )
            assert "Unverified" in app.screen.body
            await pilot.press("escape", "u", "slash", *"41000", "enter")
            assert app.entries[0][1] == data.UnresolvedSection(2, True)
            assert {item.endpoints[0] for _, item in app.entries[1:]} == {tcp, udp6}
            assert app.summary.unresolved == 3
            await pilot.press("r")
            await until(lambda: "inventory" not in app.jobs)
            assert app.query_text == "41000" and app.entries[0][1].expanded
            selection = data.process_entries(
                app.frame, "pid:4", data.Filters(protocol="udp"), True
            )
            assert [item.endpoints[0] for _, item in selection[1:]] == [udp6]

    asyncio.run(scenario())


def test_automatic_inspection_and_responsive_table_use_only_cached_evidence(
    monkeypatch,
):
    monkeypatch.setattr(data, "sys", SimpleNamespace(platform="win32"))
    first = binding(3000, 42, name="node", rss=300000)
    second = binding(3001, 42, name="node", rss=300000, protocol="udp")
    protected = binding(2179, 200, name="vmms.exe", rss=100)
    use_fixture(monkeypatch, first, second, protected)
    monkeypatch.setattr(
        data, "context_projects", lambda _: pytest.fail("Project collection")
    )
    monkeypatch.setattr(
        data, "context_docker", lambda _: pytest.fail("Docker collection")
    )

    async def scenario():
        app = Dashboard("fixture", interval=100, monochrome=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await until(lambda: app.frame is not None)
            captured = app.frame
            table = app.widget("#table", DataTable)
            details = app.widget("#details")
            assert "node" in str(details.content) and "1 TCP / 1 UDP" in str(
                details.content
            )
            assert "Requires review" in str(details.content) and "Loopback" in str(
                details.content
            )
            await until(lambda: details.region.height >= 4)
            assert "2 ports / 2 binds" in app.cell_values[0]
            await pilot.press("down")
            assert "vmms.exe" in str(details.content) and "Protected" in str(
                details.content
            )
            for width, height in ((80, 24), (100, 30), (120, 40), (160, 50)):
                await pilot.resize_terminal(width, height)
                await pilot.pause()
                assert app.widget("#search", Input).region.height == 1
                assert details.region.height >= 3
                assert (
                    table.max_scroll_x == 0 and app.widget("#keys").region.height == 1
                )
                assert app.selection[0] == (200, 100.0)
            assert {title for title, _ in app.columns} >= {
                "Known RSS",
                "Scope",
                "TCP/UDP",
                "Management",
            }
            assert app.frame is captured and not app.jobs
            assert app.current_theme.panel == "#343434" and app.no_color

    asyncio.run(scenario())


def test_management_status_explains_platform_and_missing_metadata(monkeypatch):
    monkeypatch.setattr(data, "sys", SimpleNamespace(platform="darwin"))
    row = binding(3000, 42)
    group = data.select_groups(frame(row), "", data.Filters())[0]
    assert data.capability(group) == "Unsupported"
    group = replace(group, process=replace(group.process, executable=None))
    assert data.capability(group) == "Unverified"


def test_project_and_docker_views_are_opt_in_and_docker_error_is_actionable(
    monkeypatch, tmp_path
):
    use_fixture(monkeypatch, binding(3000, 31))
    calls = []
    from portsweep.projects import Attribution

    def project(host):
        calls.append("project")
        groups = data.select_groups(host, "", data.Filters())
        association = Attribution(
            "cwd_marker", tmp_path / "[red]demo", ("package.json",)
        )
        return [
            (
                [(groups[0], association)],
                {
                    "verified_processes": 1,
                    "tcp_endpoints": 1,
                    "udp_endpoints": 0,
                    "known_process_rss_bytes": 8192,
                    "ports": [{"port": 3000, "protocol": "tcp"}],
                    "binding_scopes": {"Loopback": 1},
                },
            )
        ]

    def refused():
        calls.append("docker")
        raise docker.DockerError("Docker endpoint refused: remote context.")

    monkeypatch.setattr(data, "context_projects", project)
    monkeypatch.setattr(docker, "list_containers", refused)

    async def scenario():
        app = Dashboard("fixture", interval=100)
        app.docker_mode = "mappings"
        async with app.run_test() as pilot:
            await until(lambda: app.frame is not None)
            assert calls == []
            await pilot.press("2")
            await until(lambda: app.projects is not None)
            await pilot.press("enter")
            assert (
                "[red]demo" in app.screen.body and str(tmp_path) not in app.screen.body
            )
            await pilot.press("escape", "3")
            await until(lambda: app.docker is not None)
            assert "remote context" in app.notice
            await pilot.press("r", "r", "1")
            assert calls == ["project", "docker"]

    asyncio.run(scenario())


def test_docker_compose_context_without_published_port_remains_separate(monkeypatch):
    use_fixture(monkeypatch, binding(3000, 31))
    container = docker.Container(
        "demo", "fixture-db", "synthetic", "running", "fixture", "db", False, ()
    )
    monkeypatch.setattr(docker, "list_containers", lambda: (container,))

    async def scenario():
        app = Dashboard("fixture", interval=100)
        app.docker_mode = "mappings"
        async with app.run_test() as pilot:
            await until(lambda: app.frame is not None)
            await pilot.press("3")
            await until(lambda: app.docker is not None)
            assert app.docker_data == []
            await pilot.press("enter")
            assert (
                "fixture-db" in app.screen.body
                and "Compose fixture / db" in app.screen.body
            )
            assert "No published host binding" in app.screen.body

    asyncio.run(scenario())


def test_preview_confirmation_cancellation_stale_refresh_and_guard(monkeypatch):
    row = binding(3000, 3141)
    other = binding(3001, 3141, protocol="udp")
    current = use_fixture(monkeypatch, row, other)
    monkeypatch.setattr(management, "snapshot", lambda: current[0])
    opened, sent = [], []

    @contextmanager
    def pin(plan):
        opened.append(plan)
        try:
            yield object()
        finally:
            opened.pop()

    def execute(plan, handle, **options):
        options["before_signal"]()
        sent.append(plan.target.pid)
        return management.Outcome("released", "Requested binding no longer observed.")

    monkeypatch.setattr(management, "pin", pin)
    monkeypatch.setattr(management, "execute", execute)

    async def scenario():
        app = Dashboard("fixture", interval=100)
        async with app.run_test(size=(80, 24)) as pilot:
            await until(lambda: app.frame is not None)
            await select_first(pilot)
            await pilot.press("k", "k")
            await until(lambda: isinstance(app.screen, Impact))
            assert (
                "3000" in app.screen.body and "3001" in app.screen.body and not opened
            )
            await pilot.press("enter", "escape")
            assert not sent
            await pilot.press("k")
            await until(lambda: isinstance(app.screen, Impact))
            await pilot.press("y", "e", "s", "enter")
            assert not sent and not app.screen.query_one("#authorize", Button).disabled
            await pilot.press("tab", "tab")
            assert app.screen.focused.id == "authorize"
            await pilot.press("shift+tab")
            assert app.screen.focused.id == "cancel-impact"
            await pilot.press("tab", "enter")
            await until(lambda: bool(sent))
            await until(lambda: isinstance(app.screen, Details))
            await pilot.press("escape")
            await until(lambda: "inventory" not in app.jobs)
            await pilot.press("k")
            await until(lambda: isinstance(app.screen, Impact))
            await pilot.press("y", "e", "s", "f5")
            await until(lambda: not isinstance(app.screen, Impact))
            assert sent == [3141]
            await until(lambda: "inventory" not in app.jobs)
            await pilot.press("k")
            await until(lambda: isinstance(app.screen, Impact))
            current[0] = frame(binding(3000, 3141, created=200.0))
            app.request_inventory(manual=True)
            await until(lambda: app.preview is None)
            assert app.selection_lost and "changed" in app.notice and not opened
            assert sent == [3141]

    asyncio.run(scenario())


def test_protected_docker_backend_uses_management_refusal(monkeypatch):
    row = binding(3000, 4242, name="com.docker.backend")
    use_fixture(monkeypatch, row)
    monkeypatch.setattr(management, "snapshot", lambda: frame(row))

    async def scenario():
        app = Dashboard("fixture", interval=100)
        async with app.run_test() as pilot:
            await until(lambda: app.frame is not None)
            await select_first(pilot)
            await pilot.press("k")
            await until(lambda: "protected" in app.notice)
            assert not isinstance(app.screen, Impact)

    asyncio.run(scenario())


def test_preview_expiry_and_cancellation_fail_before_pinning(monkeypatch):
    row = binding(3000, 4242)
    plan = management.prepare(frame(row), (management.Request(3000, "tcp"),), 4242)
    monkeypatch.setattr(management, "pin", lambda _: pytest.fail("opened stale handle"))
    with pytest.raises(management.ActionError, match="expired"):
        data.execute_preview(data.Preview(plan, (), 0), Event())
    event = Event()
    event.set()
    with pytest.raises(management.ActionError, match="cancelled"):
        data.execute_preview(data.Preview(plan, (), float("inf")), event)


@pytest.mark.parametrize("key", ["escape", "slash"])
def test_delayed_preview_cannot_interrupt_escape_or_search(monkeypatch, key):
    row = binding(3000, 3141)
    use_fixture(monkeypatch, row)
    plan = management.prepare(
        frame(row), (management.Request(row.port, row.protocol),), row.pid
    )
    entered, release = Event(), Event()

    def delayed(_group):
        entered.set()
        assert release.wait(5)
        return data.Preview(plan, (), float("inf"))

    monkeypatch.setattr(data, "preview_process", delayed)
    monkeypatch.setattr(
        data, "execute_preview", lambda *_: pytest.fail("cancelled preview was used")
    )

    async def scenario():
        app = Dashboard("fixture", interval=100)
        async with app.run_test() as pilot:
            await until(lambda: app.frame is not None)
            await select_first(pilot)
            await pilot.press("k")
            try:
                await until(entered.is_set)
                await pilot.press(key)
                if key == "slash":
                    await pilot.press("3", "0", "0", "0", "enter")
            finally:
                release.set()
            await until(lambda: "preview" not in app.jobs)
            assert not isinstance(app.screen, Impact) and app.preview is None

    asyncio.run(scenario())


def test_quit_cancels_ui_delivery_while_local_collection_unwinds(monkeypatch):
    entered, release, finished = Event(), Event(), Event()

    def collect(**_):
        entered.set()
        try:
            assert release.wait(5)
            return frame(binding(3000, 2030))
        finally:
            finished.set()

    monkeypatch.setattr(inventory, "collect", collect)

    async def scenario():
        app = Dashboard("fixture", interval=100)
        async with app.run_test() as pilot:
            await until(entered.is_set)
            await pilot.press("q")
            assert app.stop.is_set()
            release.set()
        await until(finished.is_set)
        assert app.frame is None

    try:
        asyncio.run(scenario())
    finally:
        release.set()


def test_dashboard_disables_textual_injected_input_capture_and_remote_drivers(
    monkeypatch,
):
    from textual import constants
    from textual.app import App

    monkeypatch.setenv("TEXTUAL", "devtools,debug")
    monkeypatch.setattr(constants, "DRIVER", "must_not_import_a_user_driver:Driver")
    monkeypatch.setattr(constants, "PRESS", "k,y,e,s,tab,tab,enter")
    monkeypatch.setattr(constants, "SCREENSHOT_DELAY", 0)
    monkeypatch.setattr(constants, "LOG_FILE", "must-not-write.log")

    def run(self):
        assert (
            not constants.PRESS
            and constants.SCREENSHOT_DELAY == -1
            and constants.LOG_FILE is None
        )
        assert not self.features and self.devtools is None

    monkeypatch.setattr(App, "run", run)
    Dashboard("fixture").run()
    assert constants.PRESS == "k,y,e,s,tab,tab,enter"


def test_page_window_is_bounded(monkeypatch):
    use_fixture(
        monkeypatch, *(binding(10000 + index, 1000 + index) for index in range(500))
    )

    async def scenario():
        app = Dashboard("fixture", interval=100)
        async with app.run_test() as pilot:
            await until(lambda: app.frame is not None)
            assert (
                len(app.entries) == 500
                and app.widget("#table", DataTable).row_count == 100
            )
            await pilot.press("right_square_bracket")
            assert app.page == 1 and app.widget("#table", DataTable).row_count == 100
            await pilot.click("#view-3")
            assert app.active == 3

    monkeypatch.setattr(data, "snapshot_summaries", tuple)
    asyncio.run(scenario())


def test_named_snapshot_ui_saves_and_compares_through_existing_engine(
    monkeypatch, tmp_path
):
    from test_snapshots import binding as snap_binding
    from test_snapshots import fixture

    from portsweep import snapshots

    use_fixture(monkeypatch, binding(3000, 42))
    path = tmp_path / "state" / "history.sqlite3"
    monkeypatch.setattr(data, "history_path", lambda: path)
    if __import__("sys").platform == "darwin":
        from contextlib import nullcontext

        monkeypatch.setattr(data.snapshot_store, "local_path", lambda _: nullcontext())

    def capture(name=None):
        return fixture(name) if name == "before" else fixture(name, snap_binding())

    monkeypatch.setattr(snapshots, "capture", capture)

    async def scenario():
        app = Dashboard("fixture", interval=100)
        async with app.run_test(size=(100, 30)) as pilot:
            await until(lambda: app.frame is not None)
            await pilot.press("4")
            await until(lambda: "snapshots" not in app.jobs)
            assert not path.exists()
            await pilot.press("n")
            assert isinstance(app.screen, SnapshotName)
            await pilot.press(*"before", "enter")
            assert not path.exists()
            await pilot.click("#save-snapshot")
            await until(lambda: len(app.saved) == 1)
            await select_first(pilot)
            await pilot.press("b", "c")
            await until(lambda: app.result is not None)
            assert app.result[2].changes[0].kind == "newly_observed"
            await pilot.press("l", "n", *"after")
            await pilot.click("#save-snapshot")
            await until(lambda: len(app.saved) == 2)
            await select_first(pilot)
            await pilot.press("t")
            await until(lambda: app.result is not None)
            assert app.result[1].summary.name == "after"
            assert app.result[2].changes[0].kind == "newly_observed"
            await pilot.press("l")
            with storage.open_history(path, write=True) as db, db:
                db.execute(
                    "UPDATE named_snapshot SET platform='linux' WHERE name='after'"
                )
            await select_first(pilot)
            await pilot.press("t")
            await until(lambda: app.result is not None)
            assert not app.result[2].coverage.compatible

    asyncio.run(scenario())
