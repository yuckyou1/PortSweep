"""Project context for selected inventory and inspection."""

import json
from collections import Counter, defaultdict

from rich.text import Text

from portsweep import output
from portsweep.inventory import collect
from portsweep.inventory_view import ScanFilters, group_processes
from portsweep.projects import Attributor


def _summary(rows):
    endpoints = [row for group, _ in rows for row in group.endpoints]
    known = [
        group.process.rss
        for group, _ in rows
        if group.process is not None and group.process.rss is not None
    ]
    scopes = Counter(row.scope for row in endpoints)
    return {
        "verified_processes": sum(group.process is not None for group, _ in rows),
        "known_process_rss_bytes": sum(known) if known else None,
        "processes_with_known_rss": len(known),
        "tcp_endpoints": sum(row.protocol == "tcp" for row in endpoints),
        "udp_endpoints": sum(row.protocol == "udp" for row in endpoints),
        "binding_scopes": dict(sorted(scopes.items())),
        "ports": [
            {"protocol": protocol, "port": port}
            for protocol, port in sorted(
                {(row.protocol, row.port) for row in endpoints}
            )
        ],
    }


def _association(group, attribution, observed):
    return {
        "method": attribution.method,
        "evidence": attribution.evidence,
        "markers": list(attribution.markers),
        "process_identity_verified": group.process is not None,
        "uptime_seconds": int(group.process.uptime(observed))
        if group.process
        else None,
        "endpoint_count": len(group.endpoints),
    }


def _explain(console, item):
    console.print(Text(f"  Classification: {item.category} ({item.confidence})"))
    for detail in (*item.evidence, *item.limitations):
        console.print(Text(f"    {output.literal(detail)}"))


def _show_group(console, rows, summary, observed, *, compact, show_paths, classifier):
    first = rows[0][1]
    title = (
        f"Inferred project: {output.literal(first.name)}"
        if first.name
        else f"Unknown project: {first.evidence}"
    )
    console.print(Text(title, style=output.ACCENT))
    if show_paths and first.root is not None:
        console.print(Text(f"  Root: {output.literal(str(first.root))}"))
    console.print(
        f"  Verified processes: {summary['verified_processes']} / "
        f"TCP {summary['tcp_endpoints']} / UDP {summary['udp_endpoints']} / "
        f"Known associated RSS: {output.memory(summary['known_process_rss_bytes'])}"
    )
    ports = summary["ports"]
    cap = 6 if compact else 16
    shown = ", ".join(f"{item['port']}/{item['protocol']}" for item in ports[:cap])
    if len(ports) > cap:
        shown += f", +{len(ports) - cap} more"
    scopes = ", ".join(
        f"{scope} {count}" for scope, count in summary["binding_scopes"].items()
    )
    console.print(Text(f"  Ports: {shown} / Scope: {scopes}"))
    for group, evidence in rows:
        process = group.process
        if process is None:
            console.print(
                Text(f"  Unverified socket owner: {group.endpoints[0].owner.status}")
            )
            continue
        name = output.literal(process.name) if process.name else "name unavailable"
        detail = (
            f"  PID {process.pid} {name} / up {output.uptime(process.uptime(observed))}"
        )
        if not compact and evidence.root is not None:
            detail += f" / {evidence.evidence} ({', '.join(evidence.markers)})"
        console.print(Text(detail))
        if classifier is not None:
            _explain(console, classifier.classify(group.endpoints[0]))
    if compact and first.markers:
        console.print(Text(f"  Marker evidence: {', '.join(first.markers)}"))


def group_associations(rows, attributor):
    buckets = defaultdict(list)
    for group in group_processes(rows):
        context = attributor.attribute(group.process)
        if context.method != "outside_root":
            buckets[context.root or context.method].append((group, context))
    groups = [(rows, _summary(rows)) for rows in buckets.values()]
    groups.sort(
        key=lambda item: (
            item[0][0][1].root is None,
            (item[0][0][1].name or "").casefold(),
        )
    )
    return groups


def run(console, stderr, args):
    try:
        attributor = Attributor(args.path)
    except OSError:
        stderr.print(
            "The selected project root is unavailable or cannot be verified as local."
        )
        return 1
    inventory = collect(port=args.port, details=True, include_account=False)
    rows = ScanFilters(process=args.process).select(inventory)
    groups = group_associations(rows, attributor)
    if args.sort == "memory":
        groups.sort(
            key=lambda item: (
                item[1]["known_process_rss_bytes"] is None,
                -(item[1]["known_process_rss_bytes"] or 0),
            )
        )
    if args.json:
        print(
            json.dumps(
                {
                    "schema_version": 1,
                    "coverage": {
                        "status": inventory.coverage.lower(),
                        "notes": inventory.notes,
                    },
                    "groups": [
                        {
                            "attributed": entries[0][1].root is not None,
                            "summary": stats,
                            "associations": [
                                _association(group, item, inventory.observed)
                                for group, item in entries
                            ],
                        }
                        for entries, stats in groups
                    ],
                },
                indent=2,
            )
        )
    else:
        from portsweep.development import Classifier

        classifier = (
            None if args.compact else Classifier(inventory, attributor=attributor)
        )
        if not groups:
            console.print("No visible project evidence matches these filters.")
        for entries, stats in groups:
            _show_group(
                console,
                entries,
                stats,
                inventory.observed,
                compact=args.compact,
                show_paths=args.show_paths,
                classifier=classifier,
            )
        output._notes(console, inventory)
        console.print(
            "Working-directory evidence is inferred. RSS covers associated visible processes."
        )
    return 0 if inventory.usable else 1


def inspect_context(console, inventory, *, show_paths=False, docker_view=None):
    from portsweep.development import Classifier

    classifier = Classifier(inventory, docker_view=docker_view)
    for group in group_processes(list(inventory.endpoints)):
        item = classifier.attributor.attribute(group.process)
        identity = f"PID {group.process.pid}" if group.process else "Unverified owner"
        name = output.literal(item.name) if item.name else "Unknown"
        source = f" ({', '.join(item.markers)})" if item.markers else ""
        console.print(
            Text(f"{identity} / Inferred project: {name} / {item.evidence}{source}")
        )
        if show_paths and item.root is not None:
            console.print(Text(f"  Root: {output.literal(str(item.root))}"))
        _explain(console, classifier.classify(group.endpoints[0]))
