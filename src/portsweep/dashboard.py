"""Interactive local inventory dashboard. Imported only by ``portsweep top``."""

import asyncio
import os
import sys
from functools import partial
from threading import Event
from time import monotonic

from rich.text import Text
from textual import constants
from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.theme import Theme
from textual.widgets import Button, DataTable, Input, Static

from portsweep import dashboard_data as data
from portsweep import (
    inventory,
    management,
    network_diff,
    snapshot_store,
    snapshots,
    storage,
)
from portsweep.dashboard_dialogs import (
    Details,
    FilterDialog,
    Impact,
    SnapshotName,
    plain,
)
from portsweep.inventory_view import group_processes
from portsweep.output import literal, memory, uptime
from portsweep.reports import timestamp
from portsweep.snapshot_cli import LABELS

VIEWS = ("Processes", "Projects", "Docker", "Changes")
PAGE = 100
SIDEBAR_AT = 110
SIDEBAR_WIDTH = 34
HELP = """1–4    Processes, Projects, Docker, Changes
Up/Down, PgUp/PgDn    Browse rows
[ and ]    Previous and next group of 100 rows
Enter    Inspect highlighted row and expand details
/    Search Processes by name, port:3000, or pid:1234
s / f    Sort and filter Processes
u    Expand or collapse unresolved observations; Enter also toggles the section
r / p    Refresh current view / pause automatic inventory refresh
k    Preview termination for a verified process
a    Assess a selected process port and list candidate ports
b / c / t    In Changes, select baseline / compare current / compare saved
n / l    In Changes, save a new snapshot / return to snapshot list
Tab / Shift+Tab    Move focus. Escape closes a dialog or leaves search.
? / q    Help / quit

Projects and Docker query local context on opening the view or pressing r.
All reachability and release statements are limited to observed evidence."""

CSS = """
Screen { background: $background; color: $text; }
#heading { height: 1; padding: 0 1; color: $primary; background: $surface; }
#refresh-state, #summary, #notice, #keys, #page, #controls { padding: 0 1; height: auto; max-height: 2; }
#refresh-state, #page, #controls { color: $text-muted; }
#summary { text-style: bold; }
#notice { color: $warning; }
#nav { height: 1; padding: 0 1; }
#nav Button { min-width: 9; width: auto; margin-right: 1; height: 1; border: none; background: $background; }
#nav Button.active { background: $surface; color: $primary; text-style: bold underline; }
#nav Button:focus { text-style: reverse bold; }
#search { height: 1; margin: 0 1; padding: 0 1; border: none; background: $surface; }
#search:focus { border: none; background: $panel; color: $primary; text-style: underline; }
#body { height: 1fr; margin: 0 1; }
#body DataTable { width: 1fr; height: 1fr; background: $background; scrollbar-size: 1 1; }
DataTable > .datatable--header { background: $surface; color: $text; text-style: bold; }
DataTable > .datatable--cursor { background: $panel; color: $text; text-style: bold; }
#context { width: 34; height: 1fr; border-left: solid $surface; padding: 0 1; scrollbar-size: 1 1; }
.narrow #body { layout: vertical; }
.narrow #context { width: 1fr; height: 5; border-left: none; border-top: solid $surface; }
#keys { background: $surface; color: $text; }
Dialog { align: center middle; background: $background 75%; }
.sheet { width: 76; max-width: 96%; height: 90%; max-height: 28; background: $surface; border: solid $primary; padding: 0 1; }
.sheet-title { height: auto; color: $primary; text-style: bold; margin-bottom: 1; }
.sheet-body { height: 1fr; }
.sheet-body Static { height: auto; }
.sheet-hint { height: auto; margin-top: 1; }
.sheet-actions { height: 3; align-horizontal: right; }
.sheet-actions Button { margin-left: 1; }
#snapshot-sheet { height: auto; }
#filter-sheet { max-height: 23; }
"""


def bind(row):
    address = literal(row.address)
    if ":" in address:
        address = f"[{address}]"
    return f"{row.protocol.upper()} {address}:{row.port} / {row.scope}"


def endpoint(change_binding):
    if change_binding is None:
        return "—"
    key = change_binding.key
    address = literal(key.address)
    if key.family == 6:
        address = f"[{address}]"
    return f"{key.protocol.upper()} {address}:{key.port} / {change_binding.scope}"


def _clock(value):
    stamp = timestamp(value)
    return stamp[11:19] + " UTC" if stamp else "—"


class Dashboard(App):
    CSS = CSS
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("ctrl+c", "interrupt", show=False, priority=True),
        *(
            (str(index), f"view({index - 1})", title)
            for index, title in enumerate(VIEWS, 1)
        ),
        ("slash", "search", "Search"),
        ("escape", "back", "Back"),
        ("s", "options('sort')", "Sort"),
        ("f", "options('protocol')", "Filter"),
        ("u", "toggle_unresolved", "Unresolved observations"),
        ("r", "refresh_view", "Refresh"),
        ("p", "pause_refresh", "Pause"),
        ("question_mark", "help_screen", "Help"),
        ("q", "quit", "Quit"),
        ("left_square_bracket", "page(-1)", "Previous rows"),
        ("right_square_bracket", "page(1)", "Next rows"),
        ("k", "preview", "Impact"),
        ("a", "advice", "Port context"),
        ("b", "baseline", "Set baseline"),
        ("c", "compare('current')", "Compare current"),
        ("t", "compare('saved')", "Compare saved"),
        ("l", "snapshot_list", "Snapshot list"),
        ("n", "new_snapshot", "Save snapshot"),
    ]

    def __init__(self, version, *, interval=4, monochrome=False):
        previous_no_color = os.environ.get("NO_COLOR")
        textual_features = os.environ.pop("TEXTUAL", None)
        if monochrome:
            os.environ["NO_COLOR"] = "1"
        try:
            super().__init__(ansi_color=True if monochrome else None)
        finally:
            if textual_features is not None:
                os.environ["TEXTUAL"] = textual_features
            if previous_no_color is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = previous_no_color
        accent = "#eeeeee" if monochrome else "#72cfc6"
        warning = "#eeeeee" if monochrome else "#edc484"
        self.register_theme(
            Theme(
                "portsweep",
                primary=accent,
                accent=accent,
                background="#11171b" if not monochrome else "#151515",
                surface="#1b252c" if not monochrome else "#262626",
                foreground="#edf0f1",
                panel="#20383c" if not monochrome else "#343434",
                warning=warning,
                error="#ffaaa5" if not monochrome else "#eeeeee",
                success=accent,
                dark=True,
            )
        )
        self.theme = "portsweep"
        self.animation_level = "none"
        self.release = version
        self.interval = interval
        self.active = 0
        self.filters = data.Filters()
        self.query_text = ""
        self.unresolved_expanded = None
        self.frame = None
        self.collection_error = None
        self.paused = False
        self.notice = ""
        self.jobs = set()
        self.pending_refresh = False
        self.stop = Event()
        self.selection = {}
        self.selection_lost = False
        self.view_epoch = 0
        self.columns = ()
        self.painted = ()
        self.cell_values = ()
        self.entries = []
        self.entry_index = {}
        self.page = 0
        self.page_keys = {}
        self.full_groups = {}
        self.summary = None
        self.projects = None
        self.docker = None
        self.docker_data = []
        self.docker_started = None
        self.context_times = {}
        self.saved = ()
        self.baseline = None
        self.result = None
        self.preview = None
        self.impact_screen = None
        self.preview_epoch = 0

    def get_driver_class(self):
        if sys.platform == "win32":
            from textual.drivers.windows_driver import WindowsDriver

            return WindowsDriver
        from textual.drivers.linux_driver import LinuxDriver

        return LinuxDriver

    def run(self, *args, **kwargs):
        # Textual supports developer-controlled auto input and file output through
        # environment-derived constants. The native dashboard needs neither.
        overrides = {"PRESS": "", "SCREENSHOT_DELAY": -1, "LOG_FILE": None}
        previous = {name: getattr(constants, name) for name in overrides}
        try:
            for name, value in overrides.items():
                setattr(constants, name, value)
            return super().run(*args, **kwargs)
        finally:
            for name, value in previous.items():
                setattr(constants, name, value)

    def compose(self):
        yield Static(
            Text.assemble(("PortSweep", "bold"), (f"  {self.release}", "dim")),
            id="heading",
            markup=False,
        )
        yield Static("Collecting local inventory…", id="refresh-state", markup=False)
        yield Static(id="summary", markup=False)
        with Horizontal(id="nav"):
            for index, title in enumerate(VIEWS):
                yield Button(f"{index + 1} {title}", id=f"view-{index}")
        yield Input(
            placeholder="Search name, port:3000 or pid:1234", id="search", max_length=96
        )
        yield Static(id="controls", markup=False)
        with Horizontal(id="body"):
            yield DataTable(cursor_type="row", zebra_stripes=False, id="table")
            with VerticalScroll(id="context"):
                yield Static(id="details", markup=False)
        yield Static(id="page", markup=False)
        yield Static(id="notice", markup=False)
        yield Static(id="keys", markup=False)

    def widget(self, selector, widget_type=Static):
        return self.screen_stack[0].query_one(selector, widget_type)

    def on_mount(self):
        self.paint()
        self.widget("#table", DataTable).focus()
        self.request_inventory()
        self.set_interval(self.interval, self.auto_refresh)
        self.set_interval(1, self.paint_status)

    def on_resize(self):
        self.call_after_refresh(self.paint)

    def on_unmount(self):
        self.stop.set()

    def check_action(self, action, parameters):
        if action in ("interrupt", "focus_next", "focus_previous"):
            return True
        if action == "quit" and not isinstance(self.focused, Input):
            return True
        if len(self.screen_stack) != 1:
            return False
        if isinstance(self.focused, Input):
            return action == "back"
        if action in {"search", "options", "preview", "advice", "toggle_unresolved"}:
            return self.active == 0
        if action in {"baseline", "compare", "snapshot_list", "new_snapshot"}:
            return self.active == 3
        return True

    async def action_quit(self):
        if "action" in self.jobs:
            self.set_notice(
                "An authorized action is being verified. Wait for its outcome."
            )
            return
        self.stop.set()
        await super().action_quit()

    def action_interrupt(self):
        if "action" in self.jobs:
            self.set_notice(
                "An authorized action is being verified. Wait for its outcome."
            )
            return
        self.stop.set()
        self.exit(130)

    def set_notice(self, text):
        self.notice = text
        self.widget("#notice").update(literal(text))

    def start_job(self, name, call, apply):
        if name in self.jobs or self.stop.is_set():
            return False
        self.jobs.add(name)

        async def run():
            result = error = None
            try:
                result = await asyncio.to_thread(call)
            except (
                management.ActionError,
                storage.StorageError,
                snapshots.CaptureError,
                snapshot_store.IncompatibleSchema,
            ) as exc:
                error = str(exc)
            except Exception:
                error = (
                    "The local operation failed. Retry or check PortSweep diagnostics."
                )
            finally:
                self.jobs.discard(name)
            if not self.stop.is_set():
                apply(result, error)

        self.run_worker(run(), name=name, exit_on_error=False)
        return True

    def auto_refresh(self):
        if (
            not self.paused
            and self.preview is None
            and "preview" not in self.jobs
            and "action" not in self.jobs
        ):
            self.request_inventory()

    def request_inventory(self, manual=False):
        def collect():
            frame = inventory.collect(details=True)
            if not frame.usable:
                return frame, None, {}
            groups = {
                data.group_key(group): group
                for group in group_processes(frame.endpoints)
            }
            return frame, data.summarize(frame), groups

        if self.start_job("inventory", collect, self.accept_inventory):
            self.paint_status()
        elif manual:
            self.pending_refresh = True

    def accept_inventory(self, captured, error):
        if error or not captured[0].usable:
            self.collection_error = (
                error or f"{captured[0].coverage}: {' '.join(captured[0].notes)}"
            )
            if self.preview is not None:
                self.invalidate_preview(
                    "Fresh inventory became unavailable. Request a new preview."
                )
        else:
            self.frame, self.summary, self.full_groups = captured
            self.collection_error = None
            selected = self.selection.get(0)
            if (
                selected is not None
                and selected != data.UNRESOLVED_KEY
                and selected not in self.full_groups
            ):
                self.selection.pop(0, None)
                self.selection_lost = True
                self.set_notice(
                    "The selected owner or binding is no longer observed. Choose a row to continue."
                )
            if self.preview is not None:
                try:
                    management.revalidate(self.preview.plan, self.frame)
                except management.ActionError:
                    self.invalidate_preview(
                        "Process identity or endpoint ownership changed. Request a new preview."
                    )
            if self.active in (1, 2) and self.active not in self.context_times:
                self.load_context()
        self.paint()
        if self.pending_refresh:
            self.pending_refresh = False
            self.request_inventory()

    def paint_status(self):
        if (
            self.stop.is_set()
            or not self.screen_stack
            or not self.screen_stack[0].query("#refresh-state")
        ):
            return
        if self.preview and monotonic() >= self.preview.expires:
            self.invalidate_preview("Confirmation expired. Request a new preview.")
        frame = self.frame
        platform = {"win32": "Windows", "linux": "Linux", "darwin": "macOS"}.get(
            sys.platform, sys.platform
        )
        state = (
            "Stale"
            if self.collection_error and frame
            else "Unavailable"
            if self.collection_error
            else "Refreshing"
            if "inventory" in self.jobs
            else "Observed"
        )
        parts = [
            state,
            platform,
            "Paused" if self.paused else f"Every {self.interval}s",
        ]
        if frame:
            from time import time

            parts.extend(
                (
                    f"{frame.coverage} visibility",
                    f"{_clock(frame.observed)} ({max(0, int(time() - frame.observed))}s ago)",
                )
            )
        if self.collection_error:
            parts.append(self.collection_error)
        elif frame and frame.notes:
            parts.append(frame.notes[0])
        self.widget("#refresh-state").update(literal("  |  ".join(parts)))
        if self.summary:
            summary = self.summary
            rss = memory(summary.rss) if summary.rss_known else "—"
            main = f"{summary.observed} bindings  ·  {summary.verified} verified owners  ·  {summary.unresolved} unresolved  ·  {rss} known RSS"
            if self.docker and not self.docker.error:
                main += f"  {len(self.docker_data)} Docker mappings"
            self.widget("#summary").update(main)

    def action_view(self, index):
        if self.active == index:
            return
        self.active = index
        self.page = 0
        self.view_epoch += 1
        self.set_notice("")
        self.paint()
        self.widget("#table", DataTable).focus()
        self.load_context()

    def on_button_pressed(self, event):
        if event.button.id and event.button.id.startswith("view-"):
            self.action_view(int(event.button.id[-1]))

    def load_context(self):
        active = self.active
        epoch = self.view_epoch
        if active == 3:

            def resolved(rows, error):
                if epoch != self.view_epoch:
                    if self.active == active:
                        self.load_context()
                    return
                if error:
                    self.set_notice(error)
                else:
                    self.saved = rows
                    if self.baseline and not any(
                        row.id == self.baseline.id for row in rows
                    ):
                        self.baseline = None
                        self.set_notice(
                            "The saved baseline is no longer present. Select it again."
                        )
                    self.paint()

            if self.start_job("snapshots", data.snapshot_summaries, resolved):
                self.set_notice("Reading local snapshot summaries…")
            return
        if active not in (1, 2):
            return
        if self.frame is None:
            self.set_notice("Waiting for local socket inventory…")
            return
        name = "projects" if active == 1 else "docker"
        if name in self.jobs:
            return
        if (
            active == 2
            and self.docker_started is not None
            and monotonic() - self.docker_started < 8
        ):
            self.set_notice(
                "Docker retrieval is limited to one request every eight seconds."
            )
            return
        if active == 2:
            self.docker_started = monotonic()
        observed = self.frame.observed
        retrieve = data.context_projects if active == 1 else data.context_docker

        def resolved(value, error):
            if epoch != self.view_epoch:
                return
            self.context_times[active] = observed
            if error:
                self.set_notice(error)
            elif active == 1:
                self.projects = value
                self.set_notice("Project associations are inferred from local markers.")
            else:
                self.docker, self.docker_data = value
                self.set_notice(
                    self.docker.error
                    or "Docker reports mappings. Host ownership remains independent."
                )
            self.paint()

        self.start_job(name, partial(retrieve, self.frame), resolved)
        self.set_notice(
            "Collecting bounded project context…"
            if active == 1
            else "Querying the approved local Docker endpoint…"
        )

    def action_refresh_view(self):
        if self.active == 0:
            self.set_notice("")
            self.request_inventory(manual=True)
        else:
            self.load_context()

    def action_pause_refresh(self):
        self.paused = not self.paused
        self.paint_status()
        if not self.paused:
            self.auto_refresh()

    def action_search(self):
        if "preview" in self.jobs:
            self.invalidate_preview(
                "Preview cancelled. Finish searching before requesting impact."
            )
        self.widget("#search", Input).focus()

    def on_input_changed(self, event: Input.Changed):
        if event.input.id == "search":
            self.query_text = event.value
            self.unresolved_expanded = None
            self.page = 0
            self.paint()

    def on_input_submitted(self, event: Input.Submitted):
        if event.input.id == "search":
            self.widget("#table", DataTable).focus()

    def action_options(self, section):
        def resolved(filters):
            if filters:
                self.unresolved_expanded = None
                self.filters = filters
                self.page = 0
                self.paint()

        self.push_screen(FilterDialog(self.filters, f"#{section}"), resolved)

    def action_help_screen(self):
        self.push_screen(Details("Keyboard shortcuts", HELP))

    def action_back(self):
        if "preview" in self.jobs:
            self.invalidate_preview("Preview cancelled. No termination attempted.")
        if isinstance(self.focused, Input):
            self.widget("#table", DataTable).focus()
        elif self.active == 3 and self.result is not None:
            self.action_snapshot_list()

    def action_page(self, step):
        next_page = max(0, min(self.page + step, (len(self.entries) - 1) // PAGE))
        if next_page != self.page:
            self.page = next_page
            self.paint(follow_selection=False)

    def action_toggle_unresolved(self):
        index = self.entry_index.get(data.UNRESOLVED_KEY)
        if index is None:
            return
        section = self.entries[index][1]
        self.unresolved_expanded = not section.expanded
        self.selection[0] = data.UNRESOLVED_KEY
        self.selection_lost = False
        self.paint()

    def current_item(self):
        key = self.selection.get(self.active)
        index = self.entry_index.get(key)
        if index is None or index // PAGE != self.page:
            return None
        return self.entries[index][1]

    def _select(self, token):
        key = self.page_keys.get(token)
        if key is None:
            return False
        self.selection[self.active] = key
        if self.active == 0:
            self.selection_lost = False
        self.paint_details()
        return True

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        self._select(event.row_key.value)

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        if not self._select(event.row_key.value):
            return
        if self.active == 0 and self.selection[0] == data.UNRESOLVED_KEY:
            self.action_toggle_unresolved()
            return
        self.push_screen(Details(VIEWS[self.active], self.detail_text(expanded=True)))

    def action_baseline(self):
        if self.result is None and (item := self.current_item()) is not None:
            self.baseline = item
            self.paint()
        else:
            self.set_notice("Select a saved snapshot first.")

    def action_compare(self, destination):
        if self.baseline is None:
            self.set_notice("Choose a baseline using b.")
            return
        target = (
            None
            if destination == "current"
            else self.current_item()
            if self.result is None
            else None
        )
        if destination == "saved" and target is None:
            self.set_notice("Return to the snapshot list with l and choose a target.")
            return
        epoch = self.view_epoch

        def resolved(value, error):
            if epoch != self.view_epoch:
                return
            if error:
                self.set_notice(error)
                return
            self.result = value
            self.selection.pop(3, None)
            self.page = 0
            self.set_notice("")
            self.paint()

        if self.start_job(
            "compare", partial(data.compare_snapshots, self.baseline, target), resolved
        ):
            self.set_notice(
                "Comparing with a fresh local capture…"
                if target is None
                else "Comparing the selected saved captures…"
            )

    def action_snapshot_list(self):
        self.view_epoch += 1
        self.result = None
        self.page = 0
        self.set_notice("")
        self.paint()
        self.load_context()

    def action_new_snapshot(self):
        if "save" in self.jobs:
            return

        def resolved(name):
            if not name:
                return

            def saved(value, error):
                self.set_notice(error or f"Snapshot {value.name} saved.")
                if not error and self.active == 3:
                    self.action_snapshot_list()

            self.start_job("save", partial(data.save_snapshot, name), saved)
            self.set_notice("Capturing and saving the requested snapshot…")

        self.push_screen(SnapshotName(), resolved)

    def action_advice(self):
        item = self.current_item()
        if (
            item is None
            or isinstance(item, data.UnresolvedSection)
            or self.collection_error
        ):
            self.set_notice(
                "Select an individual observation from a usable inventory first."
            )
            return
        row = item.endpoints[0]
        outcome, candidates = data.port_advice(
            self.frame, row.port, row.protocol, self.docker
        )
        text = f"{row.port}/{row.protocol}: {outcome.status.value.replace('_', ' ')}.\n"
        if outcome.reason:
            text += f"{outcome.reason}\n"
        text += f"Candidate ports: {', '.join(map(str, candidates)) or 'none observed'}\nCandidates are unreserved. Visibility and socket options can limit this assessment."
        self.push_screen(Details("Passive port assessment", text))

    def invalidate_preview(self, text):
        self.preview_epoch += 1
        self.preview = None
        dialog, self.impact_screen = self.impact_screen, None
        if dialog is not None and self.screen is dialog:
            dialog.dismiss(None)
        self.set_notice(text)

    def action_preview(self):
        item = self.current_item()
        if (
            item is None
            or isinstance(item, data.UnresolvedSection)
            or item.process is None
            or self.collection_error
        ):
            self.set_notice(
                "Select a verified current process before requesting impact."
            )
            return
        if self.preview or "preview" in self.jobs or "action" in self.jobs:
            return
        key, epoch = data.group_key(item), self.view_epoch
        request_epoch = self.preview_epoch
        requested_frame = self.frame

        def resolved(preview, error):
            if (
                epoch != self.view_epoch
                or request_epoch != self.preview_epoch
                or self.selection.get(0) != key
                or self.collection_error
                or len(self.screen_stack) != 1
                or isinstance(self.focused, Input)
            ):
                return
            if error:
                self.set_notice(error)
                return
            if key not in self.full_groups:
                self.set_notice("The selected process is no longer observed.")
                return
            # An ordinary refresh could have completed while the preview worker ran.
            if self.frame is not requested_frame:
                try:
                    management.revalidate(preview.plan, self.frame)
                except management.ActionError:
                    self.set_notice(
                        "The selected ownership changed. Request a fresh preview."
                    )
                    return
            if monotonic() >= preview.expires:
                self.set_notice("The preview expired. Request it again.")
                return
            self.open_impact(preview)

        self.start_job("preview", partial(data.preview_process, item), resolved)
        self.set_notice("Checking fresh ownership and management restrictions…")

    def open_impact(self, preview):
        self.preview = preview
        self.preview_epoch += 1
        epoch = self.preview_epoch
        plan = preview.plan
        target = plan.target
        warning = (
            "Windows terminates immediately. Unsaved data can be lost."
            if sys.platform == "win32"
            else "Signal: SIGTERM. A timeout triggers no escalation."
        )
        lines = [
            f"{literal(target.name or 'Unnamed process')}  /  PID {target.pid}",
            f"Created {timestamp(target.created) or 'unavailable'}",
            warning,
            f"Visible affected endpoints ({len(plan.affected)})",
            *(bind(row) for row in plan.affected),
            *preview.notes,
            f"Confirmation expires after {data.PREVIEW_SECONDS}s. Fresh ownership will be verified again.",
        ]

        def authorize(approved):
            dialog_is_current = self.preview is preview and self.preview_epoch == epoch
            if not dialog_is_current:
                return
            self.preview = self.impact_screen = None
            if approved == "refresh":
                self.request_inventory(manual=True)
                self.set_notice("Preview closed. Refreshing observed ownership.")
                return
            if approved is not True:
                self.set_notice("Cancelled. No termination attempted.")
                return

            def resolved(outcome, error):
                self.set_notice(error or outcome.detail)
                if outcome is not None:
                    details = [
                        outcome.detail,
                        *(f"Still observed: {bind(row)}" for row in outcome.bindings),
                    ]
                    if outcome.possible_restart:
                        details.append(
                            "A different process with the same name is visible on an affected port."
                        )
                    self.push_screen(Details("Termination outcome", "\n".join(details)))
                self.request_inventory(manual=True)

            self.start_job(
                "action", partial(data.execute_preview, preview, self.stop), resolved
            )
            self.set_notice(
                "Authorization received. Verifying the pinned target and endpoint ownership…"
            )

        self.impact_screen = Impact("\n".join(lines))
        self.push_screen(self.impact_screen, authorize)

    def projection(self):
        if self.active == 0:
            if not self.frame:
                return []
            expanded = self.unresolved_expanded
            if expanded is None:
                expanded = bool(
                    self.query_text.strip()
                    or self.filters.protocol
                    or self.filters.scope
                    or self.filters.development
                )
            return data.process_entries(
                self.frame, self.query_text, self.filters, expanded
            )
        if self.active == 1:
            return [
                ((rows[0][1].root or rows[0][1].method), (rows, stats))
                for rows, stats in self.projects or ()
            ]
        if self.active == 2:
            rows = self.docker_data
            if self.docker and not self.docker.error:
                rows = rows + [
                    (container, None, "no_published_mapping")
                    for container in self.docker.containers
                    if container.project and not container.mappings
                ]
            return [((row[0].identifier, row[1]), row) for row in rows]
        if self.result is None:
            return [(row.id, row) for row in self.saved]
        return [
            ((row.kind, (row.before or row.after).key), row)
            for row in self.result[2].changes
        ]

    def table_columns(self, width):
        if self.active == 0:
            available = width - 3 - (SIDEBAR_WIDTH if width >= SIDEBAR_AT else 0)
            fields = [("PID", 7), ("Ports / bindings", 19)]
            if available >= 65:
                fields.append(("Known RSS", 9))
            if available >= 85:
                fields.append(("Scope", 9))
            if available >= 109:
                fields.append(("TCP/UDP", 9))
            if available >= 54:
                fields.append(("Management", 15))
            remaining = available - 2 - sum(size + 2 for _, size in fields)
            return (("Process", max(9, remaining)), *fields)
        if self.active == 1:
            return (
                ("Inferred project", 23),
                ("Owners", 7),
                ("TCP/UDP", 9),
                ("Known RSS", 12),
                ("Evidence", 13),
            )
        if self.active == 2:
            return (
                ("Container", 18),
                ("Published", 16),
                ("Compose project", 16),
                ("Host match", 13),
            )
        if self.result is None:
            return (
                ("Snapshot", 24),
                ("UTC capture", 13),
                ("Bindings", 9),
                ("Visibility", 12),
            )
        return (("Port", 11), ("Observed change", 31), ("Evidence", 20))

    def table_cells(self, item, columns):
        if self.active == 0:
            if isinstance(item, data.UnresolvedSection):
                marker = "▾" if item.expanded else "▸"
                return tuple(
                    {
                        "Process": f"{marker} Unresolved",
                        "Ports / bindings": f"{item.matching} endpoints",
                        "Management": "Unverified",
                    }.get(title, "")
                    for title, _ in columns
                )
            owner = item.process
            endpoints = item.endpoints
            row = endpoints[0]
            port_count = len({endpoint.port for endpoint in endpoints})
            ports = (
                f"{row.port}/{row.protocol.upper()}"
                if len(endpoints) == 1
                else f"{port_count} port{'s' if port_count != 1 else ''} / {len(endpoints)} binds"
            )
            name = owner.name or "Unnamed process" if owner else "Unresolved owner"
            values = {
                "Process": name,
                "PID": str(owner.pid if owner else row.pid or "—"),
                "Ports / bindings": ports,
                "Known RSS": memory(owner.rss) if owner else "—",
                "Management": data.capability(self.full_groups[data.group_key(item)]),
            }
            for title, _ in columns:
                if title == "Scope":
                    scopes = {endpoint.scope for endpoint in endpoints}
                    values[title] = (
                        str(next(iter(scopes))).replace(
                            "Specific interface", "Interface"
                        )
                        if len(scopes) == 1
                        else "Mixed"
                    )
                elif title == "TCP/UDP":
                    tcp = sum(endpoint.protocol == "tcp" for endpoint in endpoints)
                    values[title] = f"{tcp}/{len(endpoints) - tcp}"
            return tuple(values[title] for title, _ in columns)
        if self.active == 1:
            rows, stats = item
            evidence = rows[0][1]
            return (
                evidence.name or "Unknown project",
                str(stats["verified_processes"]),
                f"{stats['tcp_endpoints']}/{stats['udp_endpoints']}",
                memory(stats["known_process_rss_bytes"]),
                evidence.method.replace("_", " "),
            )
        if self.active == 2:
            container, mapping, visibility = item
            if mapping is None:
                return (container.name, "No publish", container.project or "—", "—")
            return (
                container.name,
                f"{mapping.host_port} > {mapping.target_port}/{mapping.protocol}",
                container.project or "—",
                "Exact bind"
                if visibility == "exact_bind_observed"
                else "Uncertain"
                if visibility.endswith("incomplete_view")
                else "Not observed",
            )
        if self.result is None:
            return (
                item.name,
                _clock(item.started),
                str(item.endpoint_count),
                item.coverage,
            )
        binding = item.after or item.before
        label = (
            "Binding scope changed"
            if "binding_scope_changed" in item.flags
            else LABELS[item.kind]
        )
        if "new_wildcard_binding" in item.flags:
            label = (
                "Scope changed to wildcard"
                if "binding_scope_changed" in item.flags
                else "New wildcard bind"
            )
        evidence = {
            "limited_socket_visibility": "Limited visibility",
            "comparable_socket_visibility": "Comparable view",
            "same_verified_instance_unique_protocol_port": "Same instance",
            "exact_key_first_observed": "New exact binding",
            "verified_owner_sets_differ": "Owner sets differ",
            "owner_resolution_changed": "Resolution changed",
            "owner_comparison_unverified": "Ownership uncertain",
        }.get(item.evidence, "Inspect evidence")
        return (f"{binding.key.port}/{binding.key.protocol}", label, evidence)

    def paint(self, *, follow_selection=True):
        if (
            self.stop.is_set()
            or not self.screen_stack
            or not self.screen_stack[0].query("#table")
        ):
            return
        self.paint_status()
        table = self.widget("#table", DataTable)
        self.screen_stack[0].set_class(self.size.width < SIDEBAR_AT, "narrow")
        width = self.size.width
        for index in range(len(VIEWS)):
            self.widget(f"#view-{index}", Button).set_class(
                index == self.active, "active"
            )
        self.widget("#search", Input).display = self.active == 0
        self.entries = self.projection()
        self.entry_index = {key: index for index, (key, _) in enumerate(self.entries)}
        selected = self.entry_index.get(self.selection.get(self.active))
        if (
            self.active == 0
            and (selected is None or not follow_selection)
            and self.entries
            and not self.selection_lost
        ):
            selected = min(self.page * PAGE, len(self.entries) - 1)
            if (
                self.entries[selected][0] == data.UNRESOLVED_KEY
                and len(self.entries) > 1
            ):
                selected += 1
            self.selection[self.active] = self.entries[selected][0]
        if follow_selection and selected is not None:
            self.page = selected // PAGE
        self.page = min(self.page, max(0, (len(self.entries) - 1) // PAGE))
        first = self.page * PAGE
        rows = self.entries[first : first + PAGE]
        columns = self.table_columns(width)
        keys = tuple((self.active, key) for key, _ in rows)
        values = tuple(self.table_cells(item, columns) for _, item in rows)

        def cell(value, column):
            result = Text(literal(value))
            result.truncate(columns[column][1], overflow="ellipsis")
            return result

        with table.prevent(DataTable.RowHighlighted, DataTable.RowSelected):
            if keys != self.painted or columns != self.columns:
                table.clear(columns=columns != self.columns)
                if columns != self.columns:
                    for index, (title, width) in enumerate(columns):
                        table.add_column(title, width=width, key=str(index))
                self.table_revision = getattr(self, "table_revision", 0) + 1
                self.page_keys = {}
                for index, ((key, _), cells) in enumerate(
                    zip(rows, values, strict=True)
                ):
                    token = f"{self.table_revision}:{index}"
                    self.page_keys[token] = key
                    table.add_row(
                        *(cell(value, column) for column, value in enumerate(cells)),
                        key=token,
                    )
                self.painted, self.columns = keys, columns
            else:
                for token, (old, new) in zip(
                    self.page_keys,
                    zip(self.cell_values, values, strict=True),
                    strict=True,
                ):
                    for index, (previous, value) in enumerate(
                        zip(old, new, strict=True)
                    ):
                        if previous != value:
                            table.update_cell(token, str(index), cell(value, index))
            if selected is not None and first <= selected < first + len(rows):
                table.move_cursor(row=selected - first, animate=False)
        self.cell_values = values
        self.paint_controls(first, len(rows))
        self.paint_details()

    def paint_controls(self, first, count):
        if self.active == 0:
            sort = self.filters.sort.replace("memory", "known RSS")
            parts = [
                f"Sort {sort}",
                self.filters.protocol or "TCP + UDP",
                self.filters.scope or "All scopes",
            ]
            if self.filters.development:
                parts.append("Development candidates")
            controls = "  |  ".join(parts)
            keys = "/ Search  u Unresolved  Enter Inspect  k Impact  p Pause  ? Help  q Quit"
            if self.size.width >= 120:
                keys = "/ Search  s Sort  f Filter  u Unresolved  Enter Inspect  k Impact  a Port  r Refresh  p Pause  ? Help  q Quit"
        elif self.active in (1, 2):
            acquired = self.context_times.get(self.active)
            controls = (
                f"Local context · Host sample {_clock(acquired)}"
                if acquired
                else "Local context on demand"
            )
            keys = "1 Processes  2 Projects  3 Docker  4 Changes  Enter Details  r Refresh  ? Help  q Quit"
        else:
            baseline = (
                self.baseline.name if self.baseline else "choose a saved capture with b"
            )
            if self.result:
                old, new, comparison = self.result
                if comparison.coverage.compatible:
                    totals = network_diff.summary(comparison)
                    controls = f"{old.summary.name} > {new.summary.name or 'Current'}  |  {totals['added']} new · {totals['changed']} changed · {totals['not_observed']} not observed · {totals['inconclusive_ownership']} owner uncertainty"
                else:
                    controls = "Incompatible comparison · " + " ".join(
                        comparison.coverage.limitations
                    )
                keys = (
                    "l Snapshot list  Enter Evidence  n Save snapshot  ? Help  q Quit"
                )
            else:
                controls = f"Baseline  {baseline}"
                keys = "b Baseline  c Compare current  t Compare saved  n Save snapshot  r Refresh  ? Help  q Quit"
        self.widget("#controls").update(literal(controls))
        self.widget("#keys").update(keys)
        listing = (
            f"Rows {first + 1}–{first + count} of {len(self.entries)}  [ / ] pages"
            if count
            else "No rows in this view"
        )
        self.widget("#page").update(listing)

    def paint_details(self):
        details = self.widget("#details")
        content = plain(self.detail_text(expanded=False))
        if details.content != content:
            details.content = content

    def detail_text(self, *, expanded):
        item = self.current_item()
        if item is None:
            if self.active == 0 and self.frame is None and not self.collection_error:
                return "Collecting the first passive socket inventory…"
            if (
                self.active == 2
                and self.docker is not None
                and not self.docker.error
                and not self.entries
            ):
                return "The approved local Docker engine reported no published host mappings."
            if self.active == 3 and self.result:
                old, new, result = self.result
                visibility = (
                    f"Visibility {old.summary.coverage} > {new.summary.coverage}"
                )
                return "\n".join((visibility, *result.coverage.limitations))
            if self.active == 0 and self.selection_lost:
                return "Selection no longer observed. Move or press Enter to choose another row."
            messages = (
                "No matching process or binding.",
                "No local project evidence loaded.",
                "No Docker mappings loaded.",
                "No saved snapshots. Press n to create one.",
            )
            return (
                "Press Enter to inspect the highlighted row."
                if self.entries
                else messages[self.active]
            )
        if self.active == 0:
            return self.process_details(item, expanded)
        if self.active == 1:
            rows, stats = item
            evidence = rows[0][1]
            descriptions = [
                literal(evidence.name or "Unknown project"),
                literal(evidence.evidence),
                "Markers  " + (", ".join(evidence.markers) or "none visible"),
                f"{stats['verified_processes']} verified processes / {memory(stats['known_process_rss_bytes'])} known RSS",
                "Ports  "
                + ", ".join(
                    f"{row['port']}/{row['protocol']}" for row in stats["ports"][:20]
                ),
                "Scopes  "
                + ", ".join(
                    f"{scope} {count}"
                    for scope, count in stats["binding_scopes"].items()
                ),
            ]
            if expanded:
                descriptions.extend(
                    f"{literal(group.process.name or 'Unnamed')} (PID {group.process.pid})"
                    if group.process
                    else "Unresolved binding owner"
                    for group, _ in rows
                )
            return "\n".join(descriptions)
        if self.active == 2:
            owner, mapping, comparison = item
            lines = [
                literal(owner.name),
                f"Compose {literal(owner.project or 'unknown')} / {literal(owner.service or 'unknown')}",
                f"State  {literal(owner.state)}",
            ]
            if owner.host_network:
                lines.append("Host networking reported by Docker.")
            if mapping is None:
                lines.append(
                    "No published host binding was reported for this container."
                )
            else:
                lines.append(
                    f"{literal(mapping.address)} port {mapping.host_port} > {mapping.target_port}/{mapping.protocol} / {mapping.scope}"
                )
                lines.append(comparison.replace("_", " "))
            lines.append(
                "Docker mappings describe published local ports. Socket ownership and external reachability need separate evidence."
            )
            return "\n".join(lines)
        if self.result is None:
            return "\n".join(
                (
                    literal(item.name),
                    timestamp(item.started) or "Time unavailable",
                    f"{item.endpoint_count} bindings / {item.verified_count} fully verified",
                    f"{item.coverage} visibility / {memory(item.logical_bytes)} logical payload",
                )
            )
        old, new, result = self.result
        previous, current = item.before, item.after
        return "\n".join(
            (
                LABELS[item.kind],
                f"Before  {endpoint(previous)}",
                f"After   {endpoint(current)}",
                item.evidence.replace("_", " "),
                *(flag.replace("_", " ") for flag in item.flags),
                *(
                    f"{label}: {len(binding.identities)} verified owners"
                    for label, binding in (("Before", previous), ("After", current))
                    if binding is not None
                ),
                f"Visibility {old.summary.coverage} > {new.summary.coverage}",
                *result.coverage.limitations,
            )
        )

    def process_details(self, item, expanded):
        if isinstance(item, data.UnresolvedSection):
            return (
                f"{item.matching} matching unresolved endpoints / {self.summary.unresolved} total\n"
                "Each row is a separate observation.\n"
                f"Enter or u to {'collapse' if item.expanded else 'expand'} the section."
            )
        group = self.full_groups[data.group_key(item)]
        process = group.process
        bindings = group.endpoints
        capability = data.capability(group)
        if process:
            tcp = sum(row.protocol == "tcp" for row in bindings)
            lines = [
                f"{literal(process.name or 'Unnamed process')}  ·  PID {process.pid}",
                f"{memory(process.rss)} known RSS  ·  {capability}",
                f"{len(bindings)} bindings  ·  {tcp} TCP / {len(bindings) - tcp} UDP",
            ]
            if expanded:
                lines.extend(
                    (
                        f"Up {uptime(process.uptime(self.frame.observed))}",
                        f"Verified creation  {timestamp(process.created) or 'time unavailable'}",
                    )
                )
        else:
            row = bindings[0]
            lines = [
                f"Unresolved owner  ·  Reported PID {row.pid or '—'}",
                f"{row.owner.status}  ·  {capability}",
            ]
        rows = (
            bindings
            if expanded
            else bindings[: 1 if self.size.width < SIDEBAR_AT else 3]
        )
        lines.extend(bind(row) for row in rows)
        if not expanded and len(bindings) > len(rows) and self.size.width >= SIDEBAR_AT:
            lines.append(f"Enter to see all {len(bindings)} bindings.")
        if expanded:
            lines.append(
                "Fresh management verification is required before authorization."
            )
            if self.projects is not None and process:
                matches = [
                    evidence
                    for bucket, _ in self.projects
                    for candidate, evidence in bucket
                    if data.group_key(candidate) == data.group_key(group)
                ]
                if matches:
                    evidence = matches[0]
                    lines.append(
                        f"Project at {_clock(self.context_times.get(1))}: {literal(evidence.name or evidence.evidence)}"
                    )
            lines.append(f"Socket visibility  {self.frame.coverage}")
            if self.docker and not self.docker.error:
                ports = {(row.protocol, row.port) for row in bindings}
                matches = {
                    f"{literal(owner.name)} {mapping.host_port}/{mapping.protocol}"
                    for owner, mapping, _ in self.docker_data
                    if (mapping.protocol, mapping.host_port) in ports
                }
                lines.extend(
                    f"Docker reports {value} on this port" for value in sorted(matches)
                )
            lines.extend(self.frame.notes)
        return "\n".join(lines)
