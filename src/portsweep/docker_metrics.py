"""Parse selected Docker CLI metrics with explicit units and missing values."""

import re
from decimal import Decimal

from portsweep.docker import DockerError
from portsweep.docker_resources import details, field, integer, projection, rows

DECIMAL = r"[0-9]{1,18}(?:\.[0-9]{1,8})?"
BYTE_VALUE = re.compile(rf"({DECIMAL})\s*([kKMGTPE]?i?B)")
BYTE_UNITS = {"B": 1}
for power, unit in enumerate("KMGTPE", 1):
    BYTE_UNITS[unit + "B"] = 1000**power
    BYTE_UNITS[unit + "iB"] = 1024**power
BYTE_UNITS["kB"] = BYTE_UNITS["KB"]
STORAGE_FIELDS = ("Type", "TotalCount", "Active", "Size", "Reclaimable")
STORAGE_FORMAT = projection({key: field("." + key) for key in STORAGE_FIELDS})
STORAGE_KINDS = {
    "Images": "images",
    "Containers": "containers",
    "Local Volumes": "volumes",
    "Build Cache": "build_cache",
}
STATS_FIELDS = ("ID", "CPUPerc", "MemUsage", "MemPerc", "NetIO", "BlockIO", "PIDs")
STATS_FORMAT = projection({key: field("." + key) for key in STATS_FIELDS})


def _text(value):
    return value.strip() if isinstance(value, str) and len(value) <= 128 else ""


def bytes_reported(value):
    match = BYTE_VALUE.fullmatch(_text(value))
    if match and (factor := BYTE_UNITS.get(match[2])):
        return integer(round(Decimal(match[1]) * factor))
    return None


def _integer(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", _text(value)):
        value = int(value)
    return integer(value)


def _percent(value):
    match = re.fullmatch(rf"({DECIMAL})%", _text(value))
    return float(match[1]) if match else None


def _pair(value):
    first, _, second = _text(value).partition("/")
    return bytes_reported(first), bytes_reported(second)


def storage(query):
    raw = query(["system", "df", "--format", STORAGE_FORMAT], limit=65536, timeout=15.0)
    result = {key: None for key in STORAGE_KINDS.values()}
    for row in rows(raw, STORAGE_FIELDS, 16):
        kind = STORAGE_KINDS.get(_text(row["Type"]))
        if kind is None:
            continue
        if result[kind] is not None:
            raise DockerError("Docker reported duplicate storage categories.")
        reclaimable = _text(row["Reclaimable"])
        size, _, percent = reclaimable.partition(" (")
        result[kind] = {
            "count": _integer(row["TotalCount"]),
            "active": _integer(row["Active"]),
            "reported_bytes": bytes_reported(row["Size"]),
            "reclaimable_bytes": bytes_reported(size),
            "reclaimable_percent": _percent(percent.removesuffix(")")),
        }
    if not any(item is not None for item in result.values()):
        raise DockerError("Docker did not report supported storage categories.")
    return result


def _stats(query, identifiers):
    raw = query(
        [
            "container",
            "stats",
            "--no-stream",
            "--no-trunc",
            "--format",
            STATS_FORMAT,
            *sorted(identifiers),
        ],
        limit=65536,
        timeout=6.0,
    )
    result = {}
    for row in rows(raw, STATS_FIELDS, len(identifiers)):
        identifier = row["ID"]
        if (
            not isinstance(identifier, str)
            or identifier not in identifiers
            or identifier in result
        ):
            raise DockerError("Docker returned a mismatched statistics identity.")
        memory, limit = _pair(row["MemUsage"])
        received, sent = _pair(row["NetIO"])
        read, written = _pair(row["BlockIO"])
        result[identifier] = {
            "cpu_percent": _percent(row["CPUPerc"]),
            "memory_bytes": memory,
            "memory_limit_bytes": limit,
            "memory_percent": _percent(row["MemPerc"]) if limit else None,
            "network_received_bytes": received,
            "network_sent_bytes": sent,
            "block_read_bytes": read,
            "block_written_bytes": written,
            "process_threads": _integer(row["PIDs"]),
        }
    return result


def _running_instance(row):
    detail = row.detail
    if (
        detail
        and detail.state == "running"
        and detail.created
        and detail.started
        and detail.restarts is not None
    ):
        return detail.created, detail.started, detail.restarts
    return None


def stats(query, records):
    samples, reason, _ = verified_stats(query, records)
    return samples, reason


def verified_stats(query, records, *, expected=None):
    before = {row.identifier: _running_instance(row) for row in details(query, records)}
    identifiers = {
        key
        for key, instance in before.items()
        if instance is not None and (expected is None or expected.get(key) == instance)
    }
    if not identifiers:
        return (
            {},
            "No selected container had a verified running instance."
            if records
            else None,
            {},
        )
    try:
        observed = _stats(query, identifiers)
    except DockerError as exc:
        return {}, str(exc), {}
    after = {row.identifier: _running_instance(row) for row in details(query, records)}
    samples = {
        key: sample
        for key, sample in observed.items()
        if before[key] == after.get(key)
        and any(value is not None for value in sample.values())
    }
    return samples, None, {key: before[key] for key in samples}
