"""Read and normalize the current local socket inventory."""

import ipaddress
import math
import socket
import sys
import time
from dataclasses import dataclass, field
from enum import StrEnum

import psutil


class Scope(StrEnum):
    LOOPBACK = "Loopback"
    WILDCARD = "Wildcard"
    SPECIFIC = "Specific interface"
    UNKNOWN = "Unknown"


class OwnerStatus(StrEnum):
    VERIFIED = "Verified"
    MISSING_PID = "PID unavailable"
    DENIED = "Access denied"
    GONE = "Process disappeared"
    CHANGED = "Process identity changed"
    UNAVAILABLE = "Process identity unavailable"


@dataclass(frozen=True, slots=True)
class ProcessInfo:
    pid: int
    created: float
    name: str | None
    executable: str | None
    username: str | None
    rss: int | None

    def uptime(self, observed: float) -> float:
        return max(0, observed - self.created)


@dataclass(frozen=True, slots=True)
class Owner:
    status: OwnerStatus
    process: ProcessInfo | None = None


@dataclass(frozen=True, slots=True)
class Endpoint:
    protocol: str
    family: int
    address: str
    port: int
    pid: int | None
    scope: Scope
    owner: Owner

    @property
    def process(self) -> ProcessInfo | None:
        return self.owner.process


@dataclass(frozen=True, slots=True)
class Inventory:
    endpoints: tuple[Endpoint, ...]
    observed: float
    coverage: str
    notes: tuple[str, ...] = ()
    activity: dict[Endpoint, int | None] = field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return self.coverage in ("Available", "Partial")


def classify_address(address: str, family: int) -> tuple[str, Scope]:
    """Return the canonical numeric address and its local bind scope."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address, Scope.UNKNOWN
    expected_version = 4 if family == socket.AF_INET else 6
    if ip.version != expected_version:
        return address, Scope.UNKNOWN
    effective = ip
    canonical = str(ip)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        effective = ip.ipv4_mapped
        mapped = int(effective)
        canonical = f"::ffff:{mapped >> 16:x}:{mapped & 0xFFFF:x}"
        if ip.scope_id:
            canonical += f"%{ip.scope_id}"
    if effective.is_unspecified:
        return canonical, Scope.WILDCARD
    if effective.is_loopback:
        return canonical, Scope.LOOPBACK
    return canonical, Scope.SPECIFIC


def mapped_dotted_alias(address: str) -> str | None:
    """Recognize records from builds whose ipaddress used dotted mapped IPv6."""
    if not address.startswith("::ffff:"):
        return None
    try:
        ip = ipaddress.IPv6Address(address)
    except ValueError:
        return None
    if ip.ipv4_mapped is None:
        return None
    zone = f"%{ip.scope_id}" if ip.scope_id else ""
    return f"::ffff:{ip.ipv4_mapped}{zone}"


def _read_field(read):
    try:
        return read()
    except (psutil.AccessDenied, NotImplementedError, OSError, RuntimeError):
        return None


def _native_field(process, field_name):
    # The public name() and exe() methods can fall back to cmdline().
    # The native backend exposes these metadata fields without that fallback.
    read = getattr(getattr(process, "_proc", None), field_name, None)
    return _read_field(read) if read is not None else None


def read_owner(
    pid: int,
    observed: float,
    *,
    details: bool = True,
    include_memory: bool = True,
    include_account: bool = True,
) -> Owner:
    """Read only allowed metadata and verify a fresh instance before attribution."""
    try:
        process = psutil.Process(pid)
        with process.oneshot():
            created = process.create_time()
            if not math.isfinite(created) or created <= 0:
                return Owner(OwnerStatus.UNAVAILABLE)
            if created > observed:
                return Owner(OwnerStatus.CHANGED)

            name = _native_field(process, "name")
            executable = _native_field(process, "exe") if details else None
            username = (
                _read_field(process.username) if details and include_account else None
            )
            memory = _read_field(process.memory_info) if include_memory else None

        # A second instance bypasses the first object's cached creation time.
        if psutil.Process(pid).create_time() != created:
            return Owner(OwnerStatus.CHANGED)
    except psutil.NoSuchProcess:
        return Owner(OwnerStatus.GONE)
    except (psutil.AccessDenied, PermissionError):
        return Owner(OwnerStatus.DENIED)
    except (NotImplementedError, OSError, RuntimeError):
        return Owner(OwnerStatus.UNAVAILABLE)

    info = ProcessInfo(
        pid,
        created,
        name or None,
        executable or None,
        username or None,
        None if memory is None else memory.rss,
    )
    return Owner(OwnerStatus.VERIFIED, info)


def collect(
    *,
    protocol: str | None = None,
    port: int | None = None,
    ports: frozenset[int] | None = None,
    probe: bool = False,
    observe_activity: bool = False,
    details: bool | None = None,
    include_account: bool = True,
    resolve_owners: bool = True,
    owner_reader=None,
) -> Inventory:
    """Enumerate once and resolve each selected PID once per invocation."""
    if details is None:
        details = not observe_activity
    observed = time.time()
    try:
        sockets = psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, PermissionError):
        explanation = (
            "The macOS psutil system-wide backend denied access for this account."
            if sys.platform == "darwin"
            else "The OS denied access to its socket table."
        )
        return Inventory((), observed, "Denied", (explanation,))
    except NotImplementedError:
        return Inventory(
            (), observed, "Unsupported", ("System-wide socket lookup unavailable.",)
        )
    except (psutil.Error, OSError, RuntimeError):
        return Inventory(
            (), observed, "Failed", ("The OS socket table could not be read.",)
        )

    notes = ()
    if sys.platform.startswith("linux"):
        notes = (
            "Linux may omit restricted sockets; coverage is limited to this network namespace.",
        )
    elif sys.platform != "win32":
        notes = ("Socket visibility on this platform is best effort.",)
    coverage = "Partial" if notes else "Available"
    if probe:
        return Inventory((), observed, coverage, notes)

    owners = {None: Owner(OwnerStatus.MISSING_PID)}
    endpoints = {}
    established = set()
    for row in sockets:
        if row.family not in (socket.AF_INET, socket.AF_INET6) or not row.laddr:
            continue
        if row.type == socket.SOCK_STREAM and row.status == psutil.CONN_LISTEN:
            transport = "tcp"
        elif (
            observe_activity
            and protocol != "udp"
            and row.type == socket.SOCK_STREAM
            and row.status == psutil.CONN_ESTABLISHED
        ):
            address, local_port = row.laddr
            if (port is None or port == local_port) and (
                ports is None or local_port in ports
            ):
                address, scope = classify_address(address, row.family)
                if scope != Scope.UNKNOWN:
                    # The peer tuple only distinguishes rows inside this collection.
                    established.add(
                        (row.family, address, local_port, row.pid, row.raddr)
                    )
            continue
        elif row.type == socket.SOCK_DGRAM:
            transport = "udp"
        else:
            continue
        address, local_port = row.laddr
        if not 1 <= local_port <= 65535:
            continue
        if (
            (protocol and transport != protocol)
            or (port and local_port != port)
            or (ports is not None and local_port not in ports)
        ):
            continue
        address, scope = classify_address(address, row.family)
        pid = row.pid if row.pid is not None and row.pid > 0 else None
        key = (transport, row.family, address, local_port, pid)
        if key in endpoints:
            continue
        if pid not in owners:
            if not resolve_owners:
                owners[pid] = Owner(OwnerStatus.UNAVAILABLE)
            elif owner_reader is not None:
                owners[pid] = owner_reader(pid, observed)
            elif details and not include_account:
                owners[pid] = read_owner(pid, observed, include_account=False)
            elif details:
                owners[pid] = read_owner(pid, observed)
            else:
                owners[pid] = read_owner(pid, observed, details=False)
        endpoints[key] = Endpoint(
            transport, row.family, address, local_port, pid, scope, owners[pid]
        )

    rows = tuple(sort_endpoints(endpoints.values()))
    activity = _attribute(rows, established, coverage) if observe_activity else {}
    return Inventory(rows, observed, coverage, notes, activity)


def _matches(row: Endpoint, address: str) -> bool:
    if row.scope != Scope.WILDCARD:
        return row.address == address
    if row.address.startswith("::ffff:") and not address.startswith("::ffff:"):
        return False
    _, _, zone = row.address.partition("%")
    return not zone or address.endswith(f"%{zone}")


def _attribute(rows, established, coverage: str) -> dict[Endpoint, int | None]:
    """Classify snapshot evidence, retaining ambiguity and partial coverage."""
    listeners = {}
    activity = {}
    for row in rows:
        if row.protocol == "tcp":
            listeners.setdefault((row.family, row.port), []).append(row)
            activity[row] = (
                0
                if coverage == "Available"
                and row.process
                and row.scope != Scope.UNKNOWN
                else None
            )

    hits = {}
    uncertain = set()
    for family, address, port, pid, peer in established:
        bound = [
            row for row in listeners.get((family, port), ()) if _matches(row, address)
        ]
        same_pid = [row for row in bound if row.pid == pid]
        unknown_pid = any(row.pid is None for row in bound)
        if (
            peer
            and pid is not None
            and len(same_pid) == 1
            and not unknown_pid
            and same_pid[0].process is not None
        ):
            row = same_pid[0]
            hits[row] = hits.get(row, 0) + 1
        else:
            uncertain.update(same_pid if same_pid and not unknown_pid else bound)
        # Some dual-stack sockets can surface in the other address family.
        # Cross-family evidence can invalidate a negative, never create a match.
        if family == socket.AF_INET or address.startswith("::ffff:"):
            other_family = (
                socket.AF_INET6 if family == socket.AF_INET else socket.AF_INET
            )
            uncertain.update(
                row
                for row in listeners.get((other_family, port), ())
                if row.scope == Scope.WILDCARD
                and (row.pid is None or pid is None or row.pid == pid)
            )
    for row in uncertain:
        activity[row] = None
    activity.update(hits)
    return activity


def sort_endpoints(endpoints, order="port") -> list[Endpoint]:
    def sort_key(endpoint: Endpoint):
        base = (
            endpoint.port,
            endpoint.protocol,
            endpoint.family,
            endpoint.address,
            endpoint.pid or 0,
        )
        if order == "port":
            return base
        process = endpoint.process
        if order == "name":
            name = process.name.casefold() if process and process.name else None
            return (name is None, name or "", *base)
        if order == "pid":
            return (endpoint.pid is None, endpoint.pid or 0, *base)
        metric = None
        if process:
            metric = process.rss if order == "memory" else -process.created
        # Larger memory or longer uptime first, with unknown values at the end.
        return (metric is None, -(metric or 0), *base)

    return sorted(endpoints, key=sort_key)
