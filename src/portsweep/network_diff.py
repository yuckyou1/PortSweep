"""Compare network observations with explicit coverage and identity boundaries."""

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum

from portsweep.inventory import Scope
from portsweep.snapshots import VERSION, Binding, Snapshot


class Kind(StrEnum):
    ADDED = "newly_observed"
    MISSING = "not_observed_in_target"
    INSTANCE = "process_instance_changed"
    OWNERS_CHANGED = "verified_ownership_changed"
    BIND_CHANGED = "binding_address_changed"
    OWNER_LOST = "ownership_became_unavailable"
    OWNER_FOUND = "ownership_became_available"
    UNCERTAIN = "ownership_indeterminate"
    UNCHANGED = "unchanged"


@dataclass(frozen=True, slots=True)
class Assessment:
    compatible: bool
    comparable_visibility: bool
    comparable_identity: bool
    limitations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Change:
    kind: Kind
    before: Binding | None
    after: Binding | None
    evidence: str
    flags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Comparison:
    coverage: Assessment
    changes: tuple[Change, ...]
    unchanged: int


def assess(before, after):
    first, second = before.summary, after.summary
    old, new = before.context, after.context
    if first.version != VERSION or second.version != VERSION:
        return Assessment(False, False, False, ("Snapshot schema is unsupported.",))
    if first.platform != second.platform or first.scope != second.scope:
        return Assessment(
            False, False, False, ("Capture platforms or collection scopes differ.",)
        )

    linux = first.platform.startswith("linux")
    same_boot = old.boot is not None and old.boot == new.boot
    networks_known = not linux or (old.network is not None and new.network is not None)
    if linux and same_boot and networks_known and old.network != new.network:
        return Assessment(False, False, False, ("Linux network namespaces differ.",))

    notes = []
    if first.coverage != "Available" or second.coverage != "Available":
        notes.append("Socket visibility is incomplete in at least one capture.")
    if not same_boot:
        notes.append("A shared operating-system boot could not be established.")
    if not networks_known:
        notes.append("A shared network namespace could not be established.")
    if old.access is None or old.access != new.access:
        notes.append("The collection privilege tiers differ or are unknown.")
    visible = not notes
    pid_namespace = not linux or (
        old.processes is not None and old.processes == new.processes
    )
    if not pid_namespace:
        notes.append("A shared PID namespace could not be established.")
    identities = same_boot and networks_known and pid_namespace
    if (
        first.verified_count != first.endpoint_count
        or second.verified_count != second.endpoint_count
    ):
        notes.append("Some observed bindings have unresolved ownership.")
    return Assessment(True, visible, identities, tuple(notes))


def _matching_key(before, after, comparable_identity):
    if comparable_identity and before.fully_verified and after.fully_verified:
        old, new = before.identities, after.identities
        if old != new:
            kind = Kind.INSTANCE if len(old) == len(new) == 1 else Kind.OWNERS_CHANGED
            return Change(kind, before, after, "verified_owner_sets_differ")
        return None
    if before.fully_verified and not after.fully_verified:
        return Change(Kind.OWNER_LOST, before, after, "owner_resolution_changed")
    if after.fully_verified and not before.fully_verified:
        return Change(Kind.OWNER_FOUND, before, after, "owner_resolution_changed")
    if (
        not comparable_identity
        or before.identities != after.identities
        or tuple(owner.status for owner in before.owners)
        != tuple(owner.status for owner in after.owners)
    ):
        return Change(Kind.UNCERTAIN, before, after, "owner_comparison_unverified")
    return None


def _transition_gaps(baseline, target, coverage):
    if (
        not coverage.comparable_identity
        or baseline.context.access is None
        or baseline.context.access != target.context.access
    ):
        return None
    affected = set()
    for snap in (baseline, target):
        if snap.summary.coverage == "Partial":
            if snap.visibility_gaps is None:
                return None
            affected.update(snap.visibility_gaps)
    return affected


def _transitions(old, new, removed, added, affected):
    old_slots = Counter(key.slot for key in old)
    new_slots = Counter(key.slot for key in new)
    candidates = {key.slot: key for key in added if new_slots[key.slot] == 1}
    for first in sorted(removed):
        second = candidates.get(first.slot)
        if second is None or old_slots[first.slot] != 1 or first.slot in affected:
            continue
        before, after = old[first], new[second]
        if not (
            before.fully_verified
            and after.fully_verified
            and len(before.owners) == len(after.owners) == 1
        ):
            continue
        if before.identities == after.identities:
            yield first, second, before, after


def _binding_change(before, after):
    flags = []
    if before.key.family != after.key.family:
        flags.append("address_family_changed")
    if before.scope != after.scope:
        flags.append("binding_scope_changed")
    if after.scope == Scope.WILDCARD and before.scope != Scope.WILDCARD:
        flags.extend(("new_wildcard_binding", "potentially_broader_local_binding"))
    return Change(
        Kind.BIND_CHANGED,
        before,
        after,
        "same_verified_instance_unique_protocol_port",
        tuple(flags),
    )


def compare(baseline: Snapshot, target: Snapshot) -> Comparison:
    coverage = assess(baseline, target)
    if not coverage.compatible:
        return Comparison(coverage, (), 0)
    if baseline.summary.id is not None and baseline.summary.id == target.summary.id:
        return Comparison(coverage, (), len(baseline.bindings))

    old = {binding.key: binding for binding in baseline.bindings}
    new = {binding.key: binding for binding in target.bindings}
    removed, added = old.keys() - new.keys(), new.keys() - old.keys()
    changes = []
    unchanged = 0
    for key in sorted(old.keys() & new.keys()):
        change = _matching_key(old[key], new[key], coverage.comparable_identity)
        if change is None:
            unchanged += 1
        else:
            changes.append(change)

    affected = _transition_gaps(baseline, target, coverage)
    if affected is not None:
        for first, second, before, after in _transitions(
            old, new, removed, added, affected
        ):
            removed.remove(first)
            added.remove(second)
            changes.append(_binding_change(before, after))
    for key in added:
        binding = new[key]
        flags = ("new_wildcard_binding",) if binding.scope == Scope.WILDCARD else ()
        changes.append(
            Change(Kind.ADDED, None, binding, "exact_key_first_observed", flags)
        )
    absence = (
        "comparable_socket_visibility"
        if coverage.comparable_visibility
        else "limited_socket_visibility"
    )
    for key in removed:
        changes.append(Change(Kind.MISSING, old[key], None, absence))
    changes.sort(key=lambda item: ((item.after or item.before).key, item.kind))
    return Comparison(coverage, tuple(changes), unchanged)


def summary(comparison):
    counts = Counter(change.kind for change in comparison.changes)
    return {
        "added": counts[Kind.ADDED],
        "changed": sum(
            counts[kind]
            for kind in (
                Kind.INSTANCE,
                Kind.OWNERS_CHANGED,
                Kind.BIND_CHANGED,
                Kind.OWNER_LOST,
                Kind.OWNER_FOUND,
            )
        ),
        "not_observed": counts[Kind.MISSING],
        "inconclusive_ownership": counts[Kind.UNCERTAIN],
        "unchanged": comparison.unchanged,
    }
