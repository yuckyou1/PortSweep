"""Keyboard-focused dashboard dialogs."""

from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Select, Static

from portsweep import snapshots
from portsweep.dashboard_data import Filters
from portsweep.inventory import Scope
from portsweep.output import literal


def plain(value):
    return Text("\n".join(literal(line) for line in value.split("\n")))


class Dialog(ModalScreen):
    BINDINGS = [("escape", "close", "Cancel")]

    def action_close(self):
        self.dismiss(None)


class Details(Dialog):
    def __init__(self, title, body):
        super().__init__()
        self.title_text = title
        self.body = body

    def compose(self):
        with Vertical(classes="sheet"):
            yield Static(plain(self.title_text), classes="sheet-title")
            with VerticalScroll(classes="sheet-body"):
                yield Static(plain(self.body))
            yield Static("Esc  Close", classes="sheet-hint", markup=False)


class Impact(Dialog):
    BINDINGS = [("f5", "refresh", "Refresh")]

    def __init__(self, body):
        super().__init__()
        self.body = body

    def compose(self):
        with Vertical(classes="sheet"):
            yield Static("Termination impact", classes="sheet-title")
            with VerticalScroll(classes="sheet-body"):
                yield Static(plain(self.body))
            yield Static(
                "Type yes, then choose Terminate. Esc cancels. F5 refreshes.",
                classes="sheet-hint",
                markup=False,
            )
            yield Input(placeholder="Type yes", max_length=8, id="challenge")
            with Horizontal(classes="sheet-actions"):
                yield Button("Cancel", id="cancel-impact")
                yield Button(
                    "Terminate", id="authorize", variant="error", disabled=True
                )

    def on_mount(self):
        self.query_one("#challenge", Input).focus()

    def action_refresh(self):
        self.dismiss("refresh")

    def on_input_changed(self, event: Input.Changed):
        self.query_one("#authorize", Button).disabled = event.value != "yes"

    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss(
            event.button.id == "authorize"
            and self.query_one("#challenge", Input).value == "yes"
        )


class SnapshotName(Dialog):
    def compose(self):
        with Vertical(classes="sheet", id="snapshot-sheet"):
            yield Static("Save a fresh local snapshot", classes="sheet-title")
            yield Static(
                "Use 1–48 letters, numbers, underscores or hyphens. Start with a letter or number.",
                markup=False,
            )
            yield Input(placeholder="Snapshot name", max_length=48, id="snapshot-name")
            with Horizontal(classes="sheet-actions"):
                yield Button("Cancel", id="cancel-snapshot")
                yield Button(
                    "Save snapshot",
                    id="save-snapshot",
                    variant="primary",
                    disabled=True,
                )

    def on_mount(self):
        self.query_one("#snapshot-name", Input).focus()

    def on_input_changed(self, event: Input.Changed):
        self.query_one("#save-snapshot", Button).disabled = not snapshots.valid_name(
            event.value
        )

    def on_button_pressed(self, event: Button.Pressed):
        name = self.query_one("#snapshot-name", Input).value
        self.dismiss(
            name
            if event.button.id == "save-snapshot" and snapshots.valid_name(name)
            else None
        )


ORDERS = [
    (label, value)
    for label, value in (
        ("Port", "port"),
        ("Known RSS", "memory"),
        ("Endpoint count", "endpoints"),
        ("Uptime", "uptime"),
        ("Process name", "name"),
        ("PID", "pid"),
    )
]


class FilterDialog(Dialog):
    def __init__(self, filters, initial_focus):
        super().__init__()
        self.filters = filters
        self.initial_focus = initial_focus

    def compose(self):
        with Vertical(classes="sheet", id="filter-sheet"):
            yield Static("Inventory filters and sort order", classes="sheet-title")
            with VerticalScroll(classes="sheet-body"):
                yield Static("Sort by")
                yield Select(
                    ORDERS, value=self.filters.sort, allow_blank=False, id="sort"
                )
                yield Static("Protocol")
                yield Select(
                    [("Any protocol", "any"), ("TCP", "tcp"), ("UDP", "udp")],
                    value=self.filters.protocol or "any",
                    allow_blank=False,
                    id="protocol",
                )
                yield Static("Binding scope")
                yield Select(
                    [
                        ("Any scope", "any"),
                        ("Non-loopback", "non-loopback"),
                        *((scope.value, scope.value) for scope in Scope),
                    ],
                    value=self.filters.scope or "any",
                    allow_blank=False,
                    id="scope",
                )
                yield Checkbox(
                    "Development candidates", self.filters.development, id="development"
                )
            with Horizontal(classes="sheet-actions"):
                yield Button("Cancel", id="cancel-filters")
                yield Button("Apply", id="apply-filters", variant="primary")

    def on_mount(self):
        self.query_one(self.initial_focus, Select).focus()

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id != "apply-filters":
            self.dismiss(None)
            return
        sort = self.query_one("#sort", Select).value
        protocol = self.query_one("#protocol", Select).value
        scope = self.query_one("#scope", Select).value
        self.dismiss(
            Filters(
                sort,
                protocol if protocol != "any" else None,
                scope if scope != "any" else None,
                self.query_one(Checkbox).value,
            )
        )
