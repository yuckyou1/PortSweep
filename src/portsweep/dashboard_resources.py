"""Read-only dashboard adapters over the existing resource collectors."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, time

from portsweep import (
    development,
    diagnose_collect,
    diagnose_rules,
    docker,
    docker_desktop,
    docker_metrics,
    docker_resources,
    inventory,
    resource_view,
    resources,
    snapshot_store,
    storage,
)
from portsweep.diagnose_model import CATEGORIES, Observation, Thresholds
from portsweep.inventory_view import verified_process
from portsweep.paths import history_path


@dataclass(slots=True)
class Source:
    observation: Observation | None = None
    state: str = "idle"
    updated: float = 0
    attempted: float = 0
    note: str = ""

    @property
    def value(self):
        return self.observation.data if self.observation is not None else None

    def begin(self):
        self.state = "refreshing" if self.observation is not None else "loading"
        self.note = ""
        self.attempted = monotonic()

    def finish(self, observation):
        self.state = (
            "current" if observation.status == "available" else observation.status
        )
        self.note = (
            observation.limitations[0].replace("_", " ")
            if observation.limitations
            else ""
        )
        if observation.usable:
            self.observation = observation
            self.updated = monotonic()

    def fresh(self, seconds):
        return (
            self.state in ("current", "partial")
            and monotonic() - self.updated < seconds
        )

    def describe(self, seconds):
        state = self.state.replace("_", " ").capitalize()
        if self.state == "idle":
            return "On demand"
        if self.observation is None:
            return state
        age = max(0, int(time() - self.observation.observed))
        if self.state in ("current", "partial"):
            return f"{state if self.fresh(seconds) else 'Stale'} · {age}s ago"
        if self.state == "refreshing":
            return f"Refreshing · {age}s ago"
        return f"Stale · {state.lower()} · {age}s ago"


@dataclass(frozen=True, slots=True)
class Host:
    sections: dict


@dataclass(frozen=True, slots=True)
class Processes:
    capture: resources.ProcessCapture
    groups: dict
    private: bool


@dataclass(frozen=True, slots=True)
class ProjectResources:
    process_observed: float
    by_root: dict
    groups: tuple


@dataclass(frozen=True, slots=True)
class DeveloperEvidence:
    frame: inventory.Inventory
    roles: dict
    matches: frozenset


@dataclass(frozen=True, slots=True)
class DockerLifecycle:
    capture: diagnose_collect.LifecycleCapture
    overlaps: frozenset
    counts: dict


@dataclass(frozen=True, slots=True)
class ContainerStats:
    identity: str
    values: dict
    started: str | None = None
    listing_observed: float | None = None


@dataclass(frozen=True, slots=True)
class History:
    rows: tuple
    coverage: dict
    truncated: bool


def collect_host(budget, *, gate=None):
    sections = diagnose_collect._parallel(
        {
            "cpu": (
                1.0,
                lambda clock: diagnose_collect._section(resources.host_cpu(clock)),
            ),
            "memory": (
                1.2,
                lambda clock: diagnose_collect._section(resources.host_memory(clock)),
            ),
            "filesystems": (
                1.4,
                lambda clock: diagnose_collect._section(
                    resources.filesystem_metrics((Path("."),), clock)
                ),
            ),
        },
        stop=budget.stop,
        gate=gate,
    )
    present = sum(value.usable for value in sections.values())
    if not present:
        status = (
            "timed_out"
            if any(value.status == "timed_out" for value in sections.values())
            else "unavailable"
        )
        return Observation(status, limitations=("host_sources_unavailable",))
    status = (
        "available"
        if all(value.status == "available" for value in sections.values())
        else "partial"
    )
    return Observation(status, Host(sections), time())


def collect_processes(budget, private=False):
    captured = resources.processes(
        budget,
        memory=True,
        cpu=True,
        ancestry=True,
        executable=True,
        private=private,
        needle=None,
    )
    if captured is None:
        return Observation(
            "unavailable", limitations=("process_inventory_unavailable",)
        )
    context = resource_view.Context()
    groups = {
        mode: resource_view.groups(
            captured.rows,
            mode,
            "memory",
            context,
            memory=True,
            cpu=True,
            private=private,
        )[0]
        for mode in ("application", "tree", "process")
    }
    missing = any(
        captured.counts[key]
        for key in ("omitted", "unreadable", "exited", "identity_changed")
    )
    missing |= any(
        row.info.rss is None or row.cpu_percent is None for row in captured.rows
    )
    if private:
        missing |= any(
            row.private is None and row.unique is None for row in captured.rows
        )
    return Observation(
        "partial" if missing else "available",
        Processes(captured, groups, private),
        time(),
    )


def collect_process_projects(budget, sample):
    processes = sample.data
    rows = processes.capture.rows
    context = resource_view.correlate(
        rows, budget, projects=True, network=False, classify=False
    )
    groups, _ = resource_view.groups(
        rows,
        "project",
        "memory",
        context,
        memory=True,
        cpu=True,
        private=processes.private,
    )
    roots = {}
    for group in groups:
        _, root = context.projects.get(group.rows[0].identity, (None, None))
        if root is not None:
            roots[root] = group
    partial = sample.status == "partial" or len(context.projects) < len(rows)
    return Observation(
        "partial" if partial else "available",
        ProjectResources(sample.observed, roots, tuple(groups)),
        time(),
    )


def classify_network(budget, frame):
    classifier = development.Classifier(frame)
    roles, decisions = {}, {}
    matches = set()
    partial = frame.coverage != "Available"
    for endpoint in frame.endpoints:
        if not budget.active():
            partial = True
            break
        owner = verified_process(endpoint)
        if owner is None or endpoint.protocol != "tcp":
            continue
        identity = owner.pid, owner.created
        # Eligibility depends on the observed binding for conventional-port hints.
        if identity not in roles:
            roles[identity] = classifier.classify(endpoint)
        key = identity, endpoint.port
        if key not in decisions:
            decisions[key] = classifier.matches(endpoint)
        if decisions[key]:
            matches.add(key)
    return Observation(
        "partial" if partial else "available",
        DeveloperEvidence(frame, roles, frozenset(matches)),
        time(),
    )


def collect_lifecycle(budget, deep=False, previous=None):
    observation = diagnose_collect._docker_lifecycle(budget, deep, previous)
    rows = observation.data.records
    overlaps = frozenset(
        row.identifier
        for group in docker_resources.duplicates(rows)
        for row in group.records
    )
    return Observation(
        observation.status,
        DockerLifecycle(
            observation.data, overlaps, dict(Counter(row.state for row in rows))
        ),
        observation.observed,
        observation.limitations,
    )


def collect_storage(budget):
    return diagnose_collect._docker_storage(budget)


def collect_disk(budget):
    value = docker_desktop.virtual_disk(budget=budget)
    status = (
        "timed_out"
        if value.get("reason") == "observation_timed_out"
        else value["status"]
    )
    return Observation(
        status, value, time(), (value["reason"],) if "reason" in value else ()
    )


def collect_stats(budget, row, listing_observed):
    if row.state != "running":
        return Observation(
            "unavailable", limitations=("refresh_to_verify_a_running_instance",)
        )
    expected = docker_metrics._running_instance(row)
    with docker.local_query(
        budget=max(0, budget.deadline - monotonic() - 0.2), stop=budget.stop
    ) as query:
        measurements, _, instances = docker_metrics.verified_stats(
            query, (row,), expected={row.identifier: expected} if expected else None
        )
    if (values := measurements.get(row.identifier)) is None:
        return Observation(
            "unavailable", limitations=("running_instance_or_sample_unavailable",)
        )
    return Observation(
        "partial" if None in values.values() else "available",
        ContainerStats(
            row.identifier, values, instances[row.identifier][1], listing_observed
        ),
        time(),
    )


def collect_history(budget):
    cutoff = time() - 86400
    path = history_path()
    with (
        snapshot_store.local_path(path),
        storage.open_history(path, allow_legacy=True) as db,
    ):
        if db is None:
            return Observation("available", History((), {}, False), time())
        db.set_progress_handler(lambda: int(not budget.active()), 2000)
        rows = tuple(
            dict(row) for row in storage.summaries(db, cutoff, None).fetchmany(501)
        )
        coverage = dict(storage.coverage_summary(db, cutoff))
    partial = len(rows) > 500 or any(
        coverage[key] for key in ("partial", "failed", "skipped", "clock_changes")
    )
    return Observation(
        "partial" if partial else "available",
        History(rows[:500], coverage, len(rows) > 500),
        time(),
    )


def collect_diagnostics(budget, mode, host, frame, lifecycle, *, gate=None):
    reuse = {}
    if host:
        reuse.update(host.sections)
    if frame and mode == "quick":
        sockets = diagnose_collect.normalize_sockets(frame)
        status = "available" if sockets.inventory.coverage == "Available" else "partial"
        reuse["sockets"] = Observation(status, sockets, frame.observed, frame.notes)
    if lifecycle and mode == "quick":
        reuse["docker_lifecycle"] = Observation(
            lifecycle.status,
            lifecycle.data.capture,
            lifecycle.observed,
            lifecycle.limitations,
        )
    capture = diagnose_collect.capture(
        mode,
        CATEGORIES,
        (),
        stop=budget.stop,
        reuse=reuse,
        gate=gate,
    )
    usable = sum(value.usable for value in capture.sources.values())
    if not usable:
        return Observation(
            "unavailable", limitations=("no_diagnostic_source_available",)
        )
    partial = any(
        value.status not in ("available", "skipped")
        for value in capture.sources.values()
    )
    result = mode, capture, diagnose_rules.evaluate(capture, Thresholds())
    return Observation("partial" if partial else "available", result, capture.finished)
