"""Render compact observations and process details for a terminal."""

import sys
import unicodedata
from datetime import UTC, datetime

from rich.console import Console
from rich.table import Table
from rich.text import Text

from portsweep.inventory import Endpoint, Inventory, Scope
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
    console: Console, endpoints: list[Endpoint], observed: float, order: str
) -> None:
    wide = console.width >= 93
    show_memory = wide or order == "memory"
    show_uptime = wide or order == "uptime"
    table = Table(box=None, padding=(0, 1), pad_edge=False, header_style=ACCENT)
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
        values = [row.protocol.upper(), literal(row.address) if wide else _address(row)]
        if wide:
            values.append(str(row.port))
        values.extend(
            (
                str(row.pid) if row.pid is not None else UNKNOWN,
                literal(process.name) if process and process.name else UNKNOWN,
            )
        )
        if show_memory:
            values.append(memory(process.rss if process else None))
        if show_uptime:
            values.append(uptime(process.uptime(observed) if process else None))
        values.append(str(row.scope))
        table.add_row(*(Text(value) for value in values))
    console.print(table)


def scan(
    console: Console, endpoints: list[Endpoint], inventory: Inventory, order: str
) -> None:
    console.print("PortSweep / Local inventory", style=ACCENT)
    if endpoints and console.width >= 62:
        _table(console, endpoints, inventory.observed, order)
    elif endpoints:
        for row in endpoints:
            console.print(Text(f"{row.protocol.upper()}  {_address(row)}"))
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
            console.print(Text(detail))
    else:
        console.print("No visible endpoints match.")

    tcp = sum(row.protocol == "tcp" for row in endpoints)
    processes = {
        (row.process.pid, row.process.created): row.process
        for row in endpoints
        if row.process
    }
    resolved = sum(row.process is not None for row in endpoints)
    known = [process.rss for process in processes.values() if process.rss is not None]
    non_loopback = sum(
        row.scope in (Scope.WILDCARD, Scope.SPECIFIC) for row in endpoints
    )
    wildcard = sum(row.scope == Scope.WILDCARD for row in endpoints)
    unknown = sum(row.scope == Scope.UNKNOWN for row in endpoints)
    console.print()
    console.print(
        f"TCP listeners: {tcp}  UDP bindings: {len(endpoints) - tcp}  "
        f"Associated processes: {len(processes)}"
    )
    console.print(
        f"Non-loopback: {non_loopback}  Wildcard: {wildcard}  Unknown scope: {unknown}  "
        f"Unresolved owners: {len(endpoints) - resolved}"
    )
    total = memory(sum(known)) if known or not processes else "unavailable"
    console.print(
        f"Known associated process RSS: {total} ({len(known)}/{len(processes)} processes)."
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
