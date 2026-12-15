"""Deterministic diagnostics over typed captures, with fixed read-only actions."""

from collections import Counter, defaultdict
from dataclasses import replace

from portsweep import conflicts, docker_resources, inventory, resources
from portsweep.diagnose_collect import SOURCE_CATEGORIES
from portsweep.diagnose_model import SEVERITY_RANK, Finding, Rule, number
from portsweep.inventory_view import verified_process

CATALOG = {
    "network.bind-conflict": Rule(
        "network",
        "warning",
        "medium",
        "An expected endpoint has an observed binding",
        "The passive preflight found a binding that may overlap the requested endpoint.",
        "portsweep check PORT",
        ("Socket options and bind success are unknown.",),
    ),
    "network.bind-ambiguous": Rule(
        "network",
        "info",
        "low",
        "An expected endpoint needs address or owner review",
        "The existing preflight marks the requested binding as ambiguous.",
        "portsweep check PORT",
        ("Scope, dual-stack behavior and shared bindings can affect the result.",),
    ),
    "network.expectation-unassessed": Rule(
        "network",
        "info",
        "high",
        "An expected endpoint could not be assessed",
        "The requested preflight had insufficient or unsupported socket visibility.",
        "portsweep doctor",
        ("The observation cannot establish whether the request is available.",),
    ),
    "network.owner-unresolved": Rule(
        "network",
        "info",
        "high",
        "Some endpoint owners are unresolved",
        "The socket table has bindings without a verified process instance.",
        "portsweep scan",
        ("Permissions, missing PIDs and process exit can limit attribution.",),
    ),
    "network.identity-inconsistent": Rule(
        "network",
        "info",
        "high",
        "Socket process evidence changed or disagreed",
        "The capture discarded contradictory or changed process ownership.",
        "portsweep scan",
        ("A snapshot can race with process replacement.",),
    ),
    "dev.wildcard-listener": Rule(
        "network",
        "info",
        "medium",
        "A development listener uses wildcard scope",
        "Phase A development evidence is associated with a wildcard TCP listener.",
        "portsweep inspect PORT --project",
        ("Local bind scope does not establish external reachability.",),
    ),
    "dev.duplicate-listener": Rule(
        "network",
        "info",
        "low",
        "Related development listeners use different ports",
        "Distinct verified instances share project and executable evidence.",
        "portsweep projects",
        ("Multiple listeners can serve intentional project roles.",),
    ),
    "project.ambiguous-root": Rule(
        "system",
        "info",
        "high",
        "Some native project roots are ambiguous",
        "Local project evidence was insufficient to choose a root.",
        "portsweep projects",
        ("A project marker alone does not establish ownership.",),
    ),
    "project.ambiguous-listener-root": Rule(
        "network",
        "info",
        "high",
        "Some listener project evidence is ambiguous",
        "The development classifier observed competing native project evidence.",
        "portsweep projects",
        ("Ambiguous observations stay outside project findings.",),
    ),
    "system.memory-low": Rule(
        "system",
        "warning",
        "high",
        "Available physical memory is low",
        "The provider's available physical memory estimate is at or below the selected threshold.",
        "portsweep system --memory",
        ("Availability can change as the operating system reclaims cache.",),
    ),
    "system.cpu-sample-high": Rule(
        "system",
        "info",
        "high",
        "CPU utilization was high in this sample",
        "One finite host CPU sample reached the selected threshold.",
        "portsweep system --cpu",
        ("A single sample cannot establish sustained CPU pressure.",),
    ),
    "storage.disk-threshold": Rule(
        "storage",
        "warning",
        "high",
        "A local filesystem is near capacity",
        "An admitted local filesystem reached the configured utilization threshold.",
        "portsweep system --disk",
        ("Filesystem capacity and writable quotas can differ.",),
    ),
    "system.large-working-set": Rule(
        "system",
        "info",
        "high",
        "An observed application has a large working set",
        "Known resident sets within one application family reached the selected threshold.",
        "portsweep system --memory --processes",
        ("Summed resident sets can count shared pages repeatedly.",),
    ),
    "project.large-working-set": Rule(
        "system",
        "info",
        "medium",
        "A project has large associated working sets",
        "Processes with bounded local project evidence reached the selected threshold.",
        "portsweep system --memory --processes --group project",
        (
            "Project attribution is inferred and RSS is not guaranteed reclaimable memory.",
        ),
    ),
    "docker.engine-unavailable": Rule(
        "docker",
        "info",
        "high",
        "Local Docker lifecycle evidence is unavailable",
        "The lifecycle collector could not get a usable local Docker listing.",
        "portsweep docker",
        ("Endpoint checks, daemon availability and permissions can limit the view.",),
    ),
    "docker.incomplete-visibility": Rule(
        "docker",
        "info",
        "high",
        "Docker lifecycle visibility is limited",
        "The retained inventory or bounded inspection omits part of the Docker view.",
        "portsweep docker audit",
        ("Counts describe the retained observation and selected detail.",),
    ),
    "docker.inactive-accumulation": Rule(
        "docker",
        "info",
        "high",
        "Many containers were observed inactive",
        "The observed created, exited and dead counts reached the configured threshold.",
        "portsweep docker audit --status exited",
        ("Lifecycle and age are insufficient to determine disposability.",),
    ),
    "docker.restarting": Rule(
        "docker",
        "info",
        "high",
        "Containers reported restarting status",
        "The daemon listed one or more containers in the restarting state.",
        "portsweep docker audit --status restarting",
        ("One observation cannot establish a restart loop.",),
    ),
    "docker.restart-increase": Rule(
        "docker",
        "warning",
        "high",
        "A container restart counter increased",
        "Two ordered observations of the same full identity and creation time report a higher counter.",
        "portsweep docker audit",
        ("The observations do not establish frequency beyond this interval.",),
    ),
    "docker.unhealthy": Rule(
        "docker",
        "warning",
        "high",
        "Inspected containers reported unhealthy",
        "Selected container details report an unhealthy health-check state.",
        "portsweep docker audit",
        ("Health checks reflect the container's configured probe.",),
    ),
    "docker.preview-overlap": Rule(
        "docker",
        "info",
        "low",
        "Compose preview environments may overlap",
        "Identical reported image and target binding shapes publish distinct host ports within one service.",
        "portsweep docker duplicates",
        ("Intentional deployment and review variants can share this evidence.",),
    ),
    "docker.ambiguous-project": Rule(
        "docker",
        "info",
        "high",
        "Some Compose service labels lack project context",
        "A service label is present without a corresponding project label.",
        "portsweep docker audit",
        ("Names and images alone do not prove project membership.",),
    ),
    "docker.image-storage": Rule(
        "storage",
        "info",
        "high",
        "Docker reports substantial image storage",
        "The daemon's rounded image category reached the diagnostic threshold.",
        "portsweep docker storage",
        ("Image accounting can include shared layers.",),
    ),
    "docker.build-cache-storage": Rule(
        "storage",
        "info",
        "high",
        "Docker reports substantial build cache",
        "The daemon's rounded build-cache category reached the selected threshold.",
        "portsweep docker storage",
        ("Cache accounting does not quantify host space recovery.",),
    ),
    "docker.writable-layer-storage": Rule(
        "storage",
        "info",
        "high",
        "Docker reports substantial container layer storage",
        "The daemon's writable-layer category reached the diagnostic threshold.",
        "portsweep docker storage",
        ("The summary cannot isolate inactive-container bytes.",),
    ),
    "docker.reclaimable-reported": Rule(
        "storage",
        "info",
        "high",
        "Docker reports a sizable reclaimable estimate",
        "One storage category reached the diagnostic threshold for daemon-reported estimates.",
        "portsweep docker storage",
        (
            "Reclaimable estimates are category-specific and do not establish safe deletion.",
        ),
    ),
    "docker.volumes-outside-active-count": Rule(
        "storage",
        "info",
        "high",
        "Docker reports volumes outside its active count",
        "The local-volume total exceeds Docker's reported active count.",
        "portsweep docker storage",
        ("The aggregate cannot identify individual volumes or their intended use.",),
    ),
    "docker.virtual-disk-large": Rule(
        "storage",
        "info",
        "high",
        "The default-path Docker disk file is large",
        "Observed logical VHDX length reached the diagnostic threshold.",
        "portsweep docker storage --virtual-disk",
        (
            "Active-disk attribution is unknown and logical length alone does not quantify physical allocation or recovery.",
        ),
    ),
    "docker.virtual-disk-host-capacity": Rule(
        "storage",
        "warning",
        "high",
        "The observed Docker disk's filesystem is near capacity",
        "The filesystem containing the default-path candidate reached the selected threshold.",
        "portsweep docker storage --virtual-disk",
        ("Host space usage includes other files on the same filesystem.",),
    ),
    "coverage.source-limited": Rule(
        "system",
        "info",
        "high",
        "A diagnostic source has limited coverage",
        "A requested source returned partial, expired, stale, unavailable or unsupported observations.",
        "portsweep doctor",
        ("Unobserved resources cannot be assessed.",),
    ),
}


class _Findings:
    def __init__(self, capture):
        self.capture = capture
        self.items = {}

    def add(
        self,
        rule_id,
        references,
        source,
        values,
        *,
        extra=(),
        category=None,
        observed=None,
    ):
        rule = CATALOG[rule_id]
        if category is not None:
            rule = replace(rule, category=category)
        key = rule_id, tuple(sorted(set(references)))
        if key not in self.items:
            evidence = (
                self.capture.evidence(source, values, observed=observed),
                *extra,
            )
            self.items[key] = Finding(rule_id, rule, key[1], evidence)

    def ordered(self):
        ordered = sorted(
            self.items.values(),
            key=lambda item: (
                SEVERITY_RANK[item.rule.severity],
                item.rule.category,
                item.rule_id,
                item.resources,
            ),
        )
        return tuple(
            replace(item, identity=f"finding-{number}")
            for number, item in enumerate(ordered, 1)
        )


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _endpoint_ref(capture, row):
    return capture.ref(
        "endpoint", (row.protocol, row.family, row.address, row.port, row.pid)
    )


def _network(capture, findings, expected, address):
    source = capture.sources["sockets"]
    if not source.usable:
        for port, protocol in expected:
            reference = capture.ref("expectation", (port, protocol))
            findings.add(
                "network.expectation-unassessed",
                (reference,),
                "sockets",
                {"port": port, "protocol": protocol},
            )
        return
    observed = source.data
    rows = observed.inventory.endpoints
    unresolved = [row for row in rows if verified_process(row) is None]
    if unresolved:
        findings.add(
            "network.owner-unresolved",
            [_endpoint_ref(capture, row) for row in unresolved[:8]],
            "sockets",
            {"unresolved_bindings": len(unresolved), "observed_bindings": len(rows)},
        )
    if observed.identity_issues:
        changed = [
            row for row in rows if row.owner.status == inventory.OwnerStatus.CHANGED
        ]
        findings.add(
            "network.identity-inconsistent",
            [_endpoint_ref(capture, row) for row in changed[:8]],
            "sockets",
            {"affected_bindings": observed.identity_issues},
        )
    views = {
        protocol: conflicts.PortView(observed.inventory, protocol, address)
        for protocol in {item[1] for item in expected}
    }
    rule_for = {
        conflicts.Status.OBSERVED: "network.bind-conflict",
        conflicts.Status.AMBIGUOUS: "network.bind-ambiguous",
        conflicts.Status.INSUFFICIENT: "network.expectation-unassessed",
        conflicts.Status.UNSUPPORTED: "network.expectation-unassessed",
        conflicts.Status.FAILED: "network.expectation-unassessed",
    }
    for port, protocol in expected:
        assessment = views[protocol].assess(port)
        if (rule := rule_for.get(assessment.status)) is None:
            continue
        reference = capture.ref("expectation", (port, protocol))
        refs = [
            reference,
            *(
                _endpoint_ref(capture, match.endpoint)
                for match in assessment.matches[:8]
            ),
        ]
        known = {
            (p.pid, p.created)
            for match in assessment.matches
            if (p := verified_process(match.endpoint))
        }
        findings.add(
            rule,
            refs,
            "sockets",
            {
                "port": port,
                "protocol": protocol,
                "matching_bindings": len(assessment.matches),
                "verified_instances": len(known),
                "address_supplied": address is not None,
                "assessment": assessment.status,
            },
        )


def _development(capture, findings, item):
    rows, ambiguous = item.data
    groups = defaultdict(dict)
    wildcard = []
    for observation in rows:
        row = observation.endpoint
        owner = verified_process(row)
        if owner is None:
            continue
        if row.scope == inventory.Scope.WILDCARD:
            wildcard.append(row)
        if observation.project and observation.runtime and owner.executable:
            key = (observation.project, observation.runtime, owner.executable)
            groups[key].setdefault((owner.pid, owner.created), set()).add(row.port)
    if wildcard:
        findings.add(
            "dev.wildcard-listener",
            [_endpoint_ref(capture, row) for row in wildcard[:8]],
            "development",
            {
                "observed_bindings": len(wildcard),
                "example_ports": sorted({row.port for row in wildcard})[:8],
            },
        )
    if ambiguous:
        findings.add(
            "project.ambiguous-listener-root",
            (capture.ref("scope", "developer"),),
            "development",
            {"ambiguous_instances": ambiguous},
        )
    for key, group in groups.items():
        ports = set().union(*group.values())
        if (
            len(group) >= 2
            and len(ports) >= 2
            and len({frozenset(value) for value in group.values()}) >= 2
        ):
            ref = capture.ref("native-family", key)
            findings.add(
                "dev.duplicate-listener",
                (ref,),
                "development",
                {
                    "instances": len(group),
                    "distinct_ports": len(ports),
                    "example_ports": sorted(ports)[:8],
                },
            )


def _host(capture, findings, thresholds):
    item = capture.sources["memory"]
    if item.usable:
        physical = _mapping(_mapping(item.data).get("physical"))
        total = resources.byte_count(physical.get("total_bytes"))
        available = resources.byte_count(physical.get("available_bytes"))
        if total and available is not None and available <= total:
            percent = available / total * 100
            if percent <= thresholds.memory_available_percent:
                findings.add(
                    "system.memory-low",
                    (capture.ref("host", "memory"),),
                    "memory",
                    {
                        "total_bytes": total,
                        "available_bytes": available,
                        "available_percent": round(percent, 2),
                        "threshold_percent": thresholds.memory_available_percent,
                    },
                )
    item = capture.sources["cpu"]
    if item.usable:
        cpu = _mapping(item.data)
        usage = number(cpu.get("used_percent"), 100)
        seconds = number(cpu.get("sample_seconds"), 30)
        if usage is not None and seconds and usage >= thresholds.cpu_used_percent:
            findings.add(
                "system.cpu-sample-high",
                (capture.ref("host", "cpu"),),
                "cpu",
                {
                    "used_percent": usage,
                    "sample_seconds": seconds,
                    "threshold_percent": thresholds.cpu_used_percent,
                },
            )
    item = capture.sources["working_sets"]
    if item.usable:
        data = item.data
        if data.ambiguous_projects:
            findings.add(
                "project.ambiguous-root",
                (capture.ref("scope", "native-projects"),),
                "working_sets",
                {"ambiguous_processes": data.ambiguous_projects},
            )
        threshold = thresholds.working_set_mib * 2**20
        for group_type, collection, rule_id in (
            ("application", data.applications, "system.large-working-set"),
            ("project", data.projects, "project.large-working-set"),
        ):
            for group in collection:
                if group_type == "project" and not group.project_attributed:
                    continue
                rss = group.totals.get("rss_bytes", {})
                value = resources.byte_count(rss.get("value"))
                measured = resources.byte_count(rss.get("measured"))
                if (
                    value is not None
                    and value >= threshold
                    and measured
                    and measured <= len(group.rows)
                ):
                    ref = capture.ref(
                        group_type, tuple(row.identity for row in group.rows)
                    )
                    findings.add(
                        rule_id,
                        (ref,),
                        "working_sets",
                        {
                            "observed_rss_bytes": value,
                            "measured_processes": measured,
                            "total_processes": len(group.rows),
                            "threshold_bytes": threshold,
                        },
                    )


def _filesystem(capture, findings, thresholds, source, scope, data, rule_id):
    percent = number(data.get("used_percent"), 100)
    total = resources.byte_count(data.get("total_bytes"))
    available = resources.byte_count(data.get("available_bytes"))
    if (
        percent is not None
        and total
        and available is not None
        and available <= total
        and percent >= thresholds.disk_used_percent
    ):
        findings.add(
            rule_id,
            (capture.ref("filesystem", scope),),
            source,
            {
                "used_percent": percent,
                "total_bytes": total,
                "available_bytes": available,
                "threshold_percent": thresholds.disk_used_percent,
            },
        )


def _docker(capture, findings, thresholds, source):
    data = source.data
    rows = tuple(sorted(data.records, key=lambda row: row.identifier))
    counts = Counter(row.state for row in rows)
    inactive = sum(counts[state] for state in ("created", "exited", "dead"))
    if inactive >= thresholds.inactive_containers:
        findings.add(
            "docker.inactive-accumulation",
            (capture.ref("scope", "containers"),),
            "docker_lifecycle",
            {
                "observed_inactive": inactive,
                "observed_total": len(rows),
                "threshold_count": thresholds.inactive_containers,
            },
        )
    for predicate, rule_id in (
        (lambda row: row.state == "restarting", "docker.restarting"),
        (
            lambda row: (
                row.detail_status == "available"
                and row.detail
                and row.detail.health == "unhealthy"
            ),
            "docker.unhealthy",
        ),
        (lambda row: bool(row.service) and not row.project, "docker.ambiguous-project"),
    ):
        matching = [row for row in rows if predicate(row)]
        if matching:
            refs = [capture.ref("container", row.identifier) for row in matching[:8]]
            findings.add(
                rule_id,
                refs,
                "docker_lifecycle",
                {"matching_containers": len(matching), "observed_total": len(rows)},
                observed=data.detail_observed
                if rule_id == "docker.unhealthy"
                else None,
            )
    for change in data.restart_changes:
        earlier = capture.evidence(
            "docker_lifecycle",
            {"restart_count": change.before},
            observed=change.first_at,
        )
        later = capture.evidence(
            "docker_lifecycle",
            {"restart_count": change.after},
            observed=change.second_at,
        )
        findings.add(
            "docker.restart-increase",
            (capture.ref("container", change.identifier),),
            "docker_lifecycle",
            {"observed_increase": change.after - change.before},
            extra=(earlier, later),
        )
    candidates = docker_resources.duplicates(rows)
    for candidate in candidates:
        if len(candidate.records) >= thresholds.duplicate_minimum:
            refs = [
                capture.ref("container", row.identifier)
                for row in candidate.records[:8]
            ]
            findings.add(
                "docker.preview-overlap",
                refs,
                "docker_lifecycle",
                {
                    "related_containers": len(candidate.records),
                    "different_host_ports": len(candidate.ports),
                    "recognized_deployment_role_signals": candidate.role_count,
                    "comparison": "same_compose_service_image_reference_and_target_bindings",
                },
            )


def _storage(capture, findings, thresholds):
    item = capture.sources["filesystems"]
    if item.usable:
        for volume in item.data.get("volumes", ()):
            _filesystem(
                capture,
                findings,
                thresholds,
                "filesystems",
                volume.identity,
                volume.data,
                "storage.disk-threshold",
            )
    item = capture.sources["docker_storage"]
    if item.usable:
        categories = _mapping(item.data)
        for key, rule_id, gib in (
            ("images", "docker.image-storage", thresholds.image_storage_gib),
            ("build_cache", "docker.build-cache-storage", thresholds.build_cache_gib),
            (
                "containers",
                "docker.writable-layer-storage",
                thresholds.writable_layers_gib,
            ),
        ):
            measure = resources.byte_count(
                _mapping(categories.get(key)).get("reported_bytes")
            )
            if measure is not None and measure >= gib * 2**30:
                findings.add(
                    rule_id,
                    (capture.ref("docker-storage-category", key),),
                    "docker_storage",
                    {
                        "category": key,
                        "reported_bytes": measure,
                        "threshold_bytes": gib * 2**30,
                    },
                )
        for key in ("images", "containers", "volumes", "build_cache"):
            value = resources.byte_count(
                _mapping(categories.get(key)).get("reclaimable_bytes")
            )
            if value is not None and value >= thresholds.reclaimable_gib * 2**30:
                findings.add(
                    "docker.reclaimable-reported",
                    (capture.ref("docker-storage-category", key),),
                    "docker_storage",
                    {
                        "category": key,
                        "daemon_estimate_bytes": value,
                        "threshold_bytes": thresholds.reclaimable_gib * 2**30,
                    },
                )
        volumes = _mapping(categories.get("volumes"))
        total, active = (
            resources.byte_count(volumes.get("count")),
            resources.byte_count(volumes.get("active")),
        )
        if total is not None and active is not None and active < total:
            findings.add(
                "docker.volumes-outside-active-count",
                (capture.ref("docker-storage-category", "volumes"),),
                "docker_storage",
                {
                    "reported_total": total,
                    "reported_active": active,
                    "outside_active_count": total - active,
                },
            )
    item = capture.sources["virtual_disk"]
    if item.usable:
        value = item.data
        length = resources.byte_count(value.get("logical_file_bytes"))
        if length is not None and length >= thresholds.virtual_disk_gib * 2**30:
            findings.add(
                "docker.virtual-disk-large",
                (capture.ref("disk-file", "desktop-default"),),
                "virtual_disk",
                {
                    "logical_file_bytes": length,
                    "allocated_bytes": resources.byte_count(
                        value.get("reported_allocated_bytes")
                    ),
                    "active_disk_confidence": "unknown",
                    "threshold_bytes": thresholds.virtual_disk_gib * 2**30,
                },
            )
        if isinstance(host := value.get("host_filesystem"), dict):
            _filesystem(
                capture,
                findings,
                thresholds,
                "virtual_disk",
                "desktop-filesystem",
                host,
                "docker.virtual-disk-host-capacity",
            )


def evaluate(capture, thresholds, *, expected=(), address=None):
    findings = _Findings(capture)
    for source, evidence in capture.sources.items():
        if evidence.status in ("available", "skipped"):
            continue
        rule_id = (
            (
                "docker.incomplete-visibility"
                if evidence.usable
                else "docker.engine-unavailable"
            )
            if source == "docker_lifecycle"
            else "coverage.source-limited"
        )
        findings.add(
            rule_id,
            (capture.ref("source", source),),
            source,
            {"source": source, "coverage": evidence.status},
            category=SOURCE_CATEGORIES[source]
            if rule_id == "coverage.source-limited"
            else None,
        )
    _network(capture, findings, expected, address)
    if (source := capture.sources["development"]).usable:
        _development(capture, findings, source)
    _host(capture, findings, thresholds)
    if (source := capture.sources["docker_lifecycle"]).usable:
        _docker(capture, findings, thresholds, source)
    _storage(capture, findings, thresholds)
    return findings.ordered()
