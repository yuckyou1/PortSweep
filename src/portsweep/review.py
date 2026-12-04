"""Evidence-based review of verified current listeners."""

import socket
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

import psutil

from portsweep import storage
from portsweep.inventory import Endpoint, Inventory, Scope, classify_address

DAY = 86400
CANDIDATE = "review_candidate"
ACTIVE = "recent_tcp_activity"
INSUFFICIENT = "insufficient_coverage"
AMBIGUOUS = "ambiguous_ownership"
ABSENT = "historical_process_absent"
NOT_VISIBLE = "historical_endpoint_not_visible"
UDP = "udp_unmeasured"
UNKNOWN = "unknown"

LABELS = {
    CANDIDATE: "Review candidate",
    ACTIVE: "Recent TCP activity observed",
    INSUFFICIENT: "Insufficient observation coverage",
    AMBIGUOUS: "Ambiguous ownership",
    ABSENT: "Historical process no longer present",
    NOT_VISIBLE: "Historical endpoint not visible",
    UDP: "UDP activity not measured",
    UNKNOWN: "Unknown",
}


@dataclass(frozen=True, slots=True)
class Policy:
    min_samples: int = 100
    min_span: float = 1800
    min_coverage: int = 90
    max_gap: int = 1
    max_age: float = 300
    recent_minutes: int = 30


@dataclass(frozen=True, slots=True)
class Window:
    span: float = 0
    slots: int = 0
    eligible: int = 0
    successful: int = 0
    failed: int = 0
    skipped: int = 0
    max_gap: int = 0
    clock_changed: bool = False
    last_eligible: float | None = None
    matches: int = 0
    visible: int = 0


def measure_window(rows: Iterable[Mapping], trailing: int, now: float) -> Window:
    """Summarize a single session from its first in-window sighting to its tail."""
    first_slot = last_slot = previous_eligible = None
    first_elapsed = last_elapsed = last_eligible = None
    eligible = successful = failed = max_gap = matches = visible = 0
    clock_changed = False
    for row in rows:
        slot = row["slot"]
        if first_slot is None:
            first_slot = slot
            previous_eligible = slot - 1
        last_slot = slot
        clock_changed |= bool(row["clock_changed"]) or row["utc"] > now
        usable = row["coverage"] in ("Available", "Partial")
        successful += usable
        failed += not usable
        visible += row["visible"]
        matches += row["activity"] == 1
        if (
            row["activity"] is None
            or row["coverage"] != "Available"
            or row["clock_changed"]
            or row["utc"] > now
        ):
            continue
        eligible += 1
        max_gap = max(max_gap, slot - previous_eligible - 1)
        previous_eligible = slot
        if first_elapsed is None:
            first_elapsed = row["elapsed"]
        last_elapsed, last_eligible = row["elapsed"], row["utc"]
    if first_slot is None:
        return Window()
    slots = last_slot - first_slot + 1 + trailing
    return Window(
        span=0 if first_elapsed is None else max(0, last_elapsed - first_elapsed),
        slots=slots,
        eligible=eligible,
        successful=successful,
        failed=failed,
        skipped=slots - successful - failed,
        max_gap=max(max_gap, last_slot + trailing - previous_eligible),
        clock_changed=clock_changed,
        last_eligible=last_eligible,
        matches=matches,
        visible=visible,
    )


@dataclass(frozen=True, slots=True)
class Finding:
    protocol: str
    family: int
    address: str
    port: int
    scope: str
    pid: int | None = None
    created: float | None = None
    name: str | None = None
    rss: int | None = None
    uptime: float | None = None
    current: bool = False
    first: float | None = None
    last: float | None = None
    last_hit: float | None = None
    classification: str = UNKNOWN
    reasons: tuple[str, ...] = ()
    window: Window = field(default_factory=Window)


def _key(row: Endpoint):
    return (
        row.protocol,
        4 if row.family == socket.AF_INET else 6,
        row.address,
        row.port,
        row.process.pid if row.process else None,
        row.process.created if row.process else None,
    )


def _record_key(row):
    address = row["address"]
    if (
        isinstance(address, str)
        and row["family"] == 6
        and address.startswith("::ffff:")
    ):
        address, _ = classify_address(address, socket.AF_INET6)
    return (
        row["protocol"],
        row["family"],
        address,
        row["port"],
        row["pid"],
        row["created"],
    )


def _policy_reasons(window: Window, policy: Policy, now: float) -> tuple[str, ...]:
    reasons = []
    if window.eligible < policy.min_samples:
        reasons.append(f"Requires {policy.min_samples} eligible samples.")
    if window.span < policy.min_span:
        reasons.append(f"Requires {policy.min_span:g}s in one session.")
    if not window.slots or window.eligible * 100 < window.slots * policy.min_coverage:
        reasons.append(f"Requires {policy.min_coverage}% of scheduled slots eligible.")
    if window.max_gap > policy.max_gap:
        reasons.append(f"Longest evidence gap exceeds {policy.max_gap} slots.")
    if window.last_eligible is None or now - window.last_eligible > policy.max_age:
        reasons.append(f"Requires an eligible sample within {policy.max_age:g}s.")
    if window.clock_changed:
        reasons.append("A wall-clock change affects the evidence window.")
    if window.matches:
        reasons.append("The evidence window contains TCP activity.")
    return tuple(reasons)


def _current(db, row, record, inventory, cutoff, policy):
    now = inventory.observed
    process = row.process
    live_match = inventory.activity.get(row)
    first, last, last_hit = (
        (record["first"], record["last"], record["last_hit"])
        if record
        else (None, None, None)
    )
    if live_match:
        last_hit = now
    window = (
        measure_window(*storage.review_window(db, record, cutoff), now)
        if record and row.protocol == "tcp"
        else Window()
    )
    if row.protocol == "udp":
        category, reasons = UDP, ("UDP bindings provide no traffic evidence.",)
    elif process is None:
        category, reasons = (
            AMBIGUOUS,
            ("Current process identity could not be verified.",),
        )
    elif last_hit is not None and now - last_hit <= policy.recent_minutes * 60:
        category, reasons = (
            ACTIVE,
            ("An established TCP match was sampled in the recent activity window.",),
        )
    elif inventory.coverage != "Available":
        category, reasons = INSUFFICIENT, ("Current socket-table coverage is partial.",)
    elif row.scope == Scope.UNKNOWN:
        category, reasons = UNKNOWN, ("The current local binding scope is unknown.",)
    elif live_match is None:
        category, reasons = AMBIGUOUS, ("Current TCP attribution is ambiguous.",)
    elif record is None:
        category, reasons = (
            INSUFFICIENT,
            ("No recorded observations match this verified listener.",),
        )
    elif reasons := _policy_reasons(window, policy, now):
        category = INSUFFICIENT
    else:
        category, reasons = (
            CANDIDATE,
            (
                "No matching TCP activity observed during sufficient eligible samples of one session.",
                "This service may still be necessary.",
            ),
        )
    return Finding(
        *_key(row)[:4],
        row.scope,
        row.pid,
        process.created if process else None,
        process.name if process else None,
        process.rss if process else None,
        process.uptime(now) if process else None,
        True,
        first,
        last,
        last_hit,
        category,
        reasons,
        window,
    )


def findings(db, inventory: Inventory, cutoff, policy: Policy) -> list[Finding]:
    records = (
        list(storage.review_history(db, cutoff, inventory.observed))
        if db is not None
        else []
    )
    verified = {}
    for row in records:
        if row["created"] is None:
            continue
        key = _record_key(row)
        earlier = verified.get(key)
        if earlier is None:
            verified[key] = row
            continue
        latest = max((earlier, row), key=lambda item: item["latest_sample"])
        hits = [
            stamp
            for stamp in (earlier["last_hit"], row["last_hit"])
            if stamp is not None
        ]
        verified[key] = dict(latest) | {
            "first": min(earlier["first"], row["first"]),
            "last": max(earlier["last"], row["last"]),
            "last_hit": max(hits, default=None),
        }
    current_keys = {_key(row) for row in inventory.endpoints if row.process}
    current = [
        _current(db, row, verified.get(_key(row)), inventory, cutoff, policy)
        for row in inventory.endpoints
    ]
    unresolved = defaultdict(list)
    for item in current:
        if item.protocol == "tcp" and item.created is None:
            unresolved[item.family, item.port].append(item)
    siblings = defaultdict(list)
    for item in current:
        if item.protocol == "tcp" and item.pid is not None:
            siblings[item.pid].append(item)
    result = []
    for item in current:
        if item.classification == CANDIDATE:
            other = [sib for sib in siblings[item.pid] if sib is not item]
            overlaps = any(
                row.address == item.address or Scope.WILDCARD in (row.scope, item.scope)
                for row in unresolved[item.family, item.port]
            )
            if overlaps:
                item = replace(
                    item,
                    classification=AMBIGUOUS,
                    reasons=(
                        "A visible listener with unresolved ownership overlaps this local binding.",
                    ),
                )
            elif any(sib.classification != CANDIDATE for sib in other):
                item = replace(
                    item,
                    classification=INSUFFICIENT,
                    reasons=(
                        "Another visible TCP listener associated with this PID has activity or insufficient evidence.",
                    ),
                )
        result.append(item)
    remaining = [row for row in records if _record_key(row) not in current_keys]
    pids = None
    if remaining and inventory.usable:
        try:
            pids = set(psutil.pids())
        except (psutil.Error, OSError, RuntimeError, NotImplementedError):
            pass
    replacements = {
        item.pid: item.created for item in current if item.created is not None
    }
    for row in remaining:
        pid, created = row["pid"], row["created"]
        if row["protocol"] == "udp":
            category, reason = (
                UDP,
                "UDP binding was recorded without an activity measurement.",
            )
        elif created is None:
            category, reason = (
                AMBIGUOUS,
                "Historical ownership was unverified and cannot be matched.",
            )
        elif (pids is not None and pid not in pids) or (
            pid in replacements and replacements[pid] != created
        ):
            category, reason = (
                ABSENT,
                "The recorded PID is absent or now identifies a different verified process.",
            )
        elif inventory.coverage == "Available":
            category, reason = (
                NOT_VISIBLE,
                "The exact recorded binding and process identity are absent from the current snapshot.",
            )
        else:
            category, reason = (
                UNKNOWN,
                "Current socket-table visibility cannot establish whether the recorded endpoint remains.",
            )
        result.append(
            Finding(
                *_record_key(row)[:4],
                row["scope"],
                pid,
                created,
                row["name"],
                first=row["first"],
                last=row["last"],
                last_hit=row["last_hit"],
                classification=category,
                reasons=(reason,),
            )
        )
    return result


def select(rows, *, port=None, non_loopback=False, order="port"):
    def key(row):
        common = (
            row.port,
            row.protocol,
            row.family,
            row.address,
            not row.current,
            row.pid or 0,
            row.created or 0,
            row.first or 0,
        )
        value = {
            "memory": row.rss,
            "uptime": row.uptime,
            "last-activity": row.last_hit,
        }.get(order)
        return (value is None, -(value or 0), *common)

    return sorted(
        (
            row
            for row in rows
            if (port is None or row.port == port)
            and (not non_loopback or row.scope in (Scope.WILDCARD, Scope.SPECIFIC))
        ),
        key=key,
    )
