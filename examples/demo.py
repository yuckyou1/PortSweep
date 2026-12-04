"""Show synthetic PortSweep inventory without reading or changing the host."""

import socket
from datetime import UTC, datetime

from rich.console import Console

from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    Scope,
)
from portsweep.output import scan


def main():
    observed = datetime(2026, 12, 4, 10, tzinfo=UTC).timestamp()
    demo = ProcessInfo(4204, observed - 3600, "dev-server", None, None, 32 * 1024**2)
    owner = Owner(OwnerStatus.VERIFIED, demo)
    endpoints = (
        Endpoint(
            "tcp", socket.AF_INET, "127.0.0.1", 5432, demo.pid, Scope.LOOPBACK, owner
        ),
        Endpoint(
            "udp",
            socket.AF_INET6,
            "::",
            5353,
            None,
            Scope.WILDCARD,
            Owner(OwnerStatus.MISSING_PID),
        ),
    )
    snapshot = Inventory(endpoints, observed, "Available")
    console = Console(color_system=None, markup=False, highlight=False)
    console.print("Synthetic fixture")
    scan(console, list(endpoints), snapshot, "port")


if __name__ == "__main__":
    main()
