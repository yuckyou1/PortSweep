"""Select and group observed endpoints without changing socket collection."""

from collections import Counter
from dataclasses import dataclass

from portsweep.inventory import Endpoint, Inventory, OwnerStatus, ProcessInfo, Scope
from portsweep.services import identify_service


def verified_process(endpoint: Endpoint) -> ProcessInfo | None:
    process = endpoint.process
    if (
        endpoint.owner.status == OwnerStatus.VERIFIED
        and process is not None
        and process.pid == endpoint.pid
    ):
        return process
    return None


@dataclass(frozen=True, slots=True)
class ScanFilters:
    protocol: str | None = None
    non_loopback: bool = False
    process: str | None = None
    pid: int | None = None
    port: int | None = None
    minimum_rss: int | None = None
    development: bool = False

    def select(self, inventory: Inventory, *, classifier=None) -> list[Endpoint]:
        needle = self.process.casefold() if self.process is not None else None
        matches = []
        for endpoint in inventory.endpoints:
            if self.protocol is not None and endpoint.protocol != self.protocol:
                continue
            if self.non_loopback and endpoint.scope not in (
                Scope.WILDCARD,
                Scope.SPECIFIC,
            ):
                continue
            if self.pid is not None and endpoint.pid != self.pid:
                continue
            if self.port is not None and endpoint.port != self.port:
                continue
            process = verified_process(endpoint)
            if needle is not None and (
                process is None
                or not process.name
                or needle not in process.name.casefold()
            ):
                continue
            if self.minimum_rss is not None and (
                process is None or process.rss is None or process.rss < self.minimum_rss
            ):
                continue
            if self.development:
                if classifier is not None:
                    if not classifier.matches(endpoint):
                        continue
                else:
                    hint = identify_service(endpoint) if process is not None else None
                    if hint is None or not hint.development_candidate:
                        continue
            matches.append(endpoint)
        return matches


@dataclass(frozen=True, slots=True)
class ProcessGroup:
    process: ProcessInfo | None
    endpoints: tuple[Endpoint, ...]


def group_processes(endpoints: list[Endpoint]) -> list[ProcessGroup]:
    """Preserve incoming order and keep every unresolved endpoint separate."""
    groups: dict[tuple[int, float] | int, list[Endpoint]] = {}
    for index, endpoint in enumerate(endpoints):
        process = verified_process(endpoint)
        key = (process.pid, process.created) if process is not None else index
        groups.setdefault(key, []).append(endpoint)
    return [
        ProcessGroup(verified_process(rows[0]), tuple(rows)) for rows in groups.values()
    ]


def ordered_groups(endpoints, order):
    groups = group_processes(endpoints)
    if order == "endpoints":
        groups.sort(key=lambda group: len(group.endpoints), reverse=True)
    return groups


@dataclass(frozen=True, slots=True)
class ScanSummary:
    observed: int
    matching: int
    tcp: int
    scopes: Counter[Scope]
    verified: int
    unresolved: int
    rss: int | None
    rss_known: int

    @classmethod
    def from_endpoints(cls, inventory: Inventory, endpoints: list[Endpoint]):
        scopes = Counter()
        processes: dict[tuple[int, float], ProcessInfo] = {}
        tcp = unresolved = 0
        for endpoint in endpoints:
            tcp += endpoint.protocol == "tcp"
            scopes[endpoint.scope] += 1
            process = verified_process(endpoint)
            if process is None:
                unresolved += 1
            else:
                processes.setdefault((process.pid, process.created), process)
        known = [
            process.rss for process in processes.values() if process.rss is not None
        ]
        return cls(
            len(inventory.endpoints),
            len(endpoints),
            tcp,
            scopes,
            len(processes),
            unresolved,
            sum(known) if known or not processes else None,
            len(known),
        )
