"""Terminal projections for the resource workspace."""

import os
from dataclasses import dataclass
from pathlib import Path

from rich.console import Group
from rich.table import Table
from rich.text import Text

from portsweep.output import literal, memory
from portsweep.reports import timestamp

NETWORK, PROJECTS, DOCKER, CHANGES, OVERVIEW, PROCESSES, STORAGE, DIAGNOSTICS = range(8)
VIEWS = (
    "Network",
    "Projects",
    "Docker",
    "History / Changes",
    "Overview",
    "Processes",
    "Storage",
    "Diagnostics",
)
NAVIGATION = (
    ("0", OVERVIEW, "Overview", "Home"),
    ("1", NETWORK, "Network", "Net"),
    ("6", PROCESSES, "Processes", "Procs"),
    ("2", PROJECTS, "Projects", "Proj"),
    ("3", DOCKER, "Docker", "Docker"),
    ("5", STORAGE, "Storage", "Disk"),
    ("7", DIAGNOSTICS, "Diagnostics", "Diag"),
    ("4", CHANGES, "Changes", "Changes"),
)
PROCESS_MODES = ("application", "tree", "project", "process")
DOCKER_MODES = ("lifecycle", "compose", "mappings")
FRESHNESS = {
    "host": 12,
    "lifecycle": 30,
    "processes": 30,
    "process-projects": 30,
    "developer": 15,
    "docker-storage": 60,
    "virtual-disk": 60,
    "container-stats": 15,
    "diagnostics": 30,
    "history": 60,
}


@dataclass(frozen=True, slots=True)
class Entry:
    key: object
    cells: tuple[str, ...]
    detail: str
    metric: float | None = None
    record: object = None


def percent(value):
    return "—" if value is None else f"{value:g}%"


def _moment(value):
    return timestamp(value) or "unavailable"


def _scope_status(section):
    return (
        "On demand"
        if section is None
        else (
            "Current"
            if section.status == "available"
            else section.status.replace("_", " ").capitalize()
        )
    )


def _bar(used):
    if used is None:
        return "—"
    level = min(10, max(0, round(used / 10)))
    return "━" * level + "─" * (10 - level)


def sparkline(samples):
    if len(samples) < 2:
        return "Waiting for samples"
    blocks = "▁▂▃▄▅▆▇█"
    return "".join(blocks[min(7, max(0, int(value * 7 / 100)))] for value in samples)


def _tile(title, headline, detail, indicator="", *, accent=""):
    label = Text(title, style="bold")
    label.append("\n" + headline, style=f"bold {accent}" if accent else "bold")
    label.append("\n" + detail)
    if indicator:
        label.append("\n" + indicator, style="dim")
    return label


def overview(app):
    host_source = app.sources["host"]
    host = host_source.value
    sections = host.sections if host else {}
    cpu, memory_section, fs = (
        sections.get(name) for name in ("cpu", "memory", "filesystems")
    )
    cpu_value = (cpu.data or {}).get("used_percent") if cpu else None
    physical = (memory_section.data or {}).get("physical", {}) if memory_section else {}
    volumes = (fs.data or {}).get("volumes", ()) if fs else ()
    disk = volumes[0].data if volumes else {}
    mem_usage = physical.get("used_percent")
    disk_usage = disk.get("used_percent")
    accent = "" if app.no_color else app.current_theme.primary

    def host_label(section):
        if host and not host_source.fresh(FRESHNESS["host"]):
            return "Refreshing" if host_source.state == "refreshing" else "Stale"
        return (
            host_source.describe(FRESHNESS["host"])
            if not host
            else _scope_status(section)
        )

    grid = Table.grid(expand=True, padding=(0, 2))
    for _ in range(3):
        grid.add_column(ratio=1)
    grid.add_row(
        _tile(
            "HOST CPU",
            percent(cpu_value),
            host_label(cpu),
            sparkline(app.samples["cpu"]),
            accent=accent,
        ),
        _tile(
            "PHYSICAL MEMORY",
            percent(mem_usage),
            host_label(memory_section),
            f"{memory(physical.get('available_bytes'))} available\n{memory(physical.get('used_bytes'))} used",
            accent=accent,
        ),
        _tile(
            "LOCAL FILESYSTEM",
            percent(disk_usage),
            host_label(fs),
            f"{_bar(disk_usage)}\n{memory(disk.get('available_bytes'))} available",
            accent=accent,
        ),
    )
    summary = app.summary
    lifecycle = app.sources["lifecycle"]
    developer = app.sources["developer"]
    dev = developer.value
    counts = lifecycle.value.counts if lifecycle.value else {}
    grid.add_row(Text(""), Text(""), Text(""))
    grid.add_row(
        _tile(
            "NETWORK",
            f"{summary.observed} bindings" if summary else "Waiting for inventory",
            f"{summary.verified} verified owners\n{summary.unresolved} unresolved"
            if summary
            else "Passive local sockets",
            app.network_state(),
            accent=accent,
        ),
        _tile(
            "DEVELOPMENT",
            f"{len({key for key, _ in dev.matches})} listener owners"
            if dev
            else "On demand",
            developer.describe(FRESHNESS["developer"])
            if dev
            else "Network: f for development evidence",
            accent=accent,
        ),
        _tile(
            "DOCKER",
            f"{sum(counts.values())} containers"
            if lifecycle.value
            else lifecycle.describe(30),
            f"{counts.get('running', 0)} running · {counts.get('restarting', 0)} restarting"
            if lifecycle.value
            else "Local daemon inventory",
            lifecycle.describe(FRESHNESS["lifecycle"]) if lifecycle.value else "",
            accent=accent,
        ),
    )
    diagnostics = app.sources["diagnostics"]
    title = Text("DIAGNOSTICS", style="bold")
    title.append(f"  {diagnostics.describe(FRESHNESS['diagnostics'])}", style="dim")
    lines = [title]
    if diagnostics.value:
        mode, _, findings = diagnostics.value
        lines.append(
            Text(
                f"{mode.title()} · {sum(row.rule.severity == 'warning' for row in findings)} warnings · {len(findings)} findings"
            )
        )
        for finding in findings[:3]:
            color = (
                app.current_theme.warning
                if finding.rule.severity == "warning" and not app.no_color
                else ""
            )
            lines.append(
                Text.assemble(
                    (finding.rule.severity.upper(), f"bold {color}".strip()),
                    f"  {finding.rule.title}",
                )
            )
        if not findings:
            lines.append(Text("No findings in the retained diagnostic coverage."))
    else:
        lines.append(
            Text("7 Diagnostics  /  r Quick check  /  d Deep check", style="dim")
        )
    return Group(grid, Text(""), *lines)


def process_rows(source, projects, mode, developer, *, show_private):
    if source.value is None:
        return []
    value = source.value
    project_data = projects.value
    valid_projects = (
        project_data and project_data.process_observed == source.observation.observed
    )
    groups = (
        project_data.groups
        if mode == "project" and valid_projects
        else value.groups.get(mode, ())
    )
    roots = (
        {id(group): root for root, group in project_data.by_root.items()}
        if valid_projects
        else {}
    )
    result = []
    for group in groups:
        first = group.rows[0].info
        first_key = first.pid, first.created
        if (
            mode == "application"
            and first.executable
            and Path(first.executable).is_absolute()
        ):
            key = mode, os.path.normcase(first.executable)
        elif mode == "tree":
            root = min(group.rows, key=lambda row: (row.info.created, row.info.pid))
            key = mode, root.identity
        elif mode == "project":
            key = mode, roots.get(id(group))
        else:
            key = mode, first_key
        rss = group.totals["rss_bytes"]
        cpu = group.totals["cpu_percent"]
        description = [
            group.label,
            f"{len(group.rows)} verified observations",
            f"RSS {memory(rss['value'])} · measured {rss['measured']}/{len(group.rows)}",
            f"CPU {percent(cpu['value'])} · sampled {cpu['measured']}/{len(group.rows)}",
            "Summed RSS can include shared pages. CPU uses one logical CPU as 100%.",
        ]
        if mode == "project":
            description.append(
                "Local marker attribution · inferred"
                if group.project_attributed
                else "Project attribution unresolved"
            )
        if value.private and show_private:
            unique = group.totals["uss_bytes"]
            private = group.totals["private_bytes"]
            description.append(
                f"USS {memory(unique['value'])} · private {memory(private['value'])} · bounded opt-in"
            )
        for sample in group.rows[:30]:
            role = developer.roles.get(sample.identity) if developer else None
            stamp = _moment(sample.info.created)
            description.extend(
                (
                    f"{sample.info.name or 'Unknown process'} / PID {sample.info.pid} / {stamp}",
                    f"  {memory(sample.info.rss)} RSS · CPU {percent(sample.cpu_percent)}"
                    + (
                        f" · {role.category} ({role.confidence})"
                        if role
                        else " · role unknown"
                    ),
                )
            )
        if len(group.rows) > 30:
            description.append(f"{len(group.rows) - 30} more instances in the group.")
        result.append(
            Entry(
                key,
                (
                    group.label,
                    str(len(group.rows)),
                    memory(rss["value"]),
                    percent(cpu["value"]),
                    f"{rss['measured']}/{len(group.rows)}",
                ),
                "\n".join(description),
                rss["value"],
                group,
            )
        )
    return result


def docker_rows(source, stats, mode):
    if source.value is None:
        return []
    value = source.value
    if mode == "compose":
        groups = {}
        for row in value.capture.records:
            groups.setdefault(row.project, []).append(row)
        result = []
        for project, rows in groups.items():
            label = project or "Unknown project"
            running = sum(row.state == "running" for row in rows)
            restarting = sum(row.state == "restarting" for row in rows)
            published = sum(len(row.mappings) for row in rows)
            details = "\n".join(
                f"{row.service or 'No service'} · {row.name} · {row.state}"
                for row in rows[:30]
            )
            qualifier = (
                "Compose label association" if project else "Project label unavailable"
            )
            result.append(
                Entry(
                    ("compose", project),
                    (
                        label,
                        str(len(rows)),
                        str(running),
                        str(restarting),
                        str(published),
                    ),
                    f"{label}\n{qualifier}\n{details}",
                    len(rows),
                )
            )
        return result
    result = []
    for row in value.capture.records:
        detail = row.detail
        health = detail.health if detail and detail.health else "—"
        restarts = (
            str(detail.restarts) if detail and detail.restarts is not None else "—"
        )
        ports = ", ".join(
            f"{binding.host_port}/{binding.protocol}" for binding in row.mappings[:12]
        )
        text = [
            row.name,
            f"{row.state} · health {health} · restarts {restarts}",
            f"Compose {row.project or 'unknown'} / {row.service or 'unknown'}",
            f"Created {_moment(row.created)}",
            f"Started {_moment(detail.started if detail else None)}",
            f"Published {ports or 'none reported'}",
            "Preview overlap candidate · low confidence"
            if row.identifier in value.overlaps
            else "Container evidence",
            "r Refresh details · m Sample this running container",
        ]
        sampled = stats.value
        if (
            sampled
            and sampled.identity == row.identifier
            and row.state == "running"
            and (
                (detail is not None and sampled.started == detail.started)
                or (
                    detail is None
                    and sampled.listing_observed == source.observation.observed
                )
            )
        ):
            fields = sampled.values
            text.extend(
                (
                    f"Stats {stats.describe(FRESHNESS['container-stats'])}",
                    f"CPU {percent(fields['cpu_percent'])} · memory {memory(fields['memory_bytes'])} / {memory(fields['memory_limit_bytes'])}",
                    f"Network RX/TX {memory(fields['network_received_bytes'])} / {memory(fields['network_sent_bytes'])}",
                    f"Block read/write {memory(fields['block_read_bytes'])} / {memory(fields['block_written_bytes'])}",
                )
            )
        result.append(
            Entry(
                row.identifier,
                (
                    row.name,
                    row.state,
                    health,
                    row.project or "—",
                    str(len(row.mappings)),
                    restarts,
                ),
                "\n".join(text),
                len(row.mappings),
                row,
            )
        )
    return result


def storage_rows(host, engine, desktop):
    result = []
    if host.value:
        section = host.value.sections.get("filesystems")
        for volume in (section.data or {}).get("volumes", ()) if section else ():
            values = volume.data
            use = values.get("used_percent")
            result.append(
                Entry(
                    ("volume", volume.identity),
                    (
                        "Local filesystem",
                        memory(values.get("used_bytes")),
                        memory(values.get("available_bytes")),
                        percent(use),
                        "—",
                    ),
                    f"Local filesystem\nCapacity {memory(values.get('total_bytes'))}"
                    f"\nAvailable {memory(values.get('available_bytes'))}\nUtilization {percent(use)}",
                    use,
                )
            )
    if engine.value:
        for name, item in engine.value.items():
            if item is None:
                continue
            reported = item.get("reported_bytes")
            reclaimable = item.get("reclaimable_bytes")
            label = name.replace("_", " ").capitalize()
            result.append(
                Entry(
                    ("docker", name),
                    (
                        f"Docker {label.lower()}",
                        memory(reported),
                        "—",
                        "—",
                        memory(reclaimable),
                    ),
                    f"Docker {label.lower()}\nDaemon reported {memory(reported)}"
                    f"\nReported reclaimable {memory(reclaimable)}"
                    f"\nObjects {item.get('count') if item.get('count') is not None else '—'}"
                    "\nCategories can overlap. Reclaimable is a daemon estimate.",
                    reported,
                )
            )
    if desktop.value:
        value = desktop.value
        volume = value.get("host_filesystem") or {}
        size = value.get("logical_file_bytes")
        result.append(
            Entry(
                ("desktop", 0),
                ("Default WSL virtual disk", memory(size), "—", "—", "—"),
                f"Logical file length {memory(size)}"
                f"\nWindows-reported allocation {memory(value.get('reported_allocated_bytes'))}"
                f"\nHost filesystem available {memory(volume.get('available_bytes'))}"
                "\nActive disk attribution unknown.",
                size,
            )
        )
    return result


def finding_rows(source, category, severity):
    if source.value is None:
        return []
    _, capture, findings = source.value
    result = []
    for finding in findings:
        rule = finding.rule
        if (category and rule.category != category) or (
            severity and rule.severity != severity
        ):
            continue
        evidence = []
        notes = []
        for item in finding.evidence:
            evidence.append(
                f"{item.source} · {item.coverage} · {item.observed_at or 'time unavailable'}"
            )
            evidence.extend(
                f"  {key.replace('_', ' ')}  {literal(str(value))}"
                for key, value in item.observations.items()
            )
            notes.extend(capture.sources[item.source].limitations)
        description = "\n".join(
            (
                rule.title,
                f"{finding.rule_id} · {rule.severity} · {rule.confidence} confidence",
                rule.explanation,
                *evidence,
                "Resources " + ", ".join(finding.resources),
                *dict.fromkeys((*rule.limitations, *notes)),
                f"Investigate with {rule.action}",
            )
        )
        result.append(
            Entry(
                finding.identity,
                (rule.title, rule.severity, rule.confidence, rule.category),
                description,
                1 if rule.severity == "warning" else 0,
            )
        )
    return result


def history_rows(source):
    if source.value is None:
        return []
    result = []
    for row in source.value.rows:
        name = row.get("name") or "Unresolved"
        binding = f"{row['port']}/{row['protocol']}"
        first = _moment(row.get("first"))
        last = _moment(row.get("last"))
        samples = row.get("samples")
        key = tuple(
            row.get(field)
            for field in (
                "protocol",
                "family",
                "address",
                "port",
                "pid",
                "created",
                "unresolved_session",
            )
        )
        result.append(
            Entry(
                key,
                (name, binding, str(samples), last[11:19]),
                f"{name} · {binding} · historical\nFirst observed {first}\nLast observed {last}"
                f"\nSamples {samples} · recorded activity hits {row.get('hits') or 0}"
                f"\nOwnership signals {row.get('owner_statuses') or 'unavailable'}"
                "\nUse Changes to compare exact snapshot identities.",
                samples,
            )
        )
    return result
