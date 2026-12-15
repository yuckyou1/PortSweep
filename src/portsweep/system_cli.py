"""The optional system resource command and its redacted JSON contract."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from portsweep import resource_view, resources
from portsweep.output import literal, memory


def _options(args, parser):
    if not any((args.memory, args.cpu, args.disk)):
        args.memory = args.cpu = args.disk = True
    if args.disk_path and (not args.disk or len(args.disk_path) > 8):
        parser.error(
            "system --disk-path requires disk capacity and accepts up to eight directories"
        )
    if not args.processes and (
        any(
            value is not None
            for value in (args.group, args.sort, args.limit, args.process)
        )
        or args.private_memory
        or args.network
        or args.classify
    ):
        parser.error("system process options require --processes")
    if args.processes and not (args.memory or args.cpu):
        parser.error("system --processes requires memory or CPU metrics")
    if args.private_memory and not args.memory:
        parser.error("system --private-memory requires memory metrics")
    if (args.sort == "memory" and not args.memory) or (
        args.sort == "cpu" and not args.cpu
    ):
        parser.error("system --sort requires the corresponding memory or CPU metric")
    args.group = args.group or "application"
    args.sort = args.sort or ("memory" if args.memory else "cpu")
    args.limit = args.limit or 20
    args.network |= args.classify


def _attempt(action, timeout):
    section = resources.bounded(action, timeout)
    return (
        section
        if section is not None
        else resources.Section("unavailable", {}, ("source_budget_exhausted",))
    )


def _process_data(args):
    mode = args.group
    options = {"memory": args.memory, "cpu": args.cpu, "private": args.private_memory}
    capture = resources.bounded(
        lambda budget: resources.processes(
            budget,
            ancestry=mode in ("tree", "project"),
            executable=mode in ("application", "project") or args.classify,
            needle=args.process.casefold() if args.process else None,
            **options,
        ),
        resources.PROCESS_SECONDS,
    )
    if capture is None:
        return resources.Section(
            "unavailable", {}, ("process_inventory_unavailable_or_timed_out",)
        ), []
    rows = capture.rows
    context = resource_view.Context()
    limitations = [
        "process_inventory_is_bounded_and_point_in_time",
        "process_rss_can_count_shared_pages_multiple_times",
    ]
    if args.cpu:
        limitations.append(
            "per_process_cpu_percent_uses_one_logical_cpu_and_can_exceed_100"
        )
    if args.private_memory:
        limitations.append(
            "private_memory_and_uss_are_distinct_and_only_attempted_for_a_bounded_subset"
        )
    if mode == "application":
        limitations.append(
            "application_families_are_grouped_by_observed_executable_path_not_instance"
        )
    if mode in ("tree", "project"):
        limitations.append("ancestry_uses_only_sampled_parents_older_than_the_child")
    if mode == "project":
        limitations.append(
            "project_markers_are_inferred_evidence_and_do_not_imply_ownership"
        )
    if args.network or mode == "project":
        result = resources.bounded(
            lambda budget: resource_view.correlate(
                rows,
                budget,
                projects=mode == "project",
                network=args.network,
                classify=args.classify,
            ),
            3.0,
        )
        if result is None:
            limitations.append("context_budget_exhausted")
        else:
            context = result
    groups, edges = resource_view.groups(rows, mode, args.sort, context, **options)
    visible = groups[: args.limit]
    refs = {row.identity: f"process-{i}" for i, row in enumerate(rows, 1)}
    emitted = {row.identity for group in visible for row in group.rows}
    data = {
        "group_by": mode,
        "sort_by": args.sort,
        "limit": args.limit,
        "coverage": capture.counts,
        "group_count": len(groups),
        "observed_totals": resource_view.metrics(rows, **options),
        "groups": [],
    }
    if args.network:
        data["network"] = {
            "status": context.socket_status or "unavailable",
            "limitations": context.socket_notes,
        }
    if args.classify:
        data["development"] = resource_view.development_totals(rows, context, **options)
    for number, group in enumerate(visible, 1):
        observations = []
        for row in group.rows:
            identity = row.identity
            item = {"id": refs[identity]}
            if args.memory:
                item["rss_bytes"] = row.info.rss
            if args.private_memory:
                item.update(private_bytes=row.private, uss_bytes=row.unique)
            if args.cpu:
                item.update(
                    cpu_percent=row.cpu_percent,
                    cpu_seconds=row.cpu_seconds,
                    cpu_sample_seconds=row.cpu_interval,
                    cpu_status=row.cpu_status,
                )
            if mode in ("tree", "project"):
                parent = edges.get(identity)
                item["parent"] = refs[parent] if parent in emitted else None
            if mode == "project":
                method, root = context.projects.get(identity, ("unavailable", None))
                item.update(
                    project_method=method,
                    project_confidence=(
                        "inferred"
                        if root
                        else "ambiguous"
                        if method == "ambiguous"
                        else "unknown"
                    ),
                )
            if args.network:
                item["observed_bindings"] = context.network.get(identity)
            if args.classify:
                item["classification"] = resource_view.classification(row, context)
            observations.append(item)
        data["groups"].append(
            {
                "id": f"group-{number}",
                "count": len(group.rows),
                "metrics": group.totals,
                "project_attributed": group.project_attributed,
                "processes": observations,
            }
        )
    partial = any(
        capture.counts[key]
        for key in ("omitted", "unreadable", "identity_changed", "exited")
    )
    partial |= any(
        total["measured"] < len(rows) for total in data["observed_totals"].values()
    )
    partial |= args.network and (
        context.socket_status != "available" or len(context.network) < len(rows)
    )
    partial |= mode == "project" and len(context.projects) < len(rows)
    status = "partial" if partial else "available"
    if (
        not rows
        and capture.counts["enumerated"]
        and capture.counts["attempted"] != capture.counts["filtered"]
    ):
        status = "unavailable"
    return resources.Section(status, data, tuple(limitations)), visible


def _payload(timestamp, sections):
    data = {}
    for name, section in sections.items():
        observed = section.data
        if name == "disk" and observed:
            observed = {
                "volumes": [
                    {"id": volume.identity, **volume.data}
                    for volume in observed["volumes"]
                ],
                "unavailable": observed["unavailable"],
            }
        data[name] = {
            "status": section.status,
            "limitations": section.limitations,
            "data": observed,
        }
    return {
        "schema": "portsweep.system",
        "schema_version": 1,
        "captured_at": timestamp,
        "platform": {
            "name": sys.platform,
            "capabilities": {
                "verified_local_disk": sys.platform in ("win32", "linux"),
                "process_resources": "best_effort",
                "project_markers": sys.platform in ("win32", "linux"),
            },
        },
        "units": {
            "memory": "bytes",
            "disk": "bytes",
            "cpu_time": "seconds",
            "host_cpu_percent_basis": "all_logical_cpus",
            "process_cpu_percent_basis": "one_logical_cpu",
        },
        "sections": data,
    }


def _pct(value):
    return f"{value:g}%" if value is not None else "unavailable"


def _capacity(label, row):
    return (
        f"{label}  {memory(row['used_bytes'])} used / {memory(row['total_bytes'])} total"
        f"  {memory(row['available_bytes'])} available  ({_pct(row['used_percent'])})"
    )


def _render(output, sections, groups, args):
    for name, section in sections.items():
        data = section.data
        if name == "memory" and data:
            output.print(_capacity("Memory", data["physical"]))
            paging = (
                "Page file (estimate)"
                if data["paging"]["kind"] == "page_file_estimate"
                else "Swap"
            )
            output.print(_capacity(paging, data["paging"]))
        elif name == "cpu" and data:
            output.print(
                f"CPU  {_pct(data['used_percent'])} used"
                f"  {data['logical_count'] or '-'} logical / {data['physical_count'] or '-'} physical"
            )
        elif name == "disk" and data:
            for volume in data["volumes"]:
                output.print(
                    _capacity(f"Disk {literal(volume.label)[:90]}", volume.data)
                )
            for item in data["unavailable"]:
                reason = item["reason"].replace("_", " ")
                output.print(f"Disk request {item['request']}: {reason}")
        elif name == "processes" and data:
            counts = data["coverage"]
            output.print(
                f"Processes  {counts['verified']} matched / {counts['enumerated']} enumerated"
                f"  {len(groups)}/{data['group_count']} {args.group} groups shown"
            )
            for group, observed in zip(groups, data["groups"], strict=True):
                label = literal(group.label)[:70] or "Unknown"
                if args.group == "process":
                    label += f" (PID {group.rows[0].info.pid})"
                parts = [f"{label}  {len(group.rows)} process(es)"]
                for key, metric in group.totals.items():
                    title = {
                        "rss_bytes": "RSS",
                        "private_bytes": "private",
                        "uss_bytes": "USS",
                        "cpu_percent": "CPU",
                    }[key]
                    formatted = (
                        _pct(metric["value"])
                        if key == "cpu_percent"
                        else memory(metric["value"])
                    )
                    parts.append(
                        f"{title} {formatted} ({metric['measured']}/{len(group.rows)})"
                    )
                if args.network:
                    bindings = [
                        item["observed_bindings"] for item in observed["processes"]
                    ]
                    parts.append(
                        f"observed bindings {sum(v for v in bindings if v is not None)}"
                        f" ({sum(v is not None for v in bindings)}/{len(bindings)} measured)"
                    )
                output.print("  ".join(parts))
            if args.memory:
                output.print("RSS can count shared pages more than once.")
            if args.classify:
                output.print(
                    f"Development service evidence: {data['development']['count']} process(es)."
                )
        if section.status != "available":
            output.print(f"{name.capitalize()} coverage: {section.status}.")


def run(output, errors, args, parser):
    _options(args, parser)
    timestamp = datetime.now(UTC).isoformat()
    sections, groups = {}, []
    try:
        if args.memory:
            sections["memory"] = _attempt(resources.host_memory, 1.0)
        if args.cpu:
            sections["cpu"] = _attempt(resources.host_cpu, 1.0)
        if args.disk:
            paths = tuple(map(Path, args.disk_path or (".",)))
            sections["disk"] = _attempt(
                lambda budget: resources.filesystem_metrics(paths, budget), 1.5
            )
        if args.processes:
            sections["processes"], groups = _process_data(args)
        if args.json:
            print(json.dumps(_payload(timestamp, sections), allow_nan=False))
        else:
            _render(output, sections, groups, args)
    except KeyboardInterrupt:
        errors.print("System collection interrupted.")
        return 130
    if not any(
        section.status in ("available", "partial") for section in sections.values()
    ):
        errors.print("No requested resource observations are available.")
        return 1
    return 0
