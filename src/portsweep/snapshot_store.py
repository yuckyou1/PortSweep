"""Bounded named snapshots in the existing local history database."""

import json
import math
import socket
from contextlib import ExitStack, contextmanager
from dataclasses import astuple, fields, replace

from portsweep import storage
from portsweep.inventory import OwnerStatus, Scope, classify_address
from portsweep.local_fs import LocalFilesystem
from portsweep.output import literal
from portsweep.snapshots import (
    FULL_SCOPE,
    MAX_ROWS,
    PLATFORMS,
    VERSION,
    Binding,
    Context,
    Key,
    Ownership,
    Snapshot,
    SnapshotSummary,
    owner_order,
    valid_name,
)

MAX_SNAPSHOTS = 32
MAX_LOGICAL_BYTES = 16 * 1024 * 1024
MAX_CAPTURE_BYTES = 4 * 1024 * 1024
_COLUMNS = ", ".join(field.name for field in fields(SnapshotSummary))


class IncompatibleSchema(Exception):
    """The snapshot payload requires a newer reader."""


@contextmanager
def local_path(path):
    """Verify and hold the existing local state-directory chain during access."""
    with ExitStack() as stack:
        try:
            filesystem = LocalFilesystem()
            filesystem.verify(path)
            for directory in path.parents:
                try:
                    stack.enter_context(filesystem.directory(directory))
                except FileNotFoundError:
                    continue
                break
            else:
                raise OSError("No existing local ancestor")
        except OSError as exc:
            raise storage.StorageError(
                "Named snapshots need a verified local state directory on Windows or Linux. Check the path and filesystem."
            ) from exc
        yield


def empty_usage():
    return {"snapshots": 0, "snapshot_bytes": 0}


def usage(db):
    if db is None or storage.schema_version(db) < storage.SNAPSHOT_SCHEMA_VERSION:
        return empty_usage()
    return db.execute(
        "SELECT count(*) AS snapshots, coalesce(sum(logical_bytes), 0) AS snapshot_bytes FROM named_snapshot"
    ).fetchone()


def list_summaries(db):
    if db is None or storage.schema_version(db) < storage.SNAPSHOT_SCHEMA_VERSION:
        return ()
    return tuple(
        _summary(row)
        for row in db.execute(
            f"SELECT {_COLUMNS} FROM named_snapshot ORDER BY started DESC, name LIMIT ?",
            (MAX_SNAPSHOTS,),
        )
    )


def encode(snapshot):
    rows = []
    for binding in snapshot.bindings:
        key = binding.key
        owners = [
            (owner.status, owner.pid, owner.started, owner.name)
            for owner in binding.owners
        ]
        rows.append(
            (key.port, key.protocol, key.family, key.address, binding.scope, owners)
        )
    return json.dumps(
        (
            astuple(snapshot.context),
            snapshot.notes,
            snapshot.visibility_gaps,
            rows,
        ),
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("ascii")


def save(db, snapshot, payload):
    meta = replace(snapshot.summary, logical_bytes=len(payload))
    if meta.name is None or not valid_name(meta.name) or meta.id is None:
        raise storage.StorageError("Snapshot must have a valid name and identifier.")
    if meta.logical_bytes > MAX_CAPTURE_BYTES:
        raise storage.StorageError("Snapshot exceeds its per-capture storage limit.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM named_snapshot WHERE name=?", (meta.name,)
        ).fetchone():
            raise storage.StorageError(
                "A snapshot with that name already exists. Choose another name or delete the existing snapshot explicitly."
            )
        current = usage(db)
        if (
            current["snapshots"] >= MAX_SNAPSHOTS
            or current["snapshot_bytes"] + meta.logical_bytes > MAX_LOGICAL_BYTES
        ):
            raise storage.StorageError(
                "Named snapshot capacity reached. Use snapshot list and explicitly delete a snapshot to recover space."
            )
        db.execute(
            f"INSERT INTO named_snapshot ({_COLUMNS}, snapshot_data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*astuple(meta), payload),
        )
    return meta


def _token(value, limit):
    return value is None or (
        isinstance(value, str)
        and 0 < len(value) <= limit
        and value.isascii()
        and value.isprintable()
    )


def _summary(row):
    meta = SnapshotSummary(*row)
    if (
        not isinstance(meta.name, str)
        or not valid_name(meta.name)
        or meta.id is None
        or not _token(meta.id, 64)
        or not all(
            type(value) in (int, float) and math.isfinite(value)
            for value in (meta.started, meta.finished, meta.duration)
        )
        or meta.duration < 0
        or meta.coverage not in ("Available", "Partial")
        or meta.platform not in PLATFORMS
        or type(meta.endpoint_count) is not int
        or type(meta.verified_count) is not int
        or not 0 <= meta.verified_count <= meta.endpoint_count <= MAX_ROWS
        or type(meta.logical_bytes) is not int
        or not 1 <= meta.logical_bytes <= MAX_CAPTURE_BYTES
    ):
        raise storage.StorageError("Named snapshot metadata is invalid or corrupt.")
    return meta


def _owner(values):
    status, pid, started, name = values
    status = OwnerStatus(status)
    if status == OwnerStatus.VERIFIED:
        if (
            type(pid) is not int
            or not 0 < pid <= 0xFFFFFFFF
            or type(started) is not int
            or started < 0
        ):
            raise ValueError
        if name is not None and (not isinstance(name, str) or len(name) > 96):
            raise ValueError
    elif any(item is not None for item in (pid, started, name)):
        raise ValueError
    return Ownership(status, pid, started, name)


def _binding(values):
    port, protocol, family, address, scope, source_owners = values
    if (
        type(port) is not int
        or not 1 <= port <= 65535
        or protocol not in ("tcp", "udp")
        or family not in (4, 6)
    ):
        raise ValueError
    if (
        not isinstance(address, str)
        or not 0 < len(address) <= 96
        or literal(address) != address
        or not 0 < len(source_owners) <= MAX_ROWS
    ):
        raise ValueError
    current = classify_address(
        address, socket.AF_INET if family == 4 else socket.AF_INET6
    )
    if current != (address, scope) or current[1] == Scope.UNKNOWN:
        raise ValueError
    owners = tuple(sorted((_owner(item) for item in source_owners), key=owner_order))
    return Binding(Key(port, protocol, family, address), Scope(scope), owners)


def decode(meta, payload):
    if meta.version != VERSION or meta.scope != FULL_SCOPE:
        raise IncompatibleSchema(
            "Snapshot schema or scope is unsupported. Use a compatible PortSweep version."
        )
    try:
        if not isinstance(payload, bytes) or len(payload) != meta.logical_bytes:
            raise ValueError
        native, notes, gaps, rows = json.loads(payload)
        boot, network, processes, access = native
        if not all(_token(item, 80) for item in (boot, network, processes)):
            raise ValueError
        if access is not None and (type(access) is not int or access < 0):
            raise ValueError
        if len(notes) > 16 or any(
            not isinstance(note, str) or len(note) > 256 for note in notes
        ):
            raise ValueError
        if gaps is not None:
            if len(gaps) > MAX_ROWS or any(
                type(port) is not int
                or not 1 <= port <= 65535
                or protocol not in ("tcp", "udp")
                for port, protocol in gaps
            ):
                raise ValueError
            gaps = tuple(sorted({(port, protocol) for port, protocol in gaps}))
            if bool(gaps) != (meta.coverage == "Partial"):
                raise ValueError
        if len(rows) != meta.endpoint_count or len(rows) > MAX_ROWS:
            raise ValueError
        bindings = tuple(
            sorted((_binding(row) for row in rows), key=lambda item: item.key)
        )
        if sum(len(binding.owners) for binding in bindings) > MAX_ROWS or len(
            {row.key for row in bindings}
        ) != len(bindings):
            raise ValueError
        if sum(binding.fully_verified for binding in bindings) != meta.verified_count:
            raise ValueError
        if (
            not all(
                math.isfinite(value)
                for value in (meta.started, meta.finished, meta.duration)
            )
            or meta.duration < 0
            or meta.coverage not in ("Available", "Partial")
            or meta.platform not in PLATFORMS
        ):
            raise ValueError
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise storage.StorageError(
            "Named snapshot data is invalid or corrupt."
        ) from exc
    return Snapshot(
        meta, Context(boot, network, processes, access), tuple(notes), bindings, gaps
    )


def lookup(db, name):
    if db is None or storage.schema_version(db) < storage.SNAPSHOT_SCHEMA_VERSION:
        return None
    row = db.execute(
        f"""SELECT {_COLUMNS}, CASE WHEN logical_bytes BETWEEN 1 AND ?
            AND length(snapshot_data)=logical_bytes THEN snapshot_data END
            FROM named_snapshot WHERE name=?""",
        (MAX_CAPTURE_BYTES, name),
    ).fetchone()
    return decode(_summary(row[:-1]), row[-1]) if row is not None else None


def lookup_summary(db, name):
    if db is None or storage.schema_version(db) < storage.SNAPSHOT_SCHEMA_VERSION:
        return None
    row = db.execute(
        f"SELECT {_COLUMNS} FROM named_snapshot WHERE name=?", (name,)
    ).fetchone()
    return _summary(row) if row is not None else None


def delete(db, meta):
    with db:
        return (
            db.execute(
                "DELETE FROM named_snapshot WHERE id=? AND name=?", (meta.id, meta.name)
            ).rowcount
            == 1
        )
