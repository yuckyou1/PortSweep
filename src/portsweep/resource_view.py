"""Correlate and summarize one resource capture without granting management authority."""

import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from portsweep import development, inventory
from portsweep.projects import Attributor
from portsweep.resources import READ_ERRORS, ProcessSample
from portsweep.services import basename, excludes_project


@dataclass(slots=True)
class Context:
    projects: dict = field(default_factory=dict)
    network: dict = field(default_factory=dict)
    classifications: dict = field(default_factory=dict)
    socket_status: str | None = None
    socket_notes: tuple[str, ...] = ()


def _owners(rows, budget):
    observed = {row.info.pid: row.info for row in rows}

    def owner(pid, captured):
        info = observed.get(pid)
        if info is None or not budget.active():
            return inventory.Owner(inventory.OwnerStatus.UNAVAILABLE)
        try:
            if (
                info.created > captured
                or psutil.Process(pid).create_time() != info.created
            ):
                return inventory.Owner(inventory.OwnerStatus.CHANGED)
        except READ_ERRORS:
            return inventory.Owner(inventory.OwnerStatus.UNAVAILABLE)
        return inventory.Owner(inventory.OwnerStatus.VERIFIED, info)

    return owner


def correlate(rows, budget, *, projects, network, classify, attributor=None):
    context = Context()
    if attributor is None and (projects or classify):
        attributor = Attributor()
    if network:
        owner = _owners(rows, budget)
        capture = inventory.collect(owner_reader=owner)
        counts = Counter()
        representative = {}
        context.socket_status = capture.coverage.lower()
        context.socket_notes = capture.notes
        for endpoint in capture.endpoints:
            if (process := endpoint.process) is not None:
                key = (process.pid, process.created)
                representative.setdefault(key, endpoint)
                counts[key] += 1
        classifier = (
            development.Classifier(capture, attributor=attributor) if classify else None
        )
        for row in rows:
            if not budget.active():
                context.socket_status = "partial"
                context.socket_notes += ("Socket correlation budget exhausted.",)
                break
            key = row.identity
            if key in counts:
                context.network[key] = counts[key]
                if classifier is not None:
                    context.classifications[key] = classifier.classify(
                        representative[key]
                    )
            elif capture.coverage == "Available":
                # Zero requires a live verified identity and an available socket table.
                if owner(row.info.pid, capture.observed).process is not None:
                    context.network[key] = 0

    if projects:
        for row in rows:
            if not budget.active():
                break
            info = row.info
            if excludes_project(info.name, info.executable) or any(
                basename(value) in development.DATABASES
                for value in (info.name, info.executable)
            ):
                context.projects[row.identity] = ("infrastructure_excluded", None)
            elif not info.executable:
                context.projects[row.identity] = ("executable_unavailable", None)
            else:
                evidence = attributor.attribute(info)
                context.projects[row.identity] = (evidence.method, evidence.root)
    return context


def parents(rows):
    """Reject self-edges, missing parents and non-older identities, including ties."""
    by_pid = {row.info.pid: row for row in rows}
    edges = {}
    for row in rows:
        parent = by_pid.get(row.parent)
        if parent is not None and parent.info.created < row.info.created:
            edges[row.identity] = parent.identity
    return edges


def _roots(edges):
    roots = {}
    for child in edges:
        chain = []
        current = child
        while current in edges and current not in roots:
            chain.append(current)
            current = edges[current]
        root = roots.get(current, current)
        for key in chain:
            roots[key] = root
    return roots


def _sum(rows, getter):
    values = [value for row in rows if (value := getter(row)) is not None]
    return {"value": round(sum(values), 2) if values else None, "measured": len(values)}


def metrics(rows, *, memory, cpu, private):
    totals = {}
    if memory:
        totals["rss_bytes"] = _sum(rows, lambda row: row.info.rss)
        if private:
            totals["private_bytes"] = _sum(rows, lambda row: row.private)
            totals["uss_bytes"] = _sum(rows, lambda row: row.unique)
    if cpu:
        totals["cpu_percent"] = _sum(rows, lambda row: row.cpu_percent)
    return totals


@dataclass(frozen=True, slots=True)
class Group:
    label: str
    rows: list[ProcessSample]
    totals: dict
    project_attributed: bool | None = None


def groups(rows, mode, sort, context, *, memory, cpu, private):
    edges = parents(rows) if mode in ("tree", "project") else {}
    roots = _roots(edges)
    members = defaultdict(list)
    labels = {}
    by_identity = {row.identity: row for row in rows}
    for row in by_identity.values():
        info = row.info
        name = info.name or "Unknown process"
        attributed = None
        key = row.identity
        if (
            mode == "application"
            and info.executable
            and Path(info.executable).is_absolute()
        ):
            key = os.path.normcase(info.executable)
        elif mode == "tree":
            key = roots.get(row.identity, row.identity)
            name = by_identity[key].info.name or "Unknown tree root"
        elif mode == "project":
            _, root = context.projects.get(row.identity, (None, None))
            key = os.path.normcase(str(root)) if root else None
            name = (root.name or "Project root") if root else "Unknown project"
            attributed = root is not None
        members[key].append(row)
        labels.setdefault(key, (name, attributed))

    result = [
        Group(
            labels[key][0],
            group,
            metrics(group, memory=memory, cpu=cpu, private=private),
            labels[key][1],
        )
        for key, group in members.items()
    ]
    metric = {"memory": "rss_bytes", "cpu": "cpu_percent"}.get(sort)

    def order(group):
        value = (
            len(group.rows)
            if sort == "count"
            else group.totals.get(metric, {}).get("value")
        )
        return (
            value is None,
            -(value or 0),
            group.label.casefold(),
            group.rows[0].identity,
        )

    return sorted(result, key=order), edges


def classification(row, context):
    result = context.classifications.get(row.identity)
    if result is None:
        return {
            "category": "Unknown",
            "confidence": "unknown",
            "runtime": None,
            "evidence": [],
            "limitations": ["No verified service classification observed"],
        }
    return {
        "category": result.category,
        "confidence": result.confidence,
        "runtime": result.runtime,
        "evidence": result.evidence,
        "limitations": result.limitations,
        "conventional_port_only": result.conventional_only,
    }


def development_totals(rows, context, **metric_options):
    eligible = {
        development.Category.DEVELOPMENT_APPLICATION,
        development.Category.DEVELOPMENT_INFRASTRUCTURE,
    }
    matched = [
        row
        for row in rows
        if (item := context.classifications.get(row.identity))
        and item.category in eligible
        and not item.conventional_only
    ]
    confidence = Counter(
        context.classifications[row.identity].confidence for row in matched
    )
    return {
        "count": len(matched),
        "confidence_counts": dict(sorted(confidence.items())),
        "observed_totals": metrics(matched, **metric_options),
    }
