"""Versioned local socket observations, independent of CLI and SQLite."""

import ipaddress
import re
import socket
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from uuid import uuid4

from portsweep import inventory, snapshot_identity
from portsweep.inventory import OwnerStatus, Scope
from portsweep.output import literal

VERSION = 1
FULL_SCOPE = "ipv4-ipv6-tcp-listen-udp-bind"
MAX_ROWS = 5000
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", re.ASCII)
PLATFORMS = ("win32", "linux", "darwin", "other")
LIMITATIONS = (
    "Linux may omit restricted sockets; coverage is limited to this network namespace.",
    "Socket visibility on this platform is best effort.",
    "At least one IPv6 link-local binding lacks an interface zone in the socket table.",
    "The wall clock shifted during capture.",
    "The operating-system boot identifier was unavailable.",
    "The Linux network or PID namespace could not be verified.",
    "The collection privilege tier was unavailable.",
)
_OMITTED = re.compile(
    r"Skipped [0-9]{1,4} binding rows without a usable exact address\."
)


def public_notes(notes):
    return tuple(
        note for note in notes if note in LIMITATIONS or _OMITTED.fullmatch(note)
    )


class CaptureError(Exception):
    """A collection failed before a usable snapshot could be constructed."""


def valid_name(value):
    return _NAME.fullmatch(value) is not None


@dataclass(frozen=True, order=True, slots=True)
class Key:
    port: int
    protocol: str
    family: int
    address: str

    @property
    def slot(self):
        return self.port, self.protocol


@dataclass(frozen=True, slots=True)
class Ownership:
    status: OwnerStatus
    pid: int | None = None
    started: int | None = None
    name: str | None = None

    @property
    def identity(self):
        return (self.pid, self.started) if self.started is not None else None


@dataclass(frozen=True, slots=True)
class Binding:
    key: Key
    scope: Scope
    owners: tuple[Ownership, ...]

    @property
    def fully_verified(self):
        return all(owner.identity is not None for owner in self.owners)

    @property
    def identities(self):
        return frozenset(
            owner.identity for owner in self.owners if owner.identity is not None
        )


@dataclass(frozen=True, slots=True)
class SnapshotSummary:
    id: str | None
    name: str | None
    started: float
    finished: float
    duration: float
    version: int
    platform: str
    scope: str
    coverage: str
    endpoint_count: int
    verified_count: int
    logical_bytes: int = 0


@dataclass(frozen=True, slots=True)
class Context:
    boot: str | None = None
    network: str | None = None
    processes: str | None = None
    access: int | None = None


@dataclass(frozen=True, slots=True)
class Snapshot:
    summary: SnapshotSummary
    context: Context
    notes: tuple[str, ...]
    bindings: tuple[Binding, ...]
    visibility_gaps: tuple[tuple[int, str], ...] | None = None


def owner_order(owner):
    return (owner.pid or 0, owner.started or 0, owner.status, owner.name or "")


def _capture_owner(pid, observed, identities):
    try:
        first = snapshot_identity.process_start(pid)
        if first is None:
            return inventory.Owner(OwnerStatus.UNAVAILABLE)
        owner = inventory.read_owner(pid, observed, details=False, include_memory=False)
        if owner.process is None:
            return owner
        if snapshot_identity.process_start(pid) != first:
            return inventory.Owner(OwnerStatus.CHANGED)
    except (FileNotFoundError, ProcessLookupError):
        return inventory.Owner(OwnerStatus.GONE)
    except PermissionError:
        return inventory.Owner(OwnerStatus.DENIED)
    except OSError as exc:
        status = {
            5: OwnerStatus.DENIED,
            87: OwnerStatus.GONE,
        }.get(getattr(exc, "winerror", None), OwnerStatus.UNAVAILABLE)
        return inventory.Owner(status)
    except (AttributeError, ValueError):
        return inventory.Owner(OwnerStatus.UNAVAILABLE)
    identities[pid] = first
    return owner


def _binding_rows(current, identities):
    grouped = defaultdict(list)
    omitted = 0
    missing_zone = False
    affected = set()
    for row in current.endpoints:
        if (
            row.scope == Scope.UNKNOWN
            or len(row.address) > 96
            or literal(row.address) != row.address
        ):
            omitted += 1
            affected.add((row.port, row.protocol))
            continue
        family = 4 if row.family == socket.AF_INET else 6
        if family == 6:
            address = ipaddress.IPv6Address(row.address)
            if address.is_link_local and address.scope_id is None:
                missing_zone = True
                affected.add((row.port, row.protocol))
                continue
        key = Key(row.port, row.protocol, family, row.address)
        start = identities.get(row.pid)
        if start is not None and row.process is not None:
            name = row.process.name
            if name:
                name = literal(re.split(r"[\\/]", name)[-1][:96])[:96] or None
            owner = Ownership(OwnerStatus.VERIFIED, row.pid, start, name)
        else:
            owner = Ownership(row.owner.status)
        grouped[key].append(owner)
    bindings = tuple(
        Binding(
            key,
            inventory.classify_address(
                key.address, socket.AF_INET if key.family == 4 else socket.AF_INET6
            )[1],
            tuple(sorted(owners, key=owner_order)),
        )
        for key, owners in sorted(grouped.items())
    )
    return bindings, omitted, missing_zone, affected


def capture(name=None):
    """Collect one full passive inventory before opening a storage transaction."""
    context = Context(*snapshot_identity.observation_context())
    now = time.perf_counter()
    raw_identities = {}
    current = inventory.collect(
        details=False,
        owner_reader=lambda pid, observed: _capture_owner(
            pid, observed, raw_identities
        ),
    )
    finished = time.time()
    duration = time.perf_counter() - now
    if not current.usable:
        raise CaptureError("Socket collection failed. " + " ".join(current.notes))
    if len(current.endpoints) > MAX_ROWS:
        raise CaptureError(
            f"Capture exceeds {MAX_ROWS:,} endpoint observations. No snapshot was saved."
        )
    if Context(*snapshot_identity.observation_context()) != context:
        raise CaptureError("The collection context changed during capture. Retry.")

    bindings, omitted, missing_zone, affected = _binding_rows(current, raw_identities)
    notes = list(current.notes)
    scoped_gaps = current.coverage == "Available"
    if omitted:
        notes.append(f"Skipped {omitted} binding rows without a usable exact address.")
    if missing_zone:
        notes.append(
            "At least one IPv6 link-local binding lacks an interface zone in the socket table."
        )
    if abs(finished - current.observed - duration) > 2:
        notes.append("The wall clock shifted during capture.")
        scoped_gaps = False
    if context.boot is None:
        notes.append("The operating-system boot identifier was unavailable.")
    if sys.platform.startswith("linux") and (
        context.network is None or context.processes is None
    ):
        notes.append("The Linux network or PID namespace could not be verified.")
    if context.access is None:
        notes.append("The collection privilege tier was unavailable.")
    return Snapshot(
        SnapshotSummary(
            uuid4().hex if name is not None else None,
            name,
            current.observed,
            finished,
            duration,
            VERSION,
            "linux"
            if sys.platform.startswith("linux")
            else (sys.platform if sys.platform in PLATFORMS else "other"),
            FULL_SCOPE,
            "Available" if scoped_gaps and not affected else "Partial",
            len(bindings),
            sum(binding.fully_verified for binding in bindings),
        ),
        context,
        tuple(notes),
        bindings,
        tuple(sorted(affected)) if scoped_gaps else None,
    )
