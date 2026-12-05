"""Fresh local target selection and verified process management."""

import os
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import PureWindowsPath

import psutil

from portsweep.inventory import Endpoint, Inventory, ProcessInfo, collect
from portsweep.services import identify_service, is_docker_infrastructure

PROTECTED_NAMES = frozenset(
    """
    system smss csrss wininit winlogon services lsass lsm svchost spoolsv
    fontdrvhost secure systemd init launchd systemd-logind dbus-daemon dbus-broker
    sshd dockerd docker-proxy com.docker.backend containerd containerd-shim
    kubelet kube-proxy nginx httpd apache2 sqlservr postgres postmaster mysqld
    mariadbd redis-server mongod mongos elasticsearch elasticsearch-service-x64
    vmms vmcompute vmwp wslservice wslhost lxssmanager vmmem vmmemwsl
    com.docker.service
""".split()
)
PROTECTED_HINTS = frozenset(
    {
        "PostgreSQL",
        "MySQL-compatible server",
        "MariaDB",
        "Redis",
        "MongoDB",
        "MongoDB router",
        "Docker daemon",
        "Docker port proxy",
        "Docker Desktop backend",
        "Nginx",
        "Apache HTTP Server",
        "SSH server",
        "Elasticsearch",
    }
)


class ActionError(Exception):
    """A deliberate refusal or an OS failure during process management."""


class AlreadyExited(ActionError):
    """The pinned target has already exited."""


def describe_error(exc):
    if isinstance(exc, ActionError):
        return str(exc)
    if isinstance(exc, (PermissionError, psutil.AccessDenied)):
        return "The operating system denied access to the process. No privilege escalation was attempted."
    if isinstance(exc, (ProcessLookupError, psutil.NoSuchProcess)):
        return "The selected process already exited."
    return "The operating system could not verify or manage the selected process."


@dataclass(frozen=True, slots=True)
class Request:
    port: int
    protocol: str | None = None

    def matches(self, row: Endpoint) -> bool:
        return row.port == self.port and (
            self.protocol is None or row.protocol == self.protocol
        )

    def __str__(self):
        return f"{self.port}/{self.protocol or 'tcp+udp'}"


@dataclass(frozen=True, slots=True)
class Plan:
    target: ProcessInfo
    requested: tuple[Request, ...]
    affected: tuple[Endpoint, ...]
    owners: frozenset[tuple]
    observed: float


@dataclass(frozen=True, slots=True)
class Outcome:
    status: str
    detail: str
    bindings: tuple[Endpoint, ...] = ()
    possible_restart: bool = False
    seconds: float = 0
    verification_seconds: float = 0
    complete: bool = False

    @property
    def released(self):
        return self.status == "released"


def snapshot():
    return collect(observe_activity=True, details=True)


def _binding(row):
    return (row.protocol, row.family, row.address, row.port)


def _identity(row):
    return (*_binding(row), row.pid, row.process.created if row.process else None)


def _matching(inventory, requests):
    keys = {(request.port, request.protocol) for request in requests}
    return tuple(
        row
        for row in inventory.endpoints
        if (row.port, row.protocol) in keys or (row.port, None) in keys
    )


def _require_visibility(inventory: Inventory, explicit_pid):
    if not inventory.usable:
        raise ActionError(
            f"Socket inventory is {inventory.coverage.lower()}. Ownership cannot be verified."
        )
    if inventory.coverage != "Available":
        if not sys.platform.startswith("linux"):
            raise ActionError(
                "Socket visibility is partial. A complete platform snapshot is required."
            )
        if explicit_pid is None:
            raise ActionError(
                "Socket visibility is partial. Linux requires an explicit --pid for a verified listener."
            )


def prepare(
    inventory: Inventory, requests: tuple[Request, ...], pid: int | None = None
) -> Plan:
    """Resolve the requested bindings and snapshot their complete visible impact."""
    _require_visibility(inventory, pid)
    matching = _matching(inventory, requests)
    if not matching:
        raise ActionError("No matching local binding was observed.")
    if any(row.process is None for row in matching):
        raise ActionError(
            "Socket ownership is unresolved on the requested port. Action blocked."
        )
    processes = {
        (row.process.pid, row.process.created): row.process for row in matching
    }
    if pid is None and len(processes) > 1:
        owners = ", ".join(
            str(value) for value in sorted({item.pid for item in processes.values()})
        )
        raise ActionError(
            f"Multiple owners match (PIDs {owners}). Select a protocol or specify --pid."
        )
    targets = [item for item in processes.values() if pid is None or item.pid == pid]
    if len(targets) != 1:
        raise ActionError(
            "The selected PID is not a uniquely verified owner of the requested binding."
        )
    target = targets[0]
    verified_binds = {
        (row.port, protocol)
        for row in matching
        if row.pid == target.pid
        for protocol in (row.protocol, None)
    }
    if any(
        (request.port, request.protocol) not in verified_binds for request in requests
    ):
        raise ActionError(
            "The selected process no longer owns every requested binding."
        )
    affected = tuple(row for row in inventory.endpoints if row.pid == target.pid)
    if any(
        row.process is None or row.process.created != target.created for row in affected
    ):
        raise ActionError(
            "Other endpoints have unresolved ownership for this PID. Action blocked."
        )
    # Include other owners of affected binds, including those outside the requested port.
    affected_ports = {(row.protocol, row.port) for row in affected}
    shared = tuple(
        row for row in inventory.endpoints if (row.protocol, row.port) in affected_ports
    )
    if any(row.process is None for row in shared):
        raise ActionError(
            "An affected binding has an unresolved shared owner. Action blocked."
        )
    owners = frozenset(_identity(row) for row in (*matching, *shared))
    return Plan(target, requests, affected, owners, inventory.observed)


def protected_program(target, affected):
    names = {
        PureWindowsPath(value).name.casefold().removesuffix(".exe")
        for value in (target.name, target.executable)
        if value
    }
    return (
        bool(names & PROTECTED_NAMES)
        or is_docker_infrastructure(target.name, target.executable)
        or any(
            hint is not None and hint.label in PROTECTED_HINTS
            for hint in map(identify_service, affected)
        )
    )


def _check_local_protections(plan):
    target = plan.target
    if target.pid == os.getpid():
        raise ActionError("PortSweep cannot terminate itself.")
    try:
        ancestors = {process.pid for process in psutil.Process().parents()}
    except (psutil.Error, OSError, RuntimeError, NotImplementedError) as exc:
        raise ActionError(
            "PortSweep's ancestry could not be verified. Action blocked."
        ) from exc
    if target.pid in ancestors:
        raise ActionError("The target is an ancestor of PortSweep. Action blocked.")
    if not target.name or not target.executable:
        raise ActionError(
            "Required process name or executable metadata is unavailable."
        )
    if protected_program(target, plan.affected):
        raise ActionError(
            "The process is recognized as a protected or shared infrastructure program."
        )


@contextmanager
def pin(plan):
    """Open the exact process instance and retain the same handle through confirmation."""
    _check_local_protections(plan)
    if sys.platform == "win32":
        from portsweep.windows_process import open_process
    elif sys.platform.startswith("linux"):
        from portsweep.linux_process import open_process
    else:
        raise ActionError(
            "This platform lacks a validated stable process backend. Action blocked."
        )
    try:
        with open_process(plan.target) as handle:
            handle.verify()
            yield handle
    except (PermissionError, psutil.AccessDenied) as exc:
        raise ActionError(
            "The operating system denied access to the process. No privilege escalation was attempted."
        ) from exc
    except (ProcessLookupError, psutil.NoSuchProcess) as exc:
        raise AlreadyExited(
            "The selected process already exited. No action taken."
        ) from exc
    except (
        OSError,
        AttributeError,
        NotImplementedError,
        UnicodeError,
        psutil.Error,
    ) as exc:
        raise ActionError(
            "The operating system could not verify or manage the selected process."
        ) from exc


def revalidate(plan, fresh):
    """Compare the entire approved footprint with newly observed ownership."""
    if any(
        row.pid == plan.target.pid
        and row.process
        and row.process.created != plan.target.created
        for row in fresh.endpoints
    ):
        raise ActionError(
            "Process identity changed. No action taken. Review and authorize again."
        )
    try:
        current = prepare(fresh, plan.requested, plan.target.pid)
    except ActionError as exc:
        raise ActionError(
            f"Pre-action verification failed. No action taken. {exc}"
        ) from exc
    if current.target.created != plan.target.created or (
        current.target.name,
        current.target.executable,
    ) != (plan.target.name, plan.target.executable):
        raise ActionError(
            "Process identity changed. No action taken. Review and authorize again."
        )
    if current.owners != plan.owners or {
        _identity(row) for row in current.affected
    } != {_identity(row) for row in plan.affected}:
        raise ActionError(
            "Endpoint ownership or impact changed. No action taken. Review and authorize again."
        )
    return current


def execute(
    plan, handle, *, force, timeout, on_sent=None, before_signal=None
) -> Outcome:
    """Invoke only after explicit authorization. Re-check the entire approved footprint."""
    started = time.monotonic()
    if handle.wait(0):
        raise AlreadyExited("The selected process already exited. No action taken.")
    fresh = snapshot()
    try:
        current = revalidate(plan, fresh)
    except ActionError as exc:
        if handle.wait(0):
            raise AlreadyExited(
                "The selected process already exited. No action taken."
            ) from exc
        raise
    _check_local_protections(current)
    handle.verify()
    if before_signal is not None:
        before_signal()
    handle.terminate(force)
    verifying = time.monotonic()
    if on_sent is not None:
        on_sent()
    exited = handle.wait(timeout)
    after = collect(details=False)
    affected = {(row.protocol, row.port) for row in plan.affected}
    relevant = tuple(
        row
        for row in after.endpoints
        if any(request.matches(row) for request in plan.requested)
        or (row.protocol, row.port) in affected
    )
    requested = _matching(after, plan.requested)
    previous_processes = {(identity[-2], identity[-1]) for identity in plan.owners}
    restart = any(
        row.process is not None
        and (row.process.pid, row.process.created) not in previous_processes
        and bool(row.process.name)
        and row.process.name.casefold() == plan.target.name.casefold()
        for row in relevant
    )
    seconds = time.monotonic() - started
    verification_seconds = time.monotonic() - verifying
    complete = after.coverage == "Available"
    if not exited:
        return Outcome(
            "timed_out",
            "Process exit was not confirmed before the timeout.",
            relevant,
            False,
            seconds,
            verification_seconds,
            complete,
        )
    if requested:
        return Outcome(
            "still_bound",
            "Original process exited, but a requested binding remains visible.",
            relevant,
            restart,
            seconds,
            verification_seconds,
            complete,
        )
    if not complete:
        return Outcome(
            "unverified",
            f"Original process exited. Socket visibility is insufficient to verify release ({after.coverage.lower()}).",
            relevant,
            restart,
            seconds,
            verification_seconds,
            complete,
        )
    return Outcome(
        "released",
        "Original process exited. The requested bindings are no longer observed.",
        relevant,
        restart,
        seconds,
        verification_seconds,
        complete,
    )
