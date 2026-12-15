"""Fictional resource observations for the dashboard demonstration."""

from dataclasses import replace
from pathlib import Path
from time import time

from portsweep import (
    dashboard_resources as dashboard,
)
from portsweep import (
    development,
    diagnose_collect,
    diagnose_rules,
    docker,
    docker_resources,
    inventory,
    resource_view,
    resources,
)
from portsweep.diagnose_model import Capture, Observation, Thresholds

GIB = 2**30
MIB = 2**20


def _observation(data, status="available"):
    return Observation(status, data, time())


def install_resources(frame):
    """Replace every newly added dashboard provider before opening the demo."""
    flags = {
        "host_failed": False,
        "docker_unavailable": False,
        "deep_delay": 2,
        "host_reads": 0,
    }
    by_pid = {row.process.pid: row.process for row in frame.endpoints if row.process}
    since = time() - 2700
    for pid, name, rss in (
        (4711, "build-worker", 410),
        (4712, "node", 74),
        (4713, "python", 129),
    ):
        by_pid[pid] = inventory.ProcessInfo(
            pid,
            since,
            name,
            str(Path.cwd().anchor) + f"demo-bin/{name}",
            None,
            rss * MIB,
        )
    samples = tuple(
        resources.ProcessSample(
            replace(
                process, executable=str(Path.cwd().anchor) + f"demo-bin/{process.name}"
            ),
            4204 if pid == 4712 else 4316 if pid == 4713 else None,
            None,
            None,
            private=(process.rss * 2 // 3 if process.rss else None),
            unique=process.rss // 2,
            cpu_percent=36.2
            if pid == 4711
            else 17.5
            if pid == 4204
            else 2.7
            if pid == 4316
            else 0.0,
            cpu_status="sampled",
        )
        for pid, process in by_pid.items()
    )
    projects = {
        4204: "demo-api",
        4501: "demo-web",
        4316: "demo-worker",
        4711: "demo-web",
        4712: "demo-api",
        4713: "demo-worker",
    }
    context = resource_view.Context(
        projects={
            row.identity: (
                "cwd_marker",
                Path("demo-workspace") / projects[row.info.pid],
            )
            for row in samples
            if row.info.pid in projects
        }
    )
    mapping = docker.Mapping(
        "127.0.0.1", 2, inventory.Scope.LOOPBACK, 5432, 5432, "tcp"
    )
    front_map = replace(mapping, host_port=4180, target_port=3000)
    created = "2025-11-11T09:00:00+00:00"
    started = "2025-12-02T13:00:00+00:00"
    docker_rows = [
        (1, "demo-db", "database", "running", "healthy", 0, (mapping,)),
        (2, "preview-blue", "frontend", "running", "healthy", 1, (front_map,)),
        (
            3,
            "preview-green",
            "frontend",
            "running",
            "unhealthy",
            4,
            (replace(front_map, host_port=4181),),
        ),
        (4, "demo-worker", "worker", "restarting", "starting", 3, ()),
        (
            5,
            "preview-archived",
            "frontend",
            "exited",
            None,
            0,
            (replace(front_map, host_port=4182),),
        ),
    ]
    full = tuple(
        docker_resources.Record(
            f"{index:064x}",
            name,
            f"example/{service}:dev",
            state,
            "demo-stack",
            service,
            created,
            bindings,
            False,
            detail=docker_resources.Detail(
                health, restarts, started, 1, created, state
            ),
            detail_status="available",
        )
        for index, name, service, state, health, restarts, bindings in docker_rows
    )
    summary_disk = {
        "total_bytes": 512 * GIB,
        "used_bytes": 370 * GIB,
        "available_bytes": 142 * GIB,
        "used_percent": 72.3,
    }
    categories = {
        "images": {
            "count": 36,
            "active": 12,
            "reported_bytes": 41 * GIB,
            "reclaimable_bytes": 11 * GIB,
        },
        "containers": {
            "count": 5,
            "active": 4,
            "reported_bytes": 1 * GIB,
            "reclaimable_bytes": 340 * MIB,
        },
        "volumes": {
            "count": 24,
            "active": 12,
            "reported_bytes": 8 * GIB,
            "reclaimable_bytes": 2 * GIB,
        },
        "build_cache": {
            "count": 120,
            "active": 2,
            "reported_bytes": 26 * GIB,
            "reclaimable_bytes": 21 * GIB,
        },
    }
    virtual = {
        "logical_file_bytes": 92 * GIB,
        "reported_allocated_bytes": 73 * GIB,
        "host_filesystem": summary_disk,
        "active_disk_confidence": "unknown",
    }

    def host(_budget, *, gate=None):
        if flags["host_failed"]:
            return Observation("timed_out", limitations=("synthetic_host_timeout",))
        flags["host_reads"] += 1
        cpu = [28.4, 33.6, 29.1, 41.3, 37.8, 35.6][(flags["host_reads"] - 1) % 6]
        return _observation(
            dashboard.Host(
                {
                    "cpu": _observation({"used_percent": cpu, "sample_seconds": 0.2}),
                    "memory": _observation(
                        {
                            "physical": {
                                "total_bytes": 32 * GIB,
                                "available_bytes": 13 * GIB,
                                "used_bytes": 19 * GIB,
                                "used_percent": 59.4,
                            }
                        }
                    ),
                    "filesystems": _observation(
                        {
                            "volumes": [
                                resources.Volume("demo-volume", "demo", summary_disk)
                            ]
                        }
                    ),
                }
            )
        )

    def collect_processes(_budget, private=False):
        value = resources.ProcessCapture(
            samples, {"verified": len(samples), "enumerated": len(samples)}
        )
        options = {"memory": True, "cpu": True, "private": private}
        groups = {
            mode: resource_view.groups(samples, mode, "memory", context, **options)[0]
            for mode in ("application", "tree", "process")
        }
        return _observation(dashboard.Processes(value, groups, private))

    def collect_projects(_budget, sample):
        groups, _ = resource_view.groups(
            samples,
            "project",
            "memory",
            context,
            memory=True,
            cpu=True,
            private=sample.data.private,
        )
        roots = {
            context.projects[group.rows[0].identity][1]: group
            for group in groups
            if group.project_attributed
        }
        return _observation(
            dashboard.ProjectResources(sample.observed, roots, tuple(groups))
        )

    def developer(_budget, inventory_frame):
        roles, matches = {}, set()
        for row in inventory_frame.endpoints:
            if row.process and row.pid in projects:
                identity = row.pid, row.process.created
                roles[identity] = development.Classification(
                    development.Category.DEVELOPMENT_APPLICATION,
                    development.Confidence.INFERRED,
                    ("Project marker and development runtime observed.",),
                    runtime=row.process.name,
                )
                matches.add((identity, row.port))
        return _observation(
            dashboard.DeveloperEvidence(inventory_frame, roles, frozenset(matches))
        )

    def lifecycle_state(deep):
        rows = (
            full
            if deep
            else tuple(
                replace(row, detail=None, detail_status="not_requested") for row in full
            )
        )
        return diagnose_collect.LifecycleCapture(
            rows,
            details_requested=deep,
            detail_attempted=len(rows),
            detail_read=len(rows) if deep else 0,
            detail_observed=time(),
        )

    def lifecycle(_budget, deep=False, previous=None):
        if flags["docker_unavailable"]:
            raise docker.DockerError("The synthetic Docker endpoint is unavailable.")
        value = lifecycle_state(deep)
        overlap = frozenset(
            row.identifier
            for cluster in docker_resources.duplicates(value.records)
            for row in cluster.records
        )
        return _observation(
            dashboard.DockerLifecycle(
                value, overlap, {"running": 3, "restarting": 1, "exited": 1}
            )
        )

    def diagnostics(budget, mode, *_, gate=None):
        if mode == "deep" and budget.stop.wait(flags["deep_delay"]):
            return Observation("cancelled")
        latest = host(budget).data.sections if not flags["host_failed"] else {}
        sources = {
            key: Observation("skipped") for key in diagnose_collect.SOURCE_CATEGORIES
        }
        sources.update(latest)
        available = "unavailable" if flags["docker_unavailable"] else "available"
        sources["docker_lifecycle"] = _observation(
            lifecycle_state(mode == "deep"), available
        )
        sources["sockets"] = _observation(diagnose_collect.normalize_sockets(frame))
        sources["memory"] = _observation(
            {"physical": {"total_bytes": 32 * GIB, "available_bytes": 2 * GIB}}
        )
        if mode == "deep":
            sources["docker_storage"] = _observation(categories)
            sources["virtual_disk"] = _observation(virtual)
            sources["development"] = _observation(
                (
                    (
                        diagnose_collect.DevelopmentListener(
                            frame.endpoints[3], "python", "demo-worker"
                        ),
                    ),
                    0,
                )
            )
        capture = Capture(time() - 0.3, time(), sources)
        findings = diagnose_rules.evaluate(capture, Thresholds())
        return _observation(
            (mode, capture, findings),
            "partial" if flags["docker_unavailable"] else "available",
        )

    dashboard.collect_host = host
    dashboard.collect_processes = collect_processes
    dashboard.collect_process_projects = collect_projects
    dashboard.classify_network = developer
    dashboard.collect_lifecycle = lifecycle
    dashboard.collect_storage = lambda _: _observation(categories)
    dashboard.collect_disk = lambda _: _observation(virtual)
    dashboard.collect_stats = lambda _, row, observed: _observation(
        dashboard.ContainerStats(
            row.identifier,
            {
                "cpu_percent": 8.3,
                "memory_bytes": 110 * MIB,
                "memory_limit_bytes": 2 * GIB,
                "network_received_bytes": 2 * MIB,
                "network_sent_bytes": 330 * 1024,
                "block_read_bytes": 4 * MIB,
                "block_written_bytes": 700 * 1024,
            },
            row.detail.started,
            observed,
        )
    )
    dashboard.collect_history = lambda _: _observation(
        dashboard.History(
            (
                dict(
                    protocol="tcp",
                    family=4,
                    address="127.0.0.1",
                    port=3000,
                    pid=4204,
                    created=since,
                    name="node",
                    first=since,
                    last=time() - 30,
                    samples=17,
                    hits=3,
                    owner_statuses="Verified",
                ),
            ),
            {
                "samples": 17,
                "sessions": 1,
                "partial": 1,
                "failed": 0,
                "skipped": 0,
                "clock_changes": 0,
            },
            False,
        )
    )
    dashboard.collect_diagnostics = diagnostics
    return flags
