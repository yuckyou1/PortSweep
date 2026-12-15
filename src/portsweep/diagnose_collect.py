"""Capture bounded observations once, independently of diagnostic rules."""

import os
import socket
import time
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread

from portsweep import (
    development,
    docker,
    docker_metrics,
    docker_resources,
    inventory,
    resource_view,
    resources,
)
from portsweep.diagnose_model import Capture, Observation, number
from portsweep.inventory_view import verified_process
from portsweep.projects import Attributor

MAX_ENDPOINTS = 8192
MAX_OWNERS = 1024
MAX_DETAIL = 64
MAX_COMPARISONS = 16
SOURCE_CATEGORIES = {
    "sockets": "network",
    "development": "network",
    "memory": "system",
    "cpu": "system",
    "processes": "system",
    "working_sets": "system",
    "filesystems": "storage",
    "docker_lifecycle": "docker",
    "docker_storage": "storage",
    "virtual_disk": "storage",
}


@dataclass(frozen=True, slots=True)
class SocketCapture:
    inventory: inventory.Inventory
    identity_issues: int = 0
    discarded: int = 0


@dataclass(frozen=True, slots=True)
class DevelopmentListener:
    endpoint: inventory.Endpoint
    runtime: str | None
    project: str | None


@dataclass(frozen=True, slots=True)
class RestartChange:
    identifier: str
    before: int
    after: int
    first_at: float
    second_at: float


@dataclass(frozen=True, slots=True)
class LifecycleCapture:
    records: tuple[docker_resources.Record, ...]
    truncated: bool = False
    details_requested: bool = False
    detail_attempted: int = 0
    detail_read: int = 0
    restart_changes: tuple[RestartChange, ...] = ()
    detail_observed: float | None = None


@dataclass(frozen=True, slots=True)
class WorkingSets:
    applications: tuple[resource_view.Group, ...]
    projects: tuple[resource_view.Group, ...]
    ambiguous_projects: int = 0


def _stamp(status, data=None, notes=(), *, observed=None):
    return Observation(
        status, data, time.time() if observed is None else observed, notes
    )


def _section(section, *, observed=None):
    return _stamp(section.status, section.data, section.limitations, observed=observed)


def _timed_out():
    return Observation("timed_out", limitations=("collector_deadline_expired",))


class SourceGate:
    """Keep a source claimed until its actual worker returns."""

    def __init__(self):
        self._lock = Lock()
        self._active = set()

    def claim(self, name):
        with self._lock:
            if name in self._active:
                return False
            self._active.add(name)
            return True

    def release(self, name):
        with self._lock:
            self._active.remove(name)


def _parallel(jobs, *, stop=None, gate=None, followup=None):
    """Run one daemon worker per admitted source and bound foreground waits."""
    outcomes = SimpleQueue()
    pending = {}
    results = {}
    workers = []

    def collect(name, budget, read):
        try:
            outcome = read(budget)
        except (docker.DockerTimeout, TimeoutError):
            outcome = _timed_out()
        except (docker.DockerError, *resources.READ_ERRORS):
            outcome = Observation(
                "unavailable", limitations=("collector_query_failed",)
            )
        except Exception:
            outcome = Observation(
                "unavailable", limitations=("collector_response_invalid",)
            )
        finally:
            if gate is not None:
                gate.release(name)
        outcomes.put((name, time.monotonic(), outcome))

    def launch(name, seconds, read):
        if stop is not None and stop.is_set():
            results[name] = Observation("cancelled")
            return
        if gate is not None and not gate.claim(name):
            results[name] = Observation(
                "unavailable", limitations=("previous_source_call_still_unwinding",)
            )
            return
        budget = resources.Budget(time.monotonic() + seconds, Event())
        pending[name] = budget
        worker = Thread(
            target=collect,
            args=(name, budget, read),
            name=f"portsweep-diagnose-{name}",
            daemon=True,
        )
        workers.append(worker)
        try:
            worker.start()
        except RuntimeError:
            if gate is not None:
                gate.release(name)
            del pending[name]
            results[name] = Observation(
                "unavailable", limitations=("worker_launch_failed",)
            )

    try:
        for name, (seconds, read) in jobs.items():
            launch(name, seconds, read)
        while pending or followup is not None:
            if stop is not None and stop.is_set():
                results.update({name: Observation("cancelled") for name in pending})
                if followup is not None:
                    results[followup[0]] = Observation("cancelled")
                break
            if followup is not None:
                name, dependencies, seconds, read = followup
                if dependencies <= results.keys():
                    inputs = {key: results[key] for key in dependencies}
                    launch(name, seconds, lambda budget: read(budget, inputs))
                    followup = None
            if not pending:
                break
            wait = max(
                0,
                min(budget.deadline for budget in pending.values()) - time.monotonic(),
            )
            if stop is not None:
                wait = min(wait, 0.05)
            try:
                name, ended, outcome = outcomes.get(timeout=wait)
                if (budget := pending.pop(name, None)) is not None:
                    budget.stop.set()
                    results[name] = (
                        outcome if ended <= budget.deadline else _timed_out()
                    )
            except Empty:
                now = time.monotonic()
                for name, budget in tuple(pending.items()):
                    if now >= budget.deadline:
                        budget.stop.set()
                        results[name] = _timed_out()
                        del pending[name]
    finally:
        for budget in pending.values():
            budget.stop.set()
        grace = time.monotonic() + 0.2
        for worker in workers:
            if worker.ident is not None and worker.is_alive():
                worker.join(max(0, grace - time.monotonic()))
    return results


def normalize_sockets(value):
    """Reject contradictory owners before any conflict or attribution rule runs."""
    rows, conflicts, changed_pids, pid_times = {}, set(), set(), defaultdict(set)
    discarded = max(0, len(value.endpoints) - MAX_ENDPOINTS)
    for row in value.endpoints[:MAX_ENDPOINTS]:
        if (
            not isinstance(row, inventory.Endpoint)
            or row.protocol not in ("tcp", "udp")
            or (
                row.family not in (socket.AF_INET, socket.AF_INET6)
                or type(row.port) is not int
                or not 1 <= row.port <= 65535
                or not isinstance(row.address, str)
                or len(row.address) > 128
                or not isinstance(row.scope, inventory.Scope)
                or not isinstance(row.owner, inventory.Owner)
                or (row.pid is not None and (type(row.pid) is not int or row.pid <= 0))
            )
        ):
            discarded += 1
            continue
        key = row.protocol, row.family, row.address, row.port, row.pid
        process = (
            verified_process(row)
            if isinstance(row.owner.process, inventory.ProcessInfo)
            else None
        )
        if row.owner.status == inventory.OwnerStatus.VERIFIED and (
            process is None
            or row.pid is None
            or number(process.created, 253402300000) in (None, 0)
            or number(value.observed, 253402300000) in (None, 0)
            or process.created > value.observed
        ):
            conflicts.add(key)
            if row.pid is not None:
                changed_pids.add(row.pid)
        elif row.owner.status == inventory.OwnerStatus.CHANGED and row.pid is not None:
            changed_pids.add(row.pid)
        elif process is not None:
            pid_times[row.pid].add(process.created)
        if key in rows:
            discarded += 1
            if rows[key].owner != row.owner:
                conflicts.add(key)
                if row.pid is not None:
                    changed_pids.add(row.pid)
        else:
            rows[key] = row
    uncertain_pids = changed_pids | {
        pid for pid, times in pid_times.items() if len(times) > 1
    }
    changed = inventory.Owner(inventory.OwnerStatus.CHANGED)
    retained = tuple(
        replace(row, owner=changed)
        if key in conflicts or row.pid in uncertain_pids
        else row
        for key, row in rows.items()
    )
    issues = sum(row.owner.status == inventory.OwnerStatus.CHANGED for row in retained)
    coverage = "Partial" if value.usable and (discarded or issues) else value.coverage
    return SocketCapture(
        replace(
            value,
            endpoints=tuple(inventory.sort_endpoints(retained)),
            coverage=coverage,
        ),
        issues,
        discarded,
    )


def _network(budget):
    owners = 0

    def owner(pid, observed):
        nonlocal owners
        if not budget.active() or owners >= MAX_OWNERS:
            return inventory.Owner(inventory.OwnerStatus.UNAVAILABLE)
        owners += 1
        return inventory.read_owner(
            pid, observed, include_memory=False, include_account=False
        )

    value = normalize_sockets(inventory.collect(owner_reader=owner))
    observed = value.inventory
    status = {
        "Available": "available",
        "Partial": "partial",
        "Unsupported": "unsupported",
    }.get(observed.coverage, "unavailable")
    return _stamp(status, value, observed.notes, observed=observed.observed)


def restart_changes(first, second, first_at, second_at):
    if number(first_at, 253402300000) in (None, 0) or number(
        second_at, 253402300000
    ) in (None, 0):
        return ()
    if not 0 < second_at - first_at <= FRESH_WINDOW:
        return ()
    previous = {
        row.identifier: row
        for row in first
        if row.detail_status == "available" and row.detail
    }
    current = {
        row.identifier: row
        for row in second
        if row.detail_status == "available" and row.detail
    }
    if len(previous) != sum(
        row.detail_status == "available" and bool(row.detail) for row in first
    ) or (
        len(current)
        != sum(row.detail_status == "available" and bool(row.detail) for row in second)
    ):
        return ()
    result = []
    for identity in sorted(previous.keys() & current.keys()):
        prior, later = previous[identity].detail, current[identity].detail
        before, after = (
            docker_resources.integer(prior.restarts),
            docker_resources.integer(later.restarts),
        )
        created = docker_resources.timestamp(prior.created)
        if (
            created
            and prior.created == later.created
            and datetime.fromisoformat(created).timestamp() <= first_at + 2
            and before is not None
            and after is not None
            and after > before
        ):
            result.append(RestartChange(identity, before, after, first_at, second_at))
    return tuple(result)


FRESH_WINDOW = 30


def _docker_lifecycle(budget, deep, previous=None):
    with docker.local_query(
        budget=max(0, budget.deadline - time.monotonic() - 0.2), stop=budget.stop
    ) as query:
        if previous is not None:
            rows, truncated = previous.data.records, previous.data.truncated
            observed = previous.observed
        else:
            rows, truncated = docker_resources.listing(query)
            observed = time.time()
        data = LifecycleCapture(rows, truncated)
        if not deep or not rows:
            return _stamp(
                "partial" if truncated else "available", data, observed=observed
            )
        order = {"restarting": 0, "running": 1}
        selection = tuple(
            sorted(rows, key=lambda row: (order.get(row.state, 2), row.identifier))[
                :MAX_DETAIL
            ]
        )
        detailed = docker_resources.details(query, selection)
        first_at = time.time()
        enriched = {
            row.identifier: row for row in detailed if row.detail_status == "available"
        }
        compare = tuple(
            row
            for row in selection
            if (detail := enriched.get(row.identifier)) is not None
            and (row.state == "restarting" or (detail.detail.restarts or 0) > 0)
        )[:MAX_COMPARISONS]
        changes = ()
        if compare and budget.active():
            later = docker_resources.details(query, compare)
            changes = restart_changes(detailed, later, first_at, time.time())
        data = LifecycleCapture(
            tuple(enriched.get(row.identifier, row) for row in rows),
            truncated,
            True,
            len(selection),
            len(enriched),
            changes,
            first_at,
        )
        partial = truncated or len(enriched) < len(rows)
        notes = ("docker_details_are_bounded_and_non_atomic",)
        return _stamp(
            "partial" if partial else "available", data, notes, observed=observed
        )


def _docker_storage(budget):
    with docker.local_query(
        budget=max(0, budget.deadline - time.monotonic() - 0.2), stop=budget.stop
    ) as query:
        categories = docker_metrics.storage(query)
    partial = any(
        value is None or None in value.values() for value in categories.values()
    )
    return _stamp(
        "partial" if partial else "available", categories, ("docker_sizes_are_rounded",)
    )


def _desktop(budget, *, direct=False):
    from portsweep.docker_desktop import virtual_disk

    value = virtual_disk(budget=budget) if direct else virtual_disk()
    status = (
        "timed_out"
        if value.get("reason") == "observation_timed_out"
        else value["status"]
    )
    notes = (
        (value["reason"],)
        if "reason" in value
        else ("active_disk_attribution_unknown",)
    )
    return _stamp(status, value, notes)


def _processes(budget):
    value = resources.processes(
        budget,
        memory=True,
        cpu=False,
        ancestry=False,
        executable=True,
        private=False,
        needle=None,
    )
    if value is None:
        return Observation(
            "unavailable", limitations=("process_inventory_unavailable",)
        )
    keys = ("omitted", "unreadable", "identity_changed", "exited")
    partial = any(value.counts[key] for key in keys) or any(
        row.info.rss is None for row in value.rows
    )
    return _stamp("partial" if partial else "available", value)


@dataclass(frozen=True, slots=True)
class _Enrichment:
    development: Observation
    working_sets: Observation


def _enrich(budget, sockets, processes, *, enabled):
    attributor = Attributor()
    ambiguous = set()
    dev_source = Observation(
        "unavailable", limitations=("socket_observation_unavailable",)
    )
    group_source = Observation(
        "unavailable", limitations=("process_observation_unavailable",)
    )
    if sockets.usable:
        value = sockets.data.inventory
        classifier = development.Classifier(value, attributor=attributor)
        cutoff = time.monotonic() + max(0, budget.deadline - time.monotonic()) * (
            0.5 if processes.usable else 1
        )
        found = []
        incomplete = False
        for row in value.endpoints:
            if not budget.active() or time.monotonic() >= cutoff:
                incomplete = True
                break
            process = verified_process(row)
            if process is None or row.protocol != "tcp":
                continue
            classification = classifier.classify(row)
            if classification.confidence == development.Confidence.AMBIGUOUS:
                ambiguous.add((process.pid, process.created))
            if classification.conventional_only or classification.category not in (
                development.Category.DEVELOPMENT_APPLICATION,
                development.Category.DEVELOPMENT_INFRASTRUCTURE,
            ):
                continue
            candidate = attributor.attribute(process)
            root = os.path.normcase(str(candidate.root)) if candidate.root else None
            found.append(DevelopmentListener(row, classification.runtime, root))
        partial = incomplete or sockets.status == "partial"
        dev_source = _stamp(
            "partial" if partial else "available",
            (tuple(found), len(ambiguous)),
            ("development_classification_is_bounded_and_inferred",),
            observed=sockets.observed,
        )
    if "system" in enabled and processes.usable:
        rows = processes.data.rows
        ctx = resource_view.correlate(
            rows,
            budget,
            projects=True,
            network=False,
            classify=False,
            attributor=attributor,
        )
        options = {"memory": True, "cpu": False, "private": False}
        applications, _ = resource_view.groups(
            rows, "application", "memory", ctx, **options
        )
        projects, _ = resource_view.groups(rows, "project", "memory", ctx, **options)
        remaining = {
            key for key, (method, _) in ctx.projects.items() if method == "ambiguous"
        } - ambiguous
        evidence = WorkingSets(tuple(applications), tuple(projects), len(remaining))
        partial = (
            processes.status == "partial"
            or len(ctx.projects) < len(rows)
            or any(
                method in ("limit", "unavailable", "identity_changed")
                for method, _ in ctx.projects.values()
            )
        )
        group_source = _stamp(
            "partial" if partial else "available",
            evidence,
            ("working_sets_may_include_shared_pages",),
            observed=processes.observed,
        )
    return _stamp("available", _Enrichment(dev_source, group_source))


def capture(mode, categories, paths, *, stop=None, reuse=None, gate=None):
    started = time.time()
    selected = frozenset(categories)
    deep = mode == "deep"
    jobs = {
        "sockets": (1.8, _network),
        "memory": (1.2, lambda budget: _section(resources.host_memory(budget))),
        "cpu": (1.0, lambda budget: _section(resources.host_cpu(budget))),
        "filesystems": (
            1.4,
            lambda budget: _section(
                resources.filesystem_metrics(paths or (Path("."),), budget)
            ),
        ),
        "docker_lifecycle": (
            5.5 if deep else 1.95,
            lambda budget: _docker_lifecycle(budget, deep),
        ),
    }
    if deep:
        jobs.update(
            processes=(6.0, _processes),
            docker_storage=(16.0, _docker_storage),
            virtual_disk=(
                2.4,
                lambda budget: _desktop(budget, direct=gate is not None),
            ),
        )
    planned = {
        name: job for name, job in jobs.items() if SOURCE_CATEGORIES[name] in selected
    }
    sources = {
        name: Observation(
            "skipped",
            limitations=(
                "category_not_requested"
                if category not in selected
                else "requires_deep_mode",
            ),
        )
        for name, category in SOURCE_CATEGORIES.items()
    }
    for name, observation in (reuse or {}).items():
        if (
            name in planned
            and observation.current(started).usable
            and started - observation.observed <= 8
        ):
            sources[name] = observation
            del planned[name]

    def enrich(budget, inputs):
        now = time.time()
        return _enrich(
            budget,
            inputs.get("sockets", sources["sockets"]).current(now),
            inputs.get("processes", sources["processes"]).current(now),
            enabled=selected,
        )

    followup = (
        ("enrichment", {"sockets", "processes"} & planned.keys(), 3.0, enrich)
        if deep and selected & {"network", "system"}
        else None
    )
    outcomes = _parallel(planned, stop=stop, gate=gate, followup=followup)
    computed = outcomes.pop("enrichment", None)
    sources.update(outcomes)
    if computed is not None:
        for name in ("development", "working_sets"):
            if SOURCE_CATEGORIES[name] in selected:
                sources[name] = (
                    getattr(computed.data, name) if computed.usable else computed
                )
    finished = time.time()
    return Capture(
        started,
        finished,
        {key: value.current(finished) for key, value in sources.items()},
    )
