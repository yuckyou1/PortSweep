"""Compare local socket observations without binding or probing ports."""

import ipaddress
import re
from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum

from portsweep.inventory import Endpoint, Inventory, Scope, sort_endpoints
from portsweep.inventory_view import verified_process

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
MAX_PORTS = 256
MAX_RANGE = 1024
MAX_CANDIDATES = 10
MIN_CANDIDATE_PORT = 1024
MAX_PORT = 65535


class Status(StrEnum):
    OBSERVED = "observed_binding"
    CLEAR = "no_matching_binding"
    AMBIGUOUS = "ambiguous_conflict"
    INSUFFICIENT = "insufficient_visibility"
    UNSUPPORTED = "unsupported_assessment"
    FAILED = "operational_failure"


LABELS = {
    Status.OBSERVED: "Observed binding (potential conflict)",
    Status.CLEAR: "No matching binding observed",
    Status.AMBIGUOUS: "Ambiguous conflict",
    Status.INSUFFICIENT: "Insufficient visibility",
    Status.UNSUPPORTED: "Unsupported assessment",
    Status.FAILED: "Socket collection failed",
}
EXIT_CODES = {
    Status.CLEAR: 0,
    Status.OBSERVED: 1,
    Status.FAILED: 2,
    Status.AMBIGUOUS: 3,
    Status.INSUFFICIENT: 3,
    Status.UNSUPPORTED: 3,
}
LIMITATIONS = (
    "Passive observation cannot guarantee that a bind will succeed.",
    "Socket reuse, IPv6-only settings and OS port exclusions are not inspected.",
)


def parse_address(value: str) -> IPAddress:
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address) and address.scope_id:
        if (
            address.is_unspecified
            or address.ipv4_mapped is not None
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", address.scope_id)
        ):
            raise ValueError("invalid IPv6 zone")
    return address


def _relation(row: Endpoint, requested: IPAddress | None) -> str | None:
    if requested is None:
        return "observed"
    if row.scope == Scope.UNKNOWN:
        return "possible"
    try:
        bound = parse_address(row.address)
    except ValueError:
        return "possible"
    bound_ip = getattr(bound, "ipv4_mapped", None) or bound
    requested_ip = getattr(requested, "ipv4_mapped", None) or requested
    if bound_ip.version != requested_ip.version:
        # Either the observed or hypothetical native IPv6 wildcard could be dual-stack.
        v6 = bound_ip if bound_ip.version == 6 else requested_ip
        return "possible" if v6.is_unspecified else None
    if bound_ip.is_unspecified or requested_ip.is_unspecified:
        return "observed"
    if int(bound_ip) != int(requested_ip):
        return None
    bound_zone = getattr(bound_ip, "scope_id", None)
    requested_zone = getattr(requested_ip, "scope_id", None)
    if (
        bound_zone
        or requested_zone
        or (bound_ip.version == 6 and (bound_ip.is_link_local or bound_ip.is_multicast))
    ):
        if bound_zone and requested_zone:
            if bound_zone == requested_zone:
                return "observed"
            if all(
                zone.isascii() and zone.isdecimal()
                for zone in (bound_zone, requested_zone)
            ):
                return "observed" if int(bound_zone) == int(requested_zone) else None
        # The collector may omit zones. A name and an index can identify one interface.
        return "possible"
    return "observed"


@dataclass(frozen=True, slots=True)
class Match:
    endpoint: Endpoint
    relation: str


@dataclass(frozen=True, slots=True)
class Assessment:
    port: int
    status: Status
    matches: tuple[Match, ...]
    reason: str | None = None


class PortView:
    """Index one inventory by port for a common protocol and address context."""

    def __init__(
        self, inventory: Inventory, protocol: str, address: IPAddress | None = None
    ):
        self.inventory = inventory
        self.protocol = protocol
        self.address = address
        self.matches: dict[int, list[Match]] = defaultdict(list)
        for row in sort_endpoints(
            row for row in inventory.endpoints if row.protocol == protocol
        ):
            relation = _relation(row, address)
            if relation:
                self.matches[row.port].append(Match(row, relation))

    def assess(self, port: int) -> Assessment:
        matches = tuple(self.matches.get(port, ()))
        coverage = self.inventory.coverage
        if coverage == "Unsupported":
            return Assessment(port, Status.UNSUPPORTED, ())
        if coverage == "Failed":
            return Assessment(port, Status.FAILED, ())
        if not self.inventory.usable:
            return Assessment(port, Status.INSUFFICIENT, ())
        if matches:
            direct = [
                match.endpoint for match in matches if match.relation == "observed"
            ]
            owners = {
                (process.pid, process.created)
                for row in direct
                if (process := verified_process(row)) is not None
            }
            if not direct:
                return Assessment(
                    port,
                    Status.AMBIGUOUS,
                    matches,
                    "Address overlap depends on dual-stack, scope or unrecognized bind evidence.",
                )
            if len(owners) > 1 or (
                len(direct) > 1 and any(verified_process(row) is None for row in direct)
            ):
                return Assessment(
                    port,
                    Status.AMBIGUOUS,
                    matches,
                    "Multiple possible owners share the request.",
                )
            return Assessment(port, Status.OBSERVED, matches)
        status = Status.CLEAR if coverage == "Available" else Status.INSUFFICIENT
        return Assessment(port, status, ())

    def candidates(
        self,
        port: int,
        bounds: tuple[int, int] | None = None,
        count: int = 3,
        *,
        excluded: frozenset[int] = frozenset(),
    ) -> list[int]:
        if not 1 <= count <= MAX_CANDIDATES:
            raise ValueError("invalid candidate count")
        if bounds is None:
            start = min(max(port + 1, MIN_CANDIDATE_PORT), MAX_PORT - 99)
            bounds = (start, start + 99)
        start, end = bounds
        if (
            not MIN_CANDIDATE_PORT <= start <= end <= MAX_PORT
            or end - start + 1 > MAX_RANGE
        ):
            raise ValueError("invalid candidate range")
        result = []
        if self.inventory.usable:
            for candidate in range(start, end + 1):
                if (
                    candidate != port
                    and candidate not in self.matches
                    and candidate not in excluded
                ):
                    result.append(candidate)
                    if len(result) == count:
                        break
        return result


def overall(assessments: list[Assessment]) -> Status:
    statuses = {assessment.status for assessment in assessments}
    return next(
        status
        for status in (
            Status.FAILED,
            Status.OBSERVED,
            Status.AMBIGUOUS,
            Status.UNSUPPORTED,
            Status.INSUFFICIENT,
            Status.CLEAR,
        )
        if status in statuses
    )
