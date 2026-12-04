import asyncio
import sys
from contextlib import ExitStack

import pytest

pytest.importorskip("textual")

from test_dashboard import select_first, until
from test_management_windows import disposable
from test_management_windows import (
    interactive_management_session as interactive_management_session,
)
from test_projects import listener

from portsweep import dashboard_data as data
from portsweep.dashboard import Dashboard
from portsweep.dashboard_dialogs import Details, Impact

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows live dashboard validation"
)


async def find_port(pilot, port):
    await pilot.press("slash", "ctrl+a", *str(port), "enter")
    await select_first(pilot)


def test_windows_dashboard_terminates_only_the_explicit_disposable_target():
    async def scenario():
        with disposable() as (child, tcp, udp), disposable() as (other, _, _):
            app = Dashboard("live", interval=100)
            async with app.run_test(size=(100, 30)) as pilot:
                await until(lambda: app.frame is not None)
                await find_port(pilot, tcp)
                assert app.current_item().process.pid == child.pid
                await pilot.press("r")
                await until(lambda: "inventory" not in app.jobs)
                assert app.current_item().process.pid == child.pid
                await pilot.press("k")
                await until(lambda: isinstance(app.screen, Impact))
                assert tcp in app.screen.body and udp in app.screen.body
                await pilot.press("escape")
                assert child.poll() is None and other.poll() is None
                await pilot.press("k")
                await until(lambda: isinstance(app.screen, Impact))
                await pilot.press("y", "e", "s", "enter")
                assert child.poll() is None
                await pilot.press("tab", "tab")
                assert app.screen.focused.id == "authorize"
                await pilot.press("enter")
                await until(lambda: isinstance(app.screen, Details))
                assert (
                    "no longer observed" in app.screen.body and child.poll() is not None
                )
                assert other.poll() is None

    asyncio.run(scenario())


def test_windows_dashboard_discards_stale_preview_before_pid_replacement():
    async def scenario():
        app = Dashboard("live", interval=100)
        async with app.run_test(size=(100, 30)) as pilot:
            with disposable() as (child, tcp, _):
                await until(
                    lambda: app.frame is not None and "inventory" not in app.jobs
                )
                app.request_inventory(manual=True)
                await until(lambda: "inventory" not in app.jobs)
                await find_port(pilot, tcp)
                assert app.current_item().process.pid == child.pid
                await pilot.press("k")
                await until(lambda: isinstance(app.screen, Impact))
            with disposable(int(tcp)) as (new, _, _):
                app.request_inventory(manual=True)
                await until(lambda: app.preview is None and app.selection_lost)
                await pilot.press("y", "e", "s", "enter")
                assert new.poll() is None

    asyncio.run(scenario())


def test_windows_dashboard_infers_two_disposable_project_roots_and_diffs(
    tmp_path, monkeypatch
):
    path = tmp_path / "database" / "history.sqlite3"
    monkeypatch.setattr(data, "history_path", lambda: path)

    async def scenario():
        app = Dashboard("live", interval=100)
        async with app.run_test(size=(120, 40)) as pilot:
            await until(lambda: app.frame is not None)
            await pilot.press("4")
            await until(lambda: "snapshots" not in app.jobs)
            await pilot.press("n", *"before")
            await pilot.click("#save-snapshot")
            await until(lambda: len(app.saved) == 1)
            with ExitStack() as stack:
                fixtures = {}
                for name in ("fixture-api", "fixture-worker"):
                    root = tmp_path / name
                    root.mkdir()
                    (root / "pyproject.toml").touch()
                    pid, port = stack.enter_context(listener(root))
                    fixtures[port] = pid, name
                await select_first(pilot)
                await pilot.press("b", "c")
                await until(lambda: app.result is not None)
                observed = {
                    row.after.key.port
                    for row in app.result[2].changes
                    if row.after is not None and row.kind == "newly_observed"
                }
                assert fixtures.keys() <= observed
                await pilot.press("1", "r")
                await until(lambda: "inventory" not in app.jobs)
                await pilot.press("2")
                await until(lambda: app.projects is not None)
                names = {
                    evidence.name
                    for bucket, _ in app.projects
                    for _, evidence in bucket
                }
                assert {name for _, name in fixtures.values()} <= names
            await pilot.press("4", "c")
            await until(lambda: "compare" not in app.jobs)
            assert not any(
                row.after and row.after.key.port in fixtures
                for row in app.result[2].changes
            )

    asyncio.run(scenario())
