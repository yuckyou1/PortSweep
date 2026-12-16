"""Interactive local inventory dashboard. Imported only by ``portsweep top``."""

import os
import sys
from dataclasses import replace
from functools import partial
from threading import Event
from time import monotonic, time

from rich.text import Text
from textual import constants
from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.theme import Theme
from textual.widgets import Button, DataTable, Input, Static

from portsweep import dashboard_data as data
from portsweep import dashboard_views as ui
from portsweep import (
    inventory,
    management,
    network_diff,
)
from portsweep.dashboard_dialogs import (
    Details,
    FilterDialog,
    Impact,
    SnapshotName,
    plain,
)
from portsweep.dashboard_jobs import Jobs, SourceBusy
from portsweep.dashboard_workspace import Workspace
from portsweep.inventory_view import group_processes
from portsweep.output import literal, memory, uptime
from portsweep.reports import timestamp
from portsweep.snapshot_cli import LABELS

VIEWS = ui.VIEWS
PAGE = 100
SIDEBAR_AT = 110
SIDEBAR_WIDTH = 34
NUMERIC_COLUMNS = {
    "Available",
    "Bindings",
    "Containers",
    "Count",
    "CPU",
    "Known RSS",
    "Measured",
    "Owners",
    "PID",
    "Ports",
    "Reclaimable",
    "Reported",
    "Restart",
    "Restarts",
    "RSS",
    "Running",
    "Samples",
    "TCP/UDP",
    "Used",
}
CONTEXT_KEYS = {
    ui.OVERVIEW: (("1", "Network"), ("7", "Diagnostics")),
    ui.NETWORK: (
        ("/", "Search"),
        ("Enter", "Inspect"),
        ("f", "Filter"),
        ("k", "Impact"),
        ("g", "Group"),
        ("u", "Unresolved"),
        ("a", "Port"),
        ("s", "Sort"),
    ),
    ui.PROJECTS: (
        ("/", "Search"),
        ("Enter", "Inspect"),
        ("m", "Resources"),
        ("s", "Sort"),
    ),
    ui.DOCKER: (
        ("g", "View"),
        ("Enter", "Inspect"),
        ("m", "Sample"),
        ("x", "Cancel"),
        ("/", "Search"),
    ),
    ui.PROCESSES: (
        ("/", "Search"),
        ("Enter", "Inspect"),
        ("g", "Group"),
        ("m", "Private memory"),
        ("s", "Sort"),
    ),
    ui.STORAGE: (
        ("d", "Docker storage"),
        ("Enter", "Inspect"),
        ("m", "WSL disk"),
        ("x", "Cancel"),
    ),
    ui.DIAGNOSTICS: (
        ("d", "Deep"),
        ("x", "Cancel"),
        ("Enter", "Inspect"),
        ("f", "Severity"),
        ("g", "Category"),
        ("/", "Search"),
    ),
    ui.CHANGES: (
        ("b", "Baseline"),
        ("c", "Current"),
        ("t", "Saved"),
        ("g", "History"),
        ("n", "Snapshot"),
    ),
}
HELP = """0 Overview   1 Network   2 Projects   3 Docker   4 Changes
5 Storage    6 Processes   7 Diagnostics
Up/Down, PgUp/PgDn    Browse rows
[ and ]    Previous and next group of 100 rows
Enter    Inspect highlighted row and expand details
/    Search the current table; Network also supports port:3000 and pid:1234
s    Toggle sort; Network opens its sort chooser
f    Network filters or Diagnostic warning filter
g    Group Network/Processes/Docker, filter Diagnostic category, or switch Changes/History
u    Expand or collapse unresolved observations; Enter also toggles the section
r / p    Refresh current view / pause or resume automatic refresh
k    Preview termination from a verified Network row
a    Assess a selected process port and list candidate ports
m    Sample project resources, private memory, container stats or WSL disk on its view
d / x    Request Deep diagnostics or Docker storage / cancel collection on the current view
b / c / t    In Changes, select baseline / compare current / compare saved
n / l    In Changes, save a new snapshot / return to snapshot list
Tab / Shift+Tab    Move focus. Escape closes a dialog or leaves search.
? / q    Help / quit

Diagnostic and resource views offer read-only inspection.
Scheduled refresh covers Network and Overview while those views are active."""

CSS = """
Screen { background: $background; color: $text; }
#heading { height: 1; padding: 0 1; color: $primary; }
#refresh-state, #summary, #notice, #page, #controls { padding: 0 1; height: auto; max-height: 2; }
#refresh-state, #page, #controls { color: $text-muted; }
#summary { text-style: bold; }
#notice { color: $warning; }
#nav { height: 1; padding: 0 1; background: $surface; }
#nav Button { min-width: 0; width: auto; padding: 0; height: 1; border: none; background: $surface; }
#nav Button.active { background: $surface; color: $primary; text-style: bold underline; }
#nav Button:focus { text-style: reverse bold; }
.compact-nav #nav { layout: grid; grid-size: 4 2; grid-columns: 1fr; grid-rows: 1; height: 2; }
#search { height: 1; margin: 0 1; padding: 0 1; border: none; background: $surface; }
#search:focus { border: none; background: $panel; color: $primary; text-style: underline; }
#body { height: 1fr; margin: 0 1; }
#overview { height: 1fr; margin: 0 1; padding: 1 1 0 1; scrollbar-size: 1 1; }
#overview-content { height: auto; }
#body DataTable { width: 1fr; height: 1fr; background: $background; scrollbar-size: 1 1; }
DataTable > .datatable--header { background: $surface; color: $text; text-style: bold; }
DataTable > .datatable--cursor { background: $panel; color: $text; text-style: bold; }
#context { width: 34; height: 1fr; border-left: solid $surface; padding: 0 1; scrollbar-size: 1 1; }
.narrow #body { layout: vertical; }
.narrow #context { width: 1fr; height: 5; border-left: none; border-top: solid $surface; }
#keys { dock: bottom; height: 1; padding: 0 1; background: $surface; color: $text; }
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


class Dashboard(Workspace, App):
    CSS = CSS
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("ctrl+c", "interrupt", show=False, priority=True),
        *((key, f"view({index})", title) for key, index, title, _ in ui.NAVIGATION),
        ("slash", "search", "Search"),
        ("escape", "back", "Back"),
        ("s", "options('sort')", "Sort"),
        ("f", "options('protocol')", "Filter"),
        ("u", "toggle_unresolved", "Unresolved observations"),
        ("g", "group_view", "Group or switch context"),
        ("m", "more_resource", "Sample selected resource"),
        ("d", "deep_resource", "Collect detail"),
        ("x", "cancel_resource", "Cancel collection"),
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

    def __init__(
        self, version, *, interval=4, monochrome=False, initial_view=ui.NETWORK
    ):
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
        self.active = initial_view
        self.filters = data.Filters()
        self.query_text = ""
        self.unresolved_expanded = None
        self.frame = None
        self.collection_error = None
        self.paused = False
        self.notice = ""
        self.init_workspace()
        self.pending_refresh = False
        self.stop = Event()
        self.scheduler = Jobs(self.stop, self.job_changed)
        self.jobs = self.scheduler.names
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
        self.management_labels = {}
        self.summary = None
        self.projects = None
        self.docker = None
        self.docker_data = []
        self.docker_started = None
        self.context_times = {}
        self.context_errors = {}
        self.saved = ()
        self.baseline = None
        self.saved_selection = None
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
            self.scheduler.close(grace=0.25)
            for name, value in previous.items():
                setattr(constants, name, value)

    def compose(self):
        yield Static(
            Text.assemble(
                ("PortSweep", "bold"),
                (f"  {self.release}", "dim"),
            ),
            id="heading",
            markup=False,
        )
        yield Static("Collecting local inventory…", id="refresh-state", markup=False)
        yield Static(id="summary", markup=False)
        with Horizontal(id="nav"):
            for key, index, title, _ in ui.NAVIGATION:
                yield Button(f"{key} {title}", id=f"view-{index}")
        yield Input(
            placeholder="Search name, port:3000 or pid:1234", id="search", max_length=96
        )
        yield Static(id="controls", markup=False)
        with Horizontal(id="body"):
            yield DataTable(cursor_type="row", zebra_stripes=False, id="table")
            with VerticalScroll(id="context"):
                yield Static(id="details", markup=False)
        with VerticalScroll(id="overview"):
            yield Static(id="overview-content", markup=False)
        yield Static(id="page", markup=False)
        yield Static(id="notice", markup=False)
        yield Static(id="keys", markup=False)

    def widget(self, selector, widget_type=Static):
        return self.screen_stack[0].query_one(selector, widget_type)

    def on_mount(self):
        self.widget("#notice").display = False
        self.paint()
        self.focus_view()
        self.request_inventory()
        self.resource_context()
        self.set_interval(self.interval, self.auto_refresh)
        self.set_interval(1, self.paint_status)
        self.set_interval(0.15, self.scheduler.tick)

    def on_resize(self):
        self.call_after_refresh(self.paint)

    def on_unmount(self):
        self.scheduler.close()

    def focus_view(self):
        if self.active == ui.OVERVIEW:
            self.widget(f"#view-{self.active}", Button).focus()
        else:
            self.widget("#table", DataTable).focus()

    def check_action(self, action, parameters):
        if action in ("interrupt", "focus_next", "focus_previous"):
            return True
        if action == "quit" and not isinstance(self.focused, Input):
            return True
        if len(self.screen_stack) != 1:
            return False
        if isinstance(self.focused, Input):
            return action == "back"
        if action in {"preview", "advice", "toggle_unresolved"}:
            return self.active == ui.NETWORK
        if action == "search":
            return self.active != ui.OVERVIEW
        if action == "options":
            return self.active != ui.OVERVIEW
        if action in {"baseline", "compare", "snapshot_list", "new_snapshot"}:
            return self.active == ui.CHANGES and (
                not self.history_mode or action in ("snapshot_list", "new_snapshot")
            )
        if action == "group_view":
            return (
                self.active != ui.OVERVIEW
                and self.active != ui.PROJECTS
                and self.active != ui.STORAGE
            )
        if action == "more_resource":
            return self.active in (ui.PROJECTS, ui.PROCESSES, ui.DOCKER, ui.STORAGE)
        if action == "deep_resource":
            return self.active in (ui.STORAGE, ui.DIAGNOSTICS)
        return True

    async def action_quit(self):
        if self.jobs & {"action", "save"}:
            self.set_notice(
                "An authorized action is being verified. Wait for its outcome."
            )
            return
        self.scheduler.close()
        await super().action_quit()

    def action_interrupt(self):
        if self.jobs & {"action", "save"}:
            self.set_notice(
                "An authorized action is being verified. Wait for its outcome."
            )
            return
        self.scheduler.close()
        self.exit(130)

    def set_notice(self, text):
        self.notice = text
        notice = self.widget("#notice")
        notice.display = bool(text)
        notice.update(literal(text))

    def start_job(self, name, call, apply):
        lane = "authorized" if name in ("action", "save") else name
        seconds = (
            float("inf") if lane == "authorized" else 12 if name == "docker" else 6
        )
        shared = {
            "inventory": "sockets",
            "docker": "docker_lifecycle",
            "projects": "enrichment",
        }.get(name)

        def read(_budget):
            if shared is None:
                return call()
            if not self.source_gate.claim(shared):
                raise SourceBusy("A previous call is still finishing.")
            try:
                return call()
            finally:
                self.source_gate.release(shared)

        return self.scheduler.submit(
            name,
            read,
            lambda value, error, _: apply(value, error),
            seconds,
            lane,
        )

    def job_changed(self):
        if self.pending_refresh and "inventory" not in self.jobs:
            self.pending_refresh = False
            self.request_inventory()
        self.paint_status()

    def auto_refresh(self):
        if (
            not self.paused
            and self.preview is None
            and "preview" not in self.jobs
            and "action" not in self.jobs
            and "diagnostics" not in self.jobs
            and self.active in (ui.NETWORK, ui.OVERVIEW)
        ):
            self.request_inventory()
            if self.active == ui.OVERVIEW:
                self.resource_context()

    def request_inventory(self, manual=False):
        def collect():
            frame = inventory.collect(details=True, include_account=False)
            if not frame.usable:
                return frame, None, {}
            if len(frame.endpoints) > 8192:
                frame = replace(
                    frame,
                    endpoints=frame.endpoints[:8192],
                    coverage="Partial",
                    notes=(
                        *frame.notes,
                        "Dashboard socket sample is capped at 8,192 bindings.",
                    ),
                )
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
            self.management_labels.clear()
            self.collection_error = None
            selected = self.selection.get(0)
            if (
                selected is not None
                and selected != data.UNRESOLVED_KEY
                and (
                    selected[1] not in self.full_groups
                    or not any(
                        self.binding_key(row) == selected[2]
                        for row in self.full_groups[selected[1]].endpoints
                    )
                    if self.is_binding_key(selected)
                    else selected not in self.full_groups
                )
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
            if (
                self.active == ui.NETWORK
                and self.filters.development
                and not self.sources["developer"].fresh(15)
            ):
                self.collect_development()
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
        if self.active == ui.OVERVIEW:
            host = self.sources["host"]
            parts = [
                platform,
                "Refresh paused" if self.paused else f"Refresh every {self.interval}s",
            ]
            if not host.fresh(ui.FRESHNESS["host"]):
                parts.append(f"Host {host.describe(ui.FRESHNESS['host'])}")
            self.widget("#overview-content").update(ui.overview(self))
        elif self.active not in (ui.NETWORK, ui.PROJECTS) and not (
            self.active == ui.DOCKER and self.docker_mode == "mappings"
        ):
            parts = [
                platform,
                "Automatic refresh paused" if self.paused else "On-demand workspace",
            ]
            if self.active == ui.DIAGNOSTICS:
                self.widget("#controls").update(self.resource_status())
        self.widget("#refresh-state").update(literal("  |  ".join(parts)))
        self.paint_shortcuts()
        summary_widget = self.widget("#summary")
        summary_widget.display = self.active == ui.NETWORK and self.summary is not None
        if self.summary and summary_widget.display:
            summary = self.summary
            rss = memory(summary.rss) if summary.rss_known else "—"
            main = f"{summary.observed} bindings  ·  {summary.verified} verified owners  ·  {summary.unresolved} unresolved  ·  {rss} known RSS"
            if self.docker and not self.docker.error:
                main += f"  {len(self.docker_data)} Docker mappings"
            summary_widget.update(main)

    def action_view(self, index):
        if self.active == index:
            return
        self.active = index
        search = self.widget("#search", Input)
        with search.prevent(Input.Changed):
            search.value = (
                self.query_text if index == ui.NETWORK else self.queries.get(index, "")
            )
            search.placeholder = (
                "Search name, port:3000 or pid:1234"
                if index == ui.NETWORK
                else f"Search {VIEWS[index].lower()}"
            )
        self.page = 0
        self.view_epoch += 1
        self.set_notice("")
        self.paint()
        self.focus_view()
        self.load_context()

    def on_button_pressed(self, event):
        if event.button.id and event.button.id.startswith("view-"):
            self.action_view(int(event.button.id[-1]))

    def load_context(self, force=False):
        active = self.active
        epoch = self.view_epoch
        if (
            active in (ui.OVERVIEW, ui.PROCESSES, ui.STORAGE)
            or (active == ui.DOCKER and self.docker_mode != "mappings")
            or (active == ui.CHANGES and self.history_mode)
        ):
            self.resource_context()
            return
        if active == 3:

            def resolved(rows, error):
                if epoch != self.view_epoch:
                    if self.active == active:
                        self.load_context()
                    return
                if error:
                    self.context_errors[ui.CHANGES] = error
                    self.set_notice(error)
                else:
                    self.context_errors.pop(ui.CHANGES, None)
                    self.saved = rows
                    if self.saved_selection is not None:
                        self.selection[ui.CHANGES] = self.saved_selection
                        self.saved_selection = None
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
        if (
            not force
            and active == ui.PROJECTS
            and self.context_times.get(active) == self.frame.observed
        ):
            return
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
            if error:
                self.context_errors[active] = error
                self.set_notice(error)
            elif active == 1:
                self.context_errors.pop(active, None)
                self.context_times[active] = observed
                self.projects = value
                self.set_notice("Project associations are inferred from local markers.")
            else:
                reported, mappings = value
                if not reported.error or self.docker is None:
                    self.docker, self.docker_data = reported, mappings
                if reported.error:
                    self.context_errors[active] = reported.error
                else:
                    self.context_errors.pop(active, None)
                    self.context_times[active] = observed
                self.set_notice(
                    reported.error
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
        elif self.active == ui.DIAGNOSTICS:
            self.run_diagnostics("quick")
        elif self.active == ui.OVERVIEW:
            self.request_inventory(manual=True)
            self.resource_context(force=True)
        elif (
            self.active in (ui.PROCESSES, ui.STORAGE)
            or (self.active == ui.DOCKER and self.docker_mode != "mappings")
            or (self.active == ui.CHANGES and self.history_mode)
        ):
            self.resource_context(force=True)
        else:
            self.load_context(force=True)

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
        self.paint_shortcuts()

    def on_input_changed(self, event: Input.Changed):
        if event.input.id == "search":
            if self.active == ui.NETWORK:
                self.query_text = event.value
                self.unresolved_expanded = None
            else:
                self.queries[self.active] = event.value
            self.page = 0
            self.paint()

    def on_input_submitted(self, event: Input.Submitted):
        if event.input.id == "search":
            self.widget("#table", DataTable).focus()
            self.paint_shortcuts()

    def action_options(self, section):
        if self.active != ui.NETWORK:
            if section == "sort":
                self.action_sort_view()
            elif self.active == ui.DIAGNOSTICS:
                self.warning_filter = not self.warning_filter
                self.page = 0
                self.paint()
            return

        def resolved(filters):
            if filters:
                self.unresolved_expanded = None
                self.filters = filters
                if filters.development:
                    self.collect_development()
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
            self.paint_shortcuts()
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
        if self.active == ui.OVERVIEW:
            return False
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
        self.history_mode = False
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
                    self.saved_selection = value.id
                    self.action_snapshot_list()

            self.start_job("save", partial(data.save_snapshot, name), saved)
            self.set_notice("Capturing and saving the requested snapshot…")

        self.push_screen(SnapshotName(), resolved)

    def action_advice(self):
        if self.active != ui.NETWORK:
            return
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
        if self.active != ui.NETWORK:
            return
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
        selected_key = self.selection.get(ui.NETWORK)
        request_epoch = self.preview_epoch
        requested_frame = self.frame

        def resolved(preview, error):
            if (
                epoch != self.view_epoch
                or request_epoch != self.preview_epoch
                or self.selection.get(0) != selected_key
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

        self.start_job(
            "preview", partial(data.preview_process, self.full_groups[key]), resolved
        )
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
            developer = self.sources["developer"].value
            evidence = (
                developer.matches
                if developer and developer.frame is self.frame
                else None
            )
            groups = data.process_entries(
                self.frame,
                self.query_text,
                self.filters,
                expanded,
                development=evidence,
            )
            if not self.network_bindings:
                return groups
            return [
                (
                    ("binding", key, self.binding_key(row)),
                    replace(group, endpoints=(row,)),
                )
                for key, group in groups
                if not isinstance(group, data.UnresolvedSection)
                for row in group.endpoints
            ]
        if self.active == ui.OVERVIEW:
            return []
        if self.active == 1:
            rows_for_project = [
                ((rows[0][1].root or rows[0][1].method), (rows, stats))
                for rows, stats in self.projects or ()
            ]
            query = self.queries.get(ui.PROJECTS, "").strip().casefold()
            if query:
                rows_for_project = [
                    item
                    for item in rows_for_project
                    if query in (item[1][0][0][1].name or "unknown project").casefold()
                ]
            if ui.PROJECTS in self.sort_names:
                rows_for_project.sort(
                    key=lambda item: (
                        item[1][0][0][1].name or "unknown project"
                    ).casefold()
                )
            return rows_for_project
        if self.active == 2:
            if self.docker_mode != "mappings":
                return self.resource_entries()
            rows = self.docker_data
            if self.docker and not self.docker.error:
                rows = rows + [
                    (container, None, "no_published_mapping")
                    for container in self.docker.containers
                    if container.project and not container.mappings
                ]
            query = self.queries.get(ui.DOCKER, "").strip().casefold()
            if query:
                rows = [
                    row
                    for row in rows
                    if query in row[0].name.casefold()
                    or query in (row[0].project or "").casefold()
                ]
            if ui.DOCKER in self.sort_names:
                rows = sorted(rows, key=lambda row: row[0].name.casefold())
            return [((row[0].identifier, row[1]), row) for row in rows]
        if (
            self.active in (ui.PROCESSES, ui.STORAGE, ui.DIAGNOSTICS)
            or self.history_mode
        ):
            return self.resource_entries()
        if self.result is None:
            query = self.queries.get(ui.CHANGES, "").strip().casefold()
            rows = [row for row in self.saved if query in row.name.casefold()]
            if ui.CHANGES in self.sort_names:
                rows.sort(key=lambda row: row.name.casefold())
            return [(row.id, row) for row in rows]
        query = self.queries.get(ui.CHANGES, "").strip().casefold()
        return [
            ((row.kind, (row.before or row.after).key), row)
            for row in self.result[2].changes
            if not query
            or query
            in f"{(row.before or row.after).key.port} {LABELS[row.kind]}".casefold()
        ]

    @staticmethod
    def binding_key(row):
        return row.protocol, row.family, row.address, row.port

    @staticmethod
    def is_binding_key(key):
        return isinstance(key, tuple) and len(key) == 3 and key[0] == "binding"

    def is_resource_table(self):
        return (
            self.active in (ui.PROCESSES, ui.STORAGE, ui.DIAGNOSTICS)
            or (self.active == ui.DOCKER and self.docker_mode != "mappings")
            or (self.active == ui.CHANGES and self.history_mode)
        )

    def table_columns(self, width):
        if self.is_resource_table():
            return self.resource_columns(width)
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
        if isinstance(item, ui.Entry):
            return item.cells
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
                "Management": self.management_label(item),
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

    def management_label(self, item):
        # A presentation hint for this inventory. Preview and execution recheck safety.
        key = data.group_key(item)
        if key not in self.management_labels:
            self.management_labels[key] = data.capability(self.full_groups[key])
        return self.management_labels[key]

    def paint(self, *, follow_selection=True):
        if (
            self.stop.is_set()
            or not self.screen_stack
            or not self.screen_stack[0].query("#table")
        ):
            return
        self.paint_status()
        table = self.widget("#table", DataTable)
        width = self.size.width
        screen = self.screen_stack[0]
        screen.set_class(width < SIDEBAR_AT, "narrow")
        compact_nav = width < 76
        screen.set_class(compact_nav, "compact-nav")
        for key, index, title, short in ui.NAVIGATION:
            button = self.widget(f"#view-{index}", Button)
            button.set_class(index == self.active, "active")
            label = f"{key} {title if width >= 106 or 60 <= width < 76 else short}"
            if str(button.label) != label:
                button.label = label
            button.styles.width = "1fr" if compact_nav else len(label) + 2
        is_overview = self.active == ui.OVERVIEW
        self.widget("#search", Input).display = not is_overview
        self.widget("#body", Horizontal).display = not is_overview
        self.widget("#overview", VerticalScroll).display = is_overview
        if is_overview:
            self.paint_controls(0, 0)
            return
        self.entries = self.projection()
        self.entry_index = {key: index for index, (key, _) in enumerate(self.entries)}
        selected = self.entry_index.get(self.selection.get(self.active))
        if (
            (selected is None or not follow_selection)
            and self.entries
            and not (self.active == ui.NETWORK and self.selection_lost)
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
        columns = self.fit_columns(self.table_columns(width), width)
        keys = tuple((self.active, key) for key, _ in rows)
        values = tuple(self.table_cells(item, columns) for _, item in rows)

        def cell(value, column):
            result = Text(literal(value))
            if self.is_resource_table() and value in (
                "warning",
                "restarting",
                "unhealthy",
                "dead",
            ):
                result.stylize(
                    "bold" if self.no_color else f"bold {self.current_theme.warning}"
                )
            title, size = columns[column]
            result.truncate(size, overflow="ellipsis")
            if title in NUMERIC_COLUMNS:
                result.pad_left(size - result.cell_len)
            return result

        with table.prevent(DataTable.RowHighlighted, DataTable.RowSelected):
            if keys != self.painted or columns != self.columns:
                table.clear(columns=columns != self.columns)
                if columns != self.columns:
                    for index, (title, size) in enumerate(columns):
                        label = Text(title)
                        label.truncate(size, overflow="ellipsis")
                        if title in NUMERIC_COLUMNS:
                            label.pad_left(size - label.cell_len)
                        table.add_column(label, width=size, key=str(index))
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

    @staticmethod
    def fit_columns(columns, width):
        available = width - 3 - (SIDEBAR_WIDTH if width >= SIDEBAR_AT else 0)
        sizes = [size for _, size in columns]
        overflow = sum(sizes) + 2 * len(sizes) - available
        minimum = min(6, max(1, available // len(sizes) - 2))
        while overflow > 0 and max(sizes) > minimum:
            widest = max(range(len(sizes)), key=sizes.__getitem__)
            sizes[widest] -= 1
            overflow -= 1
        return tuple(
            (title, size) for (title, _), size in zip(columns, sizes, strict=True)
        )

    def paint_shortcuts(self):
        contextual = CONTEXT_KEYS[self.active]
        if self.active == ui.CHANGES:
            if self.history_mode:
                contextual = (("g", "Snapshots"), ("/", "Search"), ("Enter", "Inspect"))
            elif self.result:
                contextual = (
                    ("l", "Snapshots"),
                    ("Enter", "Evidence"),
                    ("n", "Snapshot"),
                )
        if isinstance(self.focused, Input):
            contextual = ()
            common = (("Enter", "Apply"), ("Esc", "Back"))
        else:
            common = (
                ("r", "Quick" if self.active == ui.DIAGNOSTICS else "Refresh"),
                ("p", "Resume" if self.paused else "Pause"),
                ("?", "Help"),
                ("q", "Quit"),
            )
            if self.size.width < 38:
                common = common[2:] + common[:2]
        accent = "" if self.no_color else self.current_theme.primary
        footer = self.widget("#keys")
        line = ui.shortcut_line(max(0, self.size.width - 2), common, contextual, accent)
        if footer.content != line:
            footer.update(line)

    def paint_controls(self, first, count):
        if self.active == ui.OVERVIEW or self.is_resource_table():
            controls = self.resource_status()
        elif self.active == 0:
            sort = self.filters.sort.replace("memory", "known RSS")
            parts = [
                f"Sort {sort}",
                self.filters.protocol or "TCP + UDP",
                self.filters.scope or "All scopes",
            ]
            if self.filters.development:
                evidence = self.sources["developer"].value
                parts.append(
                    "Developer evidence"
                    if evidence and evidence.frame is self.frame
                    else "Development port hints"
                )
            if self.network_bindings:
                parts.append("Individual bindings")
            controls = "  |  ".join(parts)
        elif self.active in (1, 2):
            acquired = self.context_times.get(self.active)
            controls = (
                f"Local context · Host sample {_clock(acquired)}"
                if acquired
                else "Local context on demand"
            )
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
            else:
                controls = f"Baseline  {baseline}"
        controls_widget = self.widget("#controls")
        controls_widget.display = bool(controls)
        controls_widget.update(literal(controls))
        listing = (
            ""
            if self.active == ui.OVERVIEW
            else (
                f"Rows {first + 1}–{first + count} of {len(self.entries)}  [ / ] pages"
                if count
                else "No rows in this view"
            )
        )
        page = self.widget("#page")
        page.display = bool(listing)
        page.update(listing)

    def paint_details(self):
        details = self.widget("#details")
        content = plain(self.detail_text(expanded=False))
        if details.content != content:
            details.content = content

    def detail_text(self, *, expanded):
        item = self.current_item()
        if self.is_resource_table():
            return self.resource_detail(item) if item else self.resource_empty()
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
            descriptions.append(self.project_rss(evidence.root))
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
        capability = self.management_label(group)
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
