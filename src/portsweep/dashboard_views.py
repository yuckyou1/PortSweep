"""Terminal projections for the resource workspace."""

import os
from dataclasses import dataclass
from pathlib import Path

from rich.console import Group
from rich.table import Table
from rich.text import Text

from portsweep.diagnose_model import Thresholds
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
    ("0", OVERVIEW, "Overview", "Overview"),
    ("1", NETWORK, "Network", "Net"),
    ("2", PROJECTS, "Projects", "Proj"),
    ("3", DOCKER, "Docker", "Docker"),
    ("4", CHANGES, "Changes", "Changes"),
    ("5", STORAGE, "Storage", "Disk"),
    ("6", PROCESSES, "Processes", "Procs"),
    ("7", DIAGNOSTICS, "Diagnostics", "Diag"),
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


@dataclass(frozen=True, slots=True)
class _UtilizationBar:
    used: float
    color: str

    def __rich_console__(self, console, options):
        width = options.max_width
        level = min(width, max(0, round(self.used / 100 * width)))
        yield Text.assemble(
            ("━" * level, self.color),
            ("─" * (width - level), "dim"),
            no_wrap=True,
        )


def sparkline(samples, width):
    blocks = "▁▂▃▄▅▆▇█"
    values = tuple(samples)[-width:]
    return "".join(blocks[min(7, max(0, round(value * 7 / 100)))] for value in values)


def _metric(title, used, status, detail, width, accent, warning, alert, samples=None):
    color = warning if alert else accent
    reading = Text(title, style="bold")
    reading.append("\n")
    value = percent(used)
    reading.append(value, style=f"bold {color}".strip())
    caption = Text("  " + status, style="dim")
    caption.truncate(width - len(value), overflow="ellipsis")
    reading.append_text(caption)
    bar = Text("—", style="dim") if used is None else _UtilizationBar(used, color)
    rows = [reading, bar, Text(detail, style="dim")]
    if samples is not None:
        recent = Text("Recent ", style="dim")
        if len(samples) < 2:
            recent.append(
                "waiting for samples" if width >= 26 else "waiting", style="dim"
            )
        else:
            recent.append(sparkline(samples, max(2, width - 7)), style=accent)
        rows.append(recent)
    return Group(*rows)


def _grid(items, columns):
    grid = Table.grid(expand=True, padding=(0, 1), collapse_padding=False)
    for _ in range(columns):
        grid.add_column(ratio=1)
    for start in range(0, len(items), columns):
        grid.add_row(*items[start : start + columns])
    return grid


def _findings(source, limit, warning):
    title = Text("Diagnostics", style="bold")
    title.append(f"  {source.describe(FRESHNESS['diagnostics'])}", style="dim")
    if source.value is None:
        return [
            title,
            Text("7 Diagnostics   r Quick check   d Deep check", style="dim"),
        ]
    mode, _, findings = source.value
    alerts = [row for row in findings if row.rule.severity == "warning"]
    severity = f"{len(alerts)} warning{'s' if len(alerts) != 1 else ''}"
    title = Text.assemble(
        ("Diagnostics  ", "bold"),
        (severity, f"bold {warning}".strip() if alerts else ""),
        (f" · {len(findings)} findings · {mode.title()}", "dim"),
    )
    rows = [title]
    if not source.fresh(FRESHNESS["diagnostics"]):
        rows.append(Text(source.describe(FRESHNESS["diagnostics"]), style="dim"))
    if not findings:
        return [
            *rows,
            Text("No findings in the retained diagnostic coverage.", style="dim"),
        ]
    ordered = alerts + [row for row in findings if row.rule.severity != "warning"]
    for finding in ordered[:limit]:
        is_warning = finding.rule.severity == "warning"
        rows.append(
            Text.assemble(
                (
                    "WARN" if is_warning else "INFO",
                    f"bold {warning}".strip() if is_warning else "bold",
                ),
                "  ",
                (literal(finding.rule.title), "bold" if is_warning else ""),
            )
        )
    if len(ordered) > limit:
        rows.append(Text(f"7 Diagnostics   {len(ordered) - limit} more", style="dim"))
    return rows


def _activity(title, detail, status):
    return Text.assemble((title + "\n", "bold"), detail, ("\n" + status, "dim"))


def shortcut_line(width, common, contextual, accent):
    def entries(actions, available):
        line = Text(no_wrap=True, overflow="crop")
        for key, label in actions:
            gap = "  " if line else ""
            if line.cell_len + len(gap + key + label) + 1 <= available:
                line.append(gap)
                line.append(key, style=f"bold {accent}".strip())
                line.append(" " + label)
        return line

    right = entries(common, width)
    left = entries(contextual, width - right.cell_len - 2)
    left.append(" " * max(0, width - left.cell_len - right.cell_len))
    left.append_text(right)
    return left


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
    warning = "" if app.no_color else app.current_theme.warning
    fresh = host_source.fresh(FRESHNESS["host"])
    thresholds = Thresholds()
    width = app.size.width - 5
    columns = 3 if width >= 51 else 1
    metric_width = max(10, (width - 2 * (columns - 1)) // columns)
    findings_limit = min(5, max(1, (app.size.height - 16) // 4))

    def host_label(section, alert, warning_label):
        if host and not fresh:
            return "Refreshing" if host_source.state == "refreshing" else "Stale"
        if not host:
            return host_source.describe(FRESHNESS["host"])
        return warning_label if alert else _scope_status(section)

    def capacity_detail(available, total):
        if available is None:
            return "Available unknown"
        if metric_width < 22:
            return f"Avail {memory(available)}"
        detail = f"{memory(available)} available"
        if total is not None and metric_width >= 38:
            detail += f" / {memory(total)} total"
        return detail

    cpu_alert = (
        fresh and cpu_value is not None and cpu_value >= thresholds.cpu_used_percent
    )
    available = physical.get("available_bytes")
    total = physical.get("total_bytes")
    memory_alert = (
        fresh
        and available is not None
        and total
        and (100 * available <= thresholds.memory_available_percent * total)
    )
    disk_alert = (
        fresh and disk_usage is not None and disk_usage >= thresholds.disk_used_percent
    )
    seconds = (cpu.data or {}).get("sample_seconds") if cpu else None
    metrics = (
        _metric(
            "CPU",
            cpu_value,
            host_label(cpu, cpu_alert, "High sample"),
            "Host utilization" if seconds is None else f"{seconds:g}s host sample",
            metric_width,
            accent,
            warning,
            cpu_alert,
            app.samples["cpu"],
        ),
        _metric(
            "MEMORY",
            mem_usage,
            host_label(
                memory_section,
                memory_alert,
                "Low avail" if metric_width < 21 else "Low available",
            ),
            capacity_detail(available, total),
            metric_width,
            accent,
            warning,
            memory_alert,
            app.samples["memory"],
        ),
        _metric(
            "FILESYSTEM",
            disk_usage,
            host_label(fs, disk_alert, "Near capacity"),
            capacity_detail(disk.get("available_bytes"), disk.get("total_bytes")),
            metric_width,
            accent,
            warning,
            disk_alert,
        ),
    )
    summary = app.summary
    lifecycle = app.sources["lifecycle"]
    developer = app.sources["developer"]
    dev = developer.value
    counts = lifecycle.value.counts if lifecycle.value else {}
    activity = (
        _activity(
            "Network",
            f"{summary.observed} bindings · {summary.verified} verified"
            if summary
            else "Waiting for inventory",
            f"{summary.unresolved} unresolved · {app.network_state()}"
            if summary and summary.unresolved
            else app.network_state(),
        ),
        _activity(
            "Development",
            f"{len({key for key, _ in dev.matches})} listener owners"
            if dev
            else "Network  f Filter",
            developer.describe(FRESHNESS["developer"]),
        ),
        _activity(
            "Docker",
            f"{sum(counts.values())} containers · {counts.get('running', 0)} running"
            if lifecycle.value
            else "Local daemon inventory",
            (
                f"{counts['restarting']} restarting · "
                if counts.get("restarting")
                else ""
            )
            + lifecycle.describe(FRESHNESS["lifecycle"]),
        ),
    )
    findings = _findings(app.sources["diagnostics"], findings_limit, warning)
    return Group(
        Text("Host resources", style="bold"),
        _grid(metrics, columns),
        Text(""),
        *findings,
        Text(""),
        _grid(activity, columns),
    )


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
