"""Typed observations and finding contracts for read-only diagnostics."""

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Generic, TypeVar

T = TypeVar("T")
CATEGORIES = ("network", "system", "docker", "storage")
SEVERITY_RANK = {"warning": 0, "info": 1}
USABLE = {"available", "partial"}
FRESH_SECONDS = 30
MAX_EXPECTED = 16


def number(value, maximum):
    if type(value) in (int, float) and 0 <= value <= maximum:
        return value
    return None


def utc(value):
    if type(value) in (int, float) and 0 < value < 253402300000:
        return datetime.fromtimestamp(value, UTC).isoformat()
    return None


@dataclass(frozen=True, slots=True)
class Thresholds:
    disk_used_percent: int = 90
    memory_available_percent: int = 10
    cpu_used_percent: int = 90
    working_set_mib: int = 2048
    inactive_containers: int = 100
    build_cache_gib: int = 20
    image_storage_gib: int = 50
    writable_layers_gib: int = 10
    reclaimable_gib: int = 20
    virtual_disk_gib: int = 100
    duplicate_minimum: int = 2

    def __post_init__(self):
        for key in self.__dataclass_fields__:
            value = getattr(self, key)
            upper = (
                100
                if key.endswith("_percent")
                else 5000
                if key.endswith("containers")
                else 10**6
            )
            if (
                type(value) is not int
                or not (2 if key == "duplicate_minimum" else 1) <= value <= upper
            ):
                raise ValueError(f"Invalid diagnostic threshold {key}.")


@dataclass(frozen=True, slots=True)
class Observation(Generic[T]):
    status: str
    data: T | None = None
    observed: float | None = None
    limitations: tuple[str, ...] = ()

    @property
    def usable(self):
        return self.status in USABLE and self.data is not None

    def current(self, finished):
        if not self.usable:
            return self
        value = self.observed
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value <= 0
            or value > finished + 2
        ):
            return Observation(
                "unavailable", limitations=("observation_timestamp_invalid",)
            )
        if finished - value > FRESH_SECONDS:
            return Observation(
                "stale",
                observed=value,
                limitations=("observation_is_older_than_30_seconds",),
            )
        return self


@dataclass(frozen=True, slots=True)
class Rule:
    category: str
    severity: str
    confidence: str
    title: str
    explanation: str
    action: str
    limitations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Evidence:
    source: str
    observed_at: str | None
    coverage: str
    observations: dict


@dataclass(frozen=True, slots=True)
class Finding:
    rule_id: str
    rule: Rule
    resources: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    identity: str = ""


@dataclass(slots=True)
class Capture:
    started: float
    finished: float
    sources: dict[str, Observation]
    _references: dict = field(default_factory=dict)
    _counts: dict = field(default_factory=dict)

    def ref(self, kind, key):
        pair = kind, key
        if pair not in self._references:
            count = self._counts.get(kind, 0) + 1
            self._counts[kind] = count
            self._references[pair] = f"{kind}-{count}"
        return self._references[pair]

    def evidence(self, source, observations, *, observed=None):
        item = self.sources[source]
        timestamp = observed if observed is not None else item.observed
        return Evidence(source, utc(timestamp), item.status, observations)
