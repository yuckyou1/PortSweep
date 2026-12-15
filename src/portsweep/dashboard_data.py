"""Dashboard projections and actions over PortSweep's existing local models."""

import sys
from dataclasses import dataclass
from functools import partial
from time import monotonic

from portsweep import (
    docker_cli,
    management,
    network_diff,
    project_cli,
    snapshot_store,
    snapshots,
    storage,
)
from portsweep.conflicts import PortView
from portsweep.inventory import Scope, sort_endpoints
from portsweep.inventory_view import ScanFilters, ScanSummary, ordered_groups
from portsweep.management_cli import DEFAULT_TIMEOUT
from portsweep.paths import history_path
from portsweep.projects import Attributor

PREVIEW_SECONDS = 35
UNRESOLVED_KEY = "unresolved"


@dataclass(frozen=True, slots=True)
class Filters:
    sort: str = "memory"
    protocol: str | None = None
    scope: str | None = None
    development: bool = False


@dataclass(frozen=True, slots=True)
class UnresolvedSection:
    matching: int
    expanded: bool


def group_key(group):
    if group.process is not None:
        return (group.process.pid, group.process.created)
    row = group.endpoints[0]
    return (row.protocol, row.family, row.address, row.port, row.pid)


def select_groups(inventory, query, filters, *, development=None):
    query = query.lower().strip()
    prefix, separator, term = query.partition(":")
    if not separator:
        prefix, term = (
            ("port", query)
            if query.isascii() and query.isdecimal()
            else ("name", query)
        )
    elif prefix not in ("pid", "port", "name"):
        prefix, term = "name", query
    if prefix in ("pid", "port") and not (
        term.isascii() and term.isdecimal() and len(term) <= 10
    ):
        return []
    rows = ScanFilters(
        protocol=filters.protocol,
        non_loopback=filters.scope == "non-loopback",
        development=filters.development and development is None,
        process=(term or None) if prefix == "name" else None,
        pid=int(term) if prefix == "pid" else None,
        port=int(term) if prefix == "port" else None,
    ).select(inventory)
    if filters.development and development is not None:
        rows = [
            row
            for row in rows
            if row.process is not None
            and ((row.process.pid, row.process.created), row.port) in development
        ]
    if filters.scope in tuple(Scope):
        rows = [row for row in rows if row.scope == filters.scope]
    return ordered_groups(sort_endpoints(rows, filters.sort), filters.sort)


def process_entries(inventory, query, filters, expanded, *, development=None):
    groups = select_groups(inventory, query, filters, development=development)
    verified = []
    unresolved = []
    for group in groups:
        destination = unresolved if group.process is None else verified
        destination.append((group_key(group), group))
    if unresolved:
        section = [(UNRESOLVED_KEY, UnresolvedSection(len(unresolved), expanded))]
        if expanded:
            section.extend(unresolved)
        return section + verified
    return verified


def capability(group):
    process = group.process
    if process is None:
        return "Unverified"
    if management.protected_program(process, group.endpoints):
        return "Protected"
    if not process.name or not process.executable:
        return "Unverified"
    if sys.platform not in ("win32", "linux"):
        return "Unsupported"
    return "Requires review"


def context_projects(inventory):
    return project_cli.group_associations(inventory.endpoints, Attributor())


def context_docker(inventory):
    view = docker_cli.capture()
    visible = docker_cli._visible(inventory)
    return view, [
        (container, mapping, docker_cli._visibility(mapping, visible, inventory))
        for container in view.containers
        for mapping in container.mappings
    ]


def summarize(inventory):
    return ScanSummary.from_endpoints(inventory, inventory.endpoints)


def port_advice(inventory, port, protocol, docker_view=None):
    view = PortView(inventory, protocol)
    excluded = (
        docker_view.published_ports(protocol)
        if docker_view and not docker_view.error
        else frozenset()
    )
    return view.assess(port), view.candidates(port, excluded=excluded)


def snapshot_summaries():
    path = history_path()
    with (
        snapshot_store.local_path(path),
        storage.open_history(path, allow_legacy=True) as db,
    ):
        return snapshot_store.list_summaries(db)


def save_snapshot(name):
    path = history_path()
    with snapshot_store.local_path(path):
        capture = snapshots.capture(name)
        body = snapshot_store.encode(capture)
        with storage.open_history(path, write=True, create=True) as db:
            return snapshot_store.save(db, capture, body)


def compare_snapshots(baseline, target):
    path = history_path()
    with (
        snapshot_store.local_path(path),
        storage.open_history(path, allow_legacy=True) as db,
    ):
        if db is not None:
            db.execute("BEGIN")
        old = snapshot_store.lookup(db, baseline.name)
        new = snapshot_store.lookup(db, target.name) if target else None
    if (
        old is None
        or old.summary.id != baseline.id
        or (target and (new is None or new.summary.id != target.id))
    ):
        raise storage.StorageError(
            "A saved snapshot changed or disappeared. Select it again."
        )
    if new is None:
        new = snapshots.capture()
    return old, new, network_diff.compare(old, new)


@dataclass(frozen=True, slots=True)
class Preview:
    plan: management.Plan
    notes: tuple[str, ...]
    expires: float

    def authorize(self, cancelled):
        if cancelled.is_set() or monotonic() >= self.expires:
            raise management.ActionError(
                "Authorization expired or was cancelled. Request a new preview."
            )


def preview_process(group):
    process = group.process
    if process is None:
        raise management.ActionError("The selected process identity is unverified.")
    fresh = management.snapshot()
    requests = tuple(
        dict.fromkeys(
            management.Request(row.port, row.protocol) for row in group.endpoints
        )
    )
    plan = management.prepare(fresh, requests, process.pid)
    if plan.target.created != process.created:
        raise management.ActionError(
            "The selected process instance changed. Select it again."
        )
    # Probe the real pin path and close the handle before waiting for input.
    with management.pin(plan):
        pass
    return Preview(plan, fresh.notes, monotonic() + PREVIEW_SECONDS)


def execute_preview(preview, cancelled):
    guard = partial(preview.authorize, cancelled)
    guard()
    with management.pin(preview.plan) as handle:
        return management.execute(
            preview.plan,
            handle,
            force=False,
            timeout=DEFAULT_TIMEOUT,
            before_signal=guard,
        )
