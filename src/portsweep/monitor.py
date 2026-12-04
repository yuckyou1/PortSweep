"""Foreground scheduling and evidence from consecutive inventory snapshots."""

import math
import time
from dataclasses import dataclass

from portsweep.inventory import Endpoint, Inventory

DEFAULT_INTERVAL = 2.0


def identity(row: Endpoint):
    return (
        row.protocol,
        row.family,
        row.address,
        row.port,
        row.pid,
        row.process.created if row.process else None,
    )


@dataclass(frozen=True, slots=True)
class Sample:
    slot: int
    utc: float
    elapsed: float
    collection: float
    skipped: int
    clock_changed: bool
    inventory: Inventory
    new_endpoints: tuple[Endpoint, ...] = ()
    missing_endpoints: tuple[Endpoint, ...] = ()
    scope_changes: int = 0
    comparable: bool = False

    @property
    def appeared(self) -> int:
        return len(self.new_endpoints)

    @property
    def disappeared(self) -> int:
        return len(self.missing_endpoints)

    def activity(self, row: Endpoint) -> int | None:
        count = self.inventory.activity.get(row)
        return None if self.clock_changed and count == 0 else count


@dataclass(frozen=True, slots=True)
class Finish:
    utc: float
    elapsed: float
    trailing_gaps: int
    status: str


def _changes(previous: Inventory, current: Inventory):
    # Unverified owners cannot establish process continuity or a restart.
    old = {identity(row): row for row in previous.endpoints if row.process}
    new = {identity(row): row for row in current.endpoints if row.process}
    arrived = set(new) - old.keys()
    departed = set(old) - new.keys()
    # A temporarily unresolved owner on the same bind can hide the previous instance.
    opaque_old = {
        identity(row)[:4]: row for row in previous.endpoints if not row.process
    }
    opaque_new = {
        identity(row)[:4]: row for row in current.endpoints if not row.process
    }
    arrived = {key for key in arrived if key[:4] not in opaque_old}
    departed = {key for key in departed if key[:4] not in opaque_new}
    from_scopes = {}
    to_scopes = {}
    for key in departed:
        from_scopes.setdefault((*key[:2], *key[3:]), []).append(old[key].scope)
    for key in arrived:
        to_scopes.setdefault((*key[:2], *key[3:]), []).append(new[key].scope)
    changes = sum(
        len(scopes) == 1
        and len(to_scopes.get(key, ())) == 1
        and scopes != to_scopes[key]
        for key, scopes in from_scopes.items()
    )
    old_binds = {identity(row)[:4] for row in previous.endpoints}
    new_binds = {identity(row)[:4] for row in current.endpoints}
    new_rows = tuple(row for key, row in new.items() if key in arrived) + tuple(
        row for bind, row in opaque_new.items() if bind not in old_binds
    )
    missing_rows = tuple(row for key, row in old.items() if key in departed) + tuple(
        row for bind, row in opaque_old.items() if bind not in new_binds
    )
    return new_rows, missing_rows, changes


class Sampler:
    """Schedule one synchronous collector call per slot, skipping missed slots."""

    def __init__(self, collect, interval: float, duration: float | None, *, clock=time):
        self.collect = collect
        self.interval = interval
        self.duration = duration
        self.clock = clock
        self.started = clock.monotonic()
        self.wall_started = clock.time()
        self.next_slot = 0
        self.last_clock = (self.started, self.wall_started)

    def __iter__(self):
        previous = None
        while True:
            target = self.started + self.next_slot * self.interval
            if self.duration is not None:
                target = min(target, self.started + self.duration)
            delay = target - self.clock.monotonic()
            if delay > 0:
                self.clock.sleep(delay)
            now = self.clock.monotonic()
            if now < target:
                continue
            elapsed = now - self.started
            if (
                self.duration is not None
                and self.next_slot
                and now >= self.started + self.duration
            ):
                return

            slot = max(self.next_slot, int(elapsed / self.interval))
            skipped = slot - self.next_slot
            utc = self.clock.time()
            last_mono, last_utc = self.last_clock
            clock_changed = abs((utc - last_utc) - (now - last_mono)) >= 1.0
            snapshot = self.collect()
            finished = self.clock.monotonic()
            wall_finished = self.clock.time()
            clock_changed |= abs((wall_finished - utc) - (finished - now)) >= 1.0
            comparable = (
                previous is not None
                and snapshot.coverage == "Available"
                and not skipped
                and not clock_changed
            )
            changes = _changes(previous, snapshot) if comparable else ((), (), 0)
            self.last_clock = finished, wall_finished
            self.next_slot = slot + 1
            previous = (
                snapshot
                if snapshot.coverage == "Available" and not clock_changed
                else None
            )
            yield Sample(
                slot,
                utc,
                elapsed,
                finished - now,
                skipped,
                clock_changed,
                snapshot,
                *changes,
                comparable=comparable,
            )

    def finish(self, status: str) -> Finish:
        elapsed = self.clock.monotonic() - self.started
        period = min(elapsed, self.duration) if self.duration is not None else elapsed
        # A scheduled slot exactly at the end of the watch belongs to the next interval.
        expected = math.ceil(period / self.interval)
        return Finish(
            self.clock.time(), elapsed, max(0, expected - self.next_slot), status
        )
