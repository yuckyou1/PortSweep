"""Present local Docker resource captures with allowlisted JSON projections."""

import json
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic

from portsweep import docker, docker_metrics, output
from portsweep import docker_resources as lifecycle

LIMITATIONS = {
    "audit": (
        "lifecycle_snapshots_are_non_atomic",
        "restart_counts_do_not_establish_restart_loops",
        "compose_labels_report_association_within_this_daemon",
    ),
    "storage": (
        "reported_categories_can_overlap",
        "reclaimable_is_daemon_estimate",
        "reported_sizes_are_rounded_and_do_not_measure_host_disk_allocation",
    ),
    "stats": (
        "finite_docker_cli_sample",
        "memory_is_provider_adjusted_and_not_unique_host_memory",
        "rates_and_cumulative_counters_have_different_scopes",
        "missing_metrics_are_null",
    ),
    "duplicates": (
        "shared_image_and_ports_do_not_establish_redundancy",
        "intentional_replicas_and_deployment_variants_are_possible",
    ),
}
SEMANTICS = {
    "audit": {
        "lifecycle": "daemon_list_snapshot_with_selected_inspection",
        "association": "compose_labels_within_daemon",
    },
    "storage": {
        "categories": "rounded_docker_system_df_summary",
        "reclaimable": "daemon_estimate",
        "virtual_disk": "windows_file_metadata_separate_from_daemon_usage",
    },
    "stats": {
        "cpu_percent": "docker_cli_finite_sample",
        "memory_bytes": "docker_cli_usage_with_provider_adjustment",
        "io_bytes": "docker_cli_cumulative_counters",
        "process_threads": "daemon_tasks_including_threads_where_available",
    },
    "duplicates": {"confidence": "low_evidence_of_overlap_only"},
}


@dataclass(frozen=True, slots=True)
class View:
    data: dict
    lines: list[str]
    status: str = "available"
    message: str | None = None


def _label(value):
    return output.literal(value or "")[:100]


def _counts(records):
    tally = Counter(row.state for row in records)
    return {state: tally[state] for state in lifecycle.STATES}


def _references(records):
    return {
        identifier: f"container-{index}"
        for index, identifier in enumerate(sorted(row.identifier for row in records), 1)
    }


def _mapping(row):
    return {
        "protocol": row.protocol,
        "binding_scope": row.scope,
        "host_port": row.host_port,
        "target_port": row.target_port,
    }


def _audit(query, args, records, truncated):
    chosen = lifecycle.ordered(records, args.sort)
    displayed = lifecycle.details(query, chosen[: args.limit])
    refs = _references(records)
    projects = lifecycle.project_groups(records)
    project_names = sorted(projects, key=lambda name: (name is None, name or ""))
    project_refs = {
        name: f"project-{number}" if name else None
        for number, name in enumerate(project_names, 1)
    }
    service_keys = sorted(
        {(row.project, row.service) for row in records if row.project and row.service}
    )
    services = {key: f"service-{idx}" for idx, key in enumerate(service_keys, 1)}
    groups = [
        {
            "id": project_refs[name],
            "association": "compose_label" if name else "unknown",
            "count": sum(projects[name].values()),
            "states": dict(sorted(projects[name].items())),
        }
        for name in project_names
    ]
    summary = _counts(records)
    visible_summary = ", ".join(
        f"{number} {state}" for state, number in summary.items() if number
    )
    text = [
        f"Docker lifecycle  {visible_summary or 'No matching containers'}",
        f"Showing {len(displayed)} of {len(records)} observed containers",
    ]
    for name in project_names[: args.limit]:
        text.append(
            f"  {_label(name) or 'Unknown project'}  {sum(projects[name].values())} containers"
        )
    items = []
    for row in displayed:
        detail = row.detail
        ports = ", ".join(
            f"{item.host_port}/{item.protocol}" for item in row.mappings[:6]
        )
        if len(row.mappings) > 6:
            ports += f" +{len(row.mappings) - 6}"
        fields = [f"{_label(row.name)} [{row.state}]", _label(row.image)]
        if row.project:
            fields.append(
                "/".join(filter(None, (_label(row.project), _label(row.service))))
            )
        if detail and detail.health:
            fields.append(detail.health)
        if detail and detail.restarts is not None:
            fields.append(f"{detail.restarts} restarts")
        if ports:
            fields.append(f"ports {ports}")
        text.append("  ".join(fields))
        items.append(
            {
                "id": refs[row.identifier],
                "state": row.state,
                "project": project_refs[row.project],
                "service": services.get((row.project, row.service)),
                "detail_status": row.detail_status,
                "created_at": detail.created
                if detail and detail.created
                else row.created,
                "started_at": detail.started if detail else None,
                "health": detail.health if detail else None,
                "restart_count": detail.restarts if detail else None,
                "storage_attachment_count": detail.mount_count if detail else None,
                "compose_dependencies_reported": row.dependencies_reported,
                "one_off": row.one_off,
                "host_network": row.host_network,
                "published_bindings": [_mapping(binding) for binding in row.mappings],
            }
        )
    partial = truncated or any(row.detail_status != "available" for row in displayed)
    return View(
        {
            "states": summary,
            "projects": groups,
            "containers": items,
            "matching": len(records),
            "displayed": len(displayed),
        },
        text,
        "partial" if partial else "available",
    )


def _duplicates(args, records, truncated):
    candidates = lifecycle.duplicates(records)
    refs = _references(records)
    findings = []
    lines = [f"Docker preview candidates  {len(candidates)} groups"]
    for group in candidates[: args.limit]:
        first = group.records[0]
        ages = [row.created for row in group.records if row.created]
        context = (
            "deployment naming signals observed"
            if group.role_count
            else "deployment intent unknown"
        )
        lines.append(
            f"{_label(first.project)}/{_label(first.service)}  {len(group.records)} containers"
            f"  ports {', '.join(str(port) for port in group.ports[:6])}  low confidence"
        )
        lines.append(
            f"  Same reported image and service, different published port sets. {context}."
        )
        findings.append(
            {
                "containers": [refs[row.identifier] for row in group.records],
                "count": len(group.records),
                "confidence": "low",
                "states": _counts(group.records),
                "host_ports": group.ports,
                "first_created_at": min(ages, default=None),
                "last_created_at": max(ages, default=None),
                "evidence": [
                    "same_compose_project_and_service",
                    "same_reported_image_reference",
                    "matching_target_protocol_and_port_set",
                    "different_published_host_port_sets",
                ],
                "limitations": [
                    context,
                    "A shared image reference can resolve to different images.",
                    "Review environments and intentional replicas can have the same signals.",
                ],
            }
        )
    return View(
        {
            "matching": len(records),
            "candidate_groups": len(candidates),
            "findings": findings,
        },
        lines,
        "partial" if truncated else "available",
    )


def _stats(query, args, records, truncated):
    running = lifecycle.ordered(lifecycle.selected(records, status="running"), "name")
    chosen = running[: args.limit]
    refs = _references(records)
    began = monotonic()
    measurements, reason = docker_metrics.stats(query, chosen)
    elapsed = round(monotonic() - began, 3)
    if args.sort != "name":
        key = "cpu_percent" if args.sort == "cpu" else "memory_bytes"
        chosen = sorted(
            chosen,
            key=lambda row: (
                -(measurements.get(row.identifier, {}).get(key) or 0)
                if measurements.get(row.identifier, {}).get(key) is not None
                else 1,
                row.name.casefold(),
                row.identifier,
            ),
        )
    lines = [
        f"Docker statistics  {len(measurements)} sampled / {len(running)} observed running"
    ]
    data = []
    for row in chosen:
        sample = measurements.get(row.identifier)
        status = (
            "unavailable"
            if not sample
            else "partial"
            if None in sample.values()
            else "available"
        )
        data.append({"id": refs[row.identifier], "status": status, "metrics": sample})
        if sample is None:
            lines.append(f"{_label(row.name)}  sample unavailable")
            continue
        cpu = sample["cpu_percent"]
        cpu_text = f"{cpu:g}%" if cpu is not None else "-"
        lines.append(
            f"{_label(row.name)}  CPU {cpu_text}"
            f"  memory {output.memory(sample['memory_bytes'])} / {output.memory(sample['memory_limit_bytes'])}"
        )
        net = f"{output.memory(sample['network_received_bytes'])} / {output.memory(sample['network_sent_bytes'])}"
        block = f"{output.memory(sample['block_read_bytes'])} / {output.memory(sample['block_written_bytes'])}"
        threads = sample["process_threads"]
        lines.append(
            f"  network RX/TX {net}  block read/write {block}  tasks {threads if threads is not None else '-'}"
        )
    status = (
        "unavailable"
        if chosen and not measurements
        else "partial"
        if truncated or any(item["status"] != "available" for item in data)
        else "available"
    )
    return View(
        {
            "running_observed": len(running),
            "attempted": len(chosen),
            "sampled": len(measurements),
            "request_seconds": elapsed,
            "sample_window_seconds": None,
            "containers": data,
        },
        lines,
        status,
        reason,
    )


def _storage(query):
    categories = docker_metrics.storage(query)
    lines = ["Docker-reported storage"]
    for name, item in categories.items():
        label = name.replace("_", " ").capitalize()
        if item is None:
            lines.append(f"{label}  unavailable")
            continue
        count = item["count"] if item["count"] is not None else "-"
        active = item["active"] if item["active"] is not None else "-"
        lines.append(
            f"{label}  {count} total / {active} active"
            f"  {output.memory(item['reported_bytes'])} reported"
            f"  {output.memory(item['reclaimable_bytes'])} reclaimable (reported)"
        )
    partial = any(item is None or None in item.values() for item in categories.values())
    return View(
        {
            "categories": categories,
            "shared_image_bytes": None,
            "unique_image_bytes": None,
            "host_physical_total_bytes": None,
        },
        lines,
        "partial" if partial else "available",
    )


def run(console, stderr, args):
    action = args.docker_action
    started = datetime.now(UTC).isoformat()
    available, truncated, seen = False, False, None
    view = View({}, [], "unavailable")
    payload = {
        "schema": f"portsweep.docker.{action}",
        "schema_version": 1,
        "captured_at": started,
        "units": {
            "storage": "bytes",
            "memory": "bytes",
            "io": "bytes",
            "utilization": "percent",
            "duration": "seconds",
        },
        "limitations": LIMITATIONS[action],
        "metric_semantics": SEMANTICS[action],
    }
    try:
        try:
            with docker.local_query(
                budget=20.0 if action == "storage" else 12.0
            ) as query:
                if action == "storage":
                    view = _storage(query)
                    available = True
                else:
                    records, truncated = lifecycle.listing(query)
                    available, seen = True, len(records)
                    chosen = lifecycle.selected(
                        records, args.project, getattr(args, "status", None)
                    )
                    if action == "audit":
                        view = _audit(query, args, chosen, truncated)
                    elif action == "stats":
                        view = _stats(query, args, chosen, truncated)
                    else:
                        view = _duplicates(args, chosen, truncated)
        except docker.DockerError as exc:
            view = View({}, [], "unavailable", str(exc))
        status = view.status
        if action == "storage" and args.virtual_disk:
            from portsweep.docker_desktop import virtual_disk

            disk = virtual_disk()
            view.data["virtual_disk"] = disk
            if disk["status"] in ("available", "partial"):
                volume = disk["host_filesystem"]
                view.lines.append(
                    f"Default WSL disk  logical {output.memory(disk['logical_file_bytes'])}"
                    f"  allocated {output.memory(disk['reported_allocated_bytes'])}"
                )
                if volume:
                    view.lines.append(
                        f"  host capacity {output.memory(volume['total_bytes'])}"
                        f"  available {output.memory(volume['available_bytes'])}"
                    )
                view.lines.append("  Active disk attribution unknown.")
            else:
                view.lines.append(
                    f"Default WSL disk  {disk['status']} ({disk['reason'].replace('_', ' ')})"
                )
            if (
                status == "available"
                and disk["status"] != "available"
                or (
                    status == "unavailable"
                    and disk["status"] in ("available", "partial")
                )
            ):
                status = "partial"
        payload.update(
            docker_available=available,
            coverage={
                "status": status,
                "list_truncated": truncated,
                "containers_observed": seen,
            },
            message=view.message,
            data=view.data,
        )
        if args.json:
            print(json.dumps(payload, allow_nan=False))
        else:
            for line in view.lines:
                console.print(line, emoji=False)
            if status != "available":
                console.print(f"Docker resource coverage  {status}")
        if view.message:
            stderr.print(view.message)
        return 1 if status == "unavailable" else 0
    except KeyboardInterrupt:
        stderr.print("Docker resource collection interrupted.")
        return 130
