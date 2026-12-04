"""Render compact observations and process details for a terminal."""

import sys
import unicodedata
from collections import Counter
from datetime import UTC, datetime

from rich.console import Console
from rich.table import Table
from rich.text import Text

from portsweep.inventory import Endpoint, Inventory, Scope
from portsweep.inventory_view import ProcessGroup, ScanSummary, group_processes
from portsweep.services import identify_service

ACCENT = "bold cyan"
UNKNOWN = "-"


def interactive_terminal(console: Console) -> bool:
    return bool(
        sys.stdin
        and sys.stdin.isatty()
        and console.file.isatty()
        and not console.is_dumb_terminal
    )


def literal(value: str) -> str:
    """Make untrusted text safe to render, including bidi and terminal controls."""
    return "".join(
        ascii(char)[1:-1]
        if unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        else char
        for char in value
    )


def memory(value: int | None) -> str:
    if value is None:
        return UNKNOWN
    amount = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024
    raise AssertionError("unreachable memory unit")


def uptime(seconds: float | None) -> str:
    if seconds is None:
        return UNKNOWN
    remaining = int(seconds)
    parts = []
    for size, suffix in ((86400, "d"), (3600, "h"), (60, "m"), (1, "s")):
        value, remaining = divmod(remaining, size)
        if value or parts:
            parts.append(f"{value}{suffix}")
    return " ".join(parts[:2]) or "0s"


def _address(row: Endpoint) -> str:
    address = literal(row.address)
    return f"[{address}]:{row.port}" if ":" in address else f"{address}:{row.port}"


def _notes(console: Console, inventory: Inventory) -> None:
    console.print(f"Socket visibility: {inventory.coverage.lower()}.")
    for note in inventory.notes:
        console.print(note)


def _table(
    console: Console,
    endpoints: list[Endpoint],
    observed: float,
    order: str,
    *,
    compact: bool,
) -> None:
    wide = not compact and console.width >= 93
    show_memory = wide or order == "memory"
    show_uptime = wide or order == "uptime"
    table = Table(box=None, padding=(0, 1), pad_edge=False, header_style=ACCENT)
    if not compact:
        table.add_column("Proto", no_wrap=True)
    table.add_column("Local address" if wide else "Local endpoint", overflow="fold")
    if wide:
        table.add_column("Port", justify="right", no_wrap=True)
    table.add_column("PID", justify="right", no_wrap=True)
    table.add_column("Process", overflow="fold")
    if show_memory:
        table.add_column("RSS", justify="right", no_wrap=True)
    if show_uptime:
        table.add_column("Uptime", justify="right", no_wrap=True)
    table.add_column("Binding", overflow="fold")
    for row in endpoints:
        process = row.process
        name = UNKNOWN
        if process and process.name:
            name = literal(process.name)
        elif compact and process is None:
            name = str(row.owner.status)
        values = (
            [_binding(row)]
            if compact
            else [row.protocol.upper(), literal(row.address) if wide else _address(row)]
        )
        if wide:
            values.append(str(row.port))
        values.extend(
            (
                str(row.pid) if row.pid is not None else UNKNOWN,
                name,
            )
        )
        if show_memory:
            values.append(memory(process.rss if process else None))
        if show_uptime:
            values.append(uptime(process.uptime(observed) if process else None))
        values.append(str(row.scope))
        table.add_row(*(Text(value) for value in values))
    console.print(table)


def _group_ports(protocol: str, endpoints: tuple[Endpoint, ...]) -> str:
    ports = sorted({row.port for row in endpoints if row.protocol == protocol})
    if not ports:
        return ""
    preview = ", ".join(map(str, ports[:4]))
    tail = f" +{len(ports) - 4} more ports" if len(ports) > 4 else ""
    return f"{protocol.upper()} {preview}{tail}"


def _binding(row: Endpoint) -> str:
    return f"{row.protocol.upper()} {_address(row)}"


def _process_group(
    console: Console, group: ProcessGroup, observed: float, *, compact: bool
) -> bool:
    process = group.process
    rows = group.endpoints
    if process is None:
        row = rows[0]
        pid = f" / observed PID {row.pid}" if row.pid is not None else ""
        console.print(Text(f"{_binding(row)} / {row.scope} / {row.owner.status}{pid}"))
        return False

    name = literal(process.name) if process.name else "Name unavailable"
    stats = f"RSS {memory(process.rss)} / Uptime {uptime(process.uptime(observed))}"
    console.print(
        Text(
            f"{name} / PID {process.pid} / {len(rows)} endpoints / {stats}",
            style=ACCENT,
        )
    )
    scopes = Counter(row.scope for row in rows)
    scope_text = ", ".join(
        f"{scope} {scopes[scope]}" for scope in Scope if scopes[scope]
    )
    ports = " / ".join(
        value for proto in ("tcp", "udp") if (value := _group_ports(proto, rows))
    )
    console.print(Text(f"  Ports: {ports} / Scope: {scope_text}"))
    labels = sorted({hint.label for row in rows if (hint := identify_service(row))})
    if labels:
        console.print(Text(f"  Service hints: {', '.join(labels)}"))
    limit = 1 if compact else 3
    preview = ", ".join(_binding(row) for row in rows[:limit])
    hidden = len(rows) - limit
    suffix = f", +{hidden} more" if hidden > 0 else ""
    console.print(Text(f"  Bindings: {preview}{suffix}"))
    return hidden > 0


def scan(
    console: Console,
    endpoints: list[Endpoint],
    inventory: Inventory,
    order: str,
    *,
    compact: bool = False,
    grouped: bool = False,
) -> None:
    console.print("PortSweep / Local inventory", style=ACCENT)
    if not endpoints:
        console.print("No visible endpoints match.")
    elif grouped:
        groups = group_processes(endpoints)
        if order == "endpoints":
            groups.sort(key=lambda group: len(group.endpoints), reverse=True)
        has_hidden = False
        for group in groups:
            has_hidden |= _process_group(
                console, group, inventory.observed, compact=compact
            )
        if has_hidden:
            console.print(
                "Expand a group in a fresh endpoint view with portsweep scan --pid PID."
            )
    elif console.width >= 62:
        _table(console, endpoints, inventory.observed, order, compact=compact)
    else:
        for row in endpoints:
            process = (
                literal(row.process.name)
                if row.process and row.process.name
                else UNKNOWN
            )
            pid = str(row.pid) if row.pid is not None else UNKNOWN
            detail = f"  {row.scope} / PID {pid} / {process}"
            if order == "memory":
                detail += f" / RSS {memory(row.process.rss if row.process else None)}"
            elif order == "uptime":
                value = row.process.uptime(inventory.observed) if row.process else None
                detail += f" / Uptime {uptime(value)}"
            if compact:
                if row.process is None:
                    detail += f" / {row.owner.status}"
                console.print(Text(f"{_binding(row)} / {detail.strip()}"))
            else:
                console.print(Text(f"{row.protocol.upper()}  {_address(row)}"))
                console.print(Text(detail))

    summary = ScanSummary.from_endpoints(inventory, endpoints)
    scopes = summary.scopes
    non_loopback = scopes[Scope.WILDCARD] + scopes[Scope.SPECIFIC]
    console.print()
    console.print(
        f"Observed endpoints: {summary.observed}  Matching endpoints: {summary.matching}"
    )
    console.print(
        f"TCP listeners: {summary.tcp}  UDP bindings: {summary.matching - summary.tcp}  "
        f"Associated processes: {summary.verified} (verified)"
    )
    coverage_line = (
        f"Non-loopback: {non_loopback}  Wildcard: {scopes[Scope.WILDCARD]}  "
        f"Unknown scope: {scopes[Scope.UNKNOWN]}"
    )
    join = "\n" if console.width < 62 else "  "
    console.print(f"{coverage_line}{join}Unresolved owners: {summary.unresolved}")
    console.print(
        f"Loopback: {scopes[Scope.LOOPBACK]}  Specific interface: {scopes[Scope.SPECIFIC]}"
    )
    total = memory(summary.rss) if summary.rss is not None else "unavailable"
    console.print(
        f"Known associated process RSS: {total} ({summary.rss_known}/{summary.verified} processes)."
    )
    if endpoints:
        console.print("RSS covers whole processes and can include shared pages.")
        console.print(
            "Binding scope describes local addresses. External reachability is unverified."
        )
    _notes(console, inventory)


def inspect(
    console: Console, port: int, protocol: str | None, inventory: Inventory
) -> None:
    title = f"{port}/{protocol}" if protocol else str(port)
    console.print(f"PortSweep / Port {title}", style=ACCENT)
    if not inventory.endpoints:
        console.print("No visible endpoints match.")
    for row in inventory.endpoints:
        console.print()
        console.print(Text(f"{row.protocol.upper()}  {_address(row)}", style=ACCENT))
        console.print(f"Binding: {row.scope}")
        console.print(f"PID: {row.pid if row.pid is not None else 'unavailable'}")
        console.print(f"Process association: {row.owner.status}")
        process = row.process
        if process is None:
            console.print("Process metadata is unavailable for this endpoint.")
        else:
            created = datetime.fromtimestamp(process.created, UTC).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
            for label, value in (
                ("Process", process.name),
                ("Executable", process.executable),
                ("Owner", process.username),
                ("Created", created),
                ("Uptime", uptime(process.uptime(inventory.observed))),
                (
                    "Process RSS",
                    memory(process.rss) if process.rss is not None else None,
                ),
            ):
                console.print(
                    Text(
                        f"{label}: {literal(value) if value is not None else 'unavailable'}"
                    )
                )
        hint = identify_service(row)
        if hint:
            console.print(
                Text(f"Service hint: {hint.label} ({literal(hint.evidence)})")
            )
        if row.scope == Scope.LOOPBACK:
            console.print("Observation: this endpoint binds to a loopback address.")
        elif row.scope == Scope.WILDCARD:
            console.print(
                "Observation: wildcard bind for this address family; reachability is unverified."
            )
        elif row.scope == Scope.SPECIFIC:
            console.print(
                "Observation: specific local address; external reachability is unverified."
            )
        else:
            console.print("Observation: local binding scope could not be classified.")
        if row.protocol == "udp":
            console.print("UDP binding observed. Traffic was not measured.")
    _notes(console, inventory)
