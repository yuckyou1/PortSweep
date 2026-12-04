"""Check local capabilities without modifying the host or creating files."""

import os
import platform
from pathlib import Path

import psutil
from rich.console import Console
from rich.text import Text

from portsweep.inventory import collect, read_owner
from portsweep.output import ACCENT, literal
from portsweep.paths import state_directory as _state_directory


def _directory_status(directory: Path) -> str:
    try:
        candidate = directory
        while not candidate.exists() and candidate != candidate.parent:
            candidate = candidate.parent
        if not candidate.is_dir():
            return "path blocked by a non-directory"
        if not os.access(candidate, os.W_OK | os.X_OK):
            return "directory access check failed"
    except OSError:
        return "directory access could not be assessed"
    if candidate == directory:
        return "directory exists and the access check passed"
    return "directory absent; existing parent passed the access check"


def show(console: Console, installed_version: str) -> None:
    console.print("PortSweep / Platform diagnostics", style=ACCENT)
    console.print(
        Text(
            f"Operating system: {literal(f'{platform.system()} {platform.release()}')}"
        )
    )
    console.print(f"Python: {platform.python_version()}")
    console.print(f"PortSweep: {installed_version}")
    console.print(f"psutil: {psutil.__version__}")

    inventory = collect(probe=True)
    console.print(
        f"Socket collection: {inventory.coverage} (psutil system-wide IPv4/IPv6 table)"
    )
    console.print(
        "Socket types: TCP listeners and UDP bindings; availability depends on OS visibility."
    )
    for note in inventory.notes:
        console.print(note)
    owner = read_owner(os.getpid(), inventory.observed)
    console.print(f"Process metadata (current process): {owner.status}")
    if (process := owner.process) is not None:
        fields = (
            ("creation time and uptime", process.created),
            ("name", process.name),
            ("executable", process.executable),
            ("account", process.username),
            ("RSS", process.rss),
        )
        console.print(
            "Available fields: "
            + ", ".join(name for name, value in fields if value is not None)
        )
        missing = [name for name, value in fields if value is None]
        if missing:
            console.print("Unavailable fields: " + ", ".join(missing))
    console.print(
        "Other processes may be protected, hidden by permissions, or exit during collection."
    )

    console.print()
    console.print("Configuration: built-in defaults.")
    try:
        import sqlite3
    except ImportError:
        console.print("History storage: Python SQLite support is unavailable.")
    else:
        console.print(f"History storage: SQLite {sqlite3.sqlite_version} available.")
    try:
        directory = _state_directory()
    except RuntimeError:
        console.print(
            "History database path unavailable: the user home directory could not be resolved."
        )
    else:
        console.print(
            Text(f"History database: {literal(str(directory / 'history.sqlite3'))}")
        )
        console.print(
            f"Path check: {_directory_status(directory)}. Write access was not tested."
        )
    console.print("Recording requires watch --record.")
