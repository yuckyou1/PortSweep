"""Named snapshot commands and redacted diff presentation."""

import json

from rich.text import Text

from portsweep import network_diff, snapshot_store, snapshots, storage
from portsweep.history_cli import _state_path
from portsweep.network_diff import Kind
from portsweep.output import interactive_terminal, literal, memory
from portsweep.reports import timestamp

JSON_VERSION = 1
LIMITATIONS = (
    "Process and socket metadata are collected over a time window.",
    "Local observations do not establish external reachability or explain why a listener changed.",
)
LABELS = {
    Kind.ADDED: "Newly observed",
    Kind.MISSING: "Not observed in target",
    Kind.INSTANCE: "Process instance changed",
    Kind.OWNERS_CHANGED: "Verified owners changed",
    Kind.BIND_CHANGED: "Binding address changed",
    Kind.OWNER_LOST: "Ownership became unavailable",
    Kind.OWNER_FOUND: "Ownership became available",
    Kind.UNCERTAIN: "Owner comparison inconclusive",
}


class MissingSnapshot(Exception):
    """A named snapshot does not exist."""


def metadata(meta):
    return {
        "source": "current" if meta.name is None else "saved",
        "snapshot_schema_version": meta.version,
        "capture_started_at": timestamp(meta.started),
        "capture_completed_at": timestamp(meta.finished),
        "duration_seconds": meta.duration,
        "platform": meta.platform,
        "scope": meta.scope,
        "visibility": meta.coverage.lower(),
        "endpoint_count": meta.endpoint_count,
        "fully_verified_bindings": meta.verified_count,
        "logical_bytes": meta.logical_bytes if meta.name is not None else None,
    }


def endpoint(binding):
    if binding is None:
        return None
    return {
        "port": binding.key.port,
        "protocol": binding.key.protocol,
        "ip_version": binding.key.family,
        "binding_scope": binding.scope,
        "observed_owner_rows": len(binding.owners),
        "verified_owner_rows": sum(
            owner.identity is not None for owner in binding.owners
        ),
        "owner_statuses": sorted({owner.status for owner in binding.owners}),
    }


def diff_document(baseline, target, result):
    coverage = result.coverage
    return {
        "schema_version": JSON_VERSION,
        "local_identifiers_included": False,
        "baseline": metadata(baseline.summary),
        "target": metadata(target.summary),
        "compatible": coverage.compatible,
        "coverage": {
            "comparable_socket_visibility": coverage.comparable_visibility,
            "comparable_process_identity": coverage.comparable_identity,
            "baseline_notes": snapshots.public_notes(baseline.notes),
            "target_notes": snapshots.public_notes(target.notes),
        },
        "changes": [
            {
                "classification": change.kind,
                "evidence": change.evidence,
                "flags": list(change.flags),
                "before": endpoint(change.before),
                "after": endpoint(change.after),
            }
            for change in result.changes
        ],
        "summary": network_diff.summary(result),
        "limitations": [*coverage.limitations, *LIMITATIONS],
    }


def _write_json(console, **fields):
    print(
        json.dumps(fields, ensure_ascii=True, allow_nan=False, indent=2),
        file=console.file,
    )


def _address(key):
    address = literal(key.address)
    return f"[{address}]:{key.port}" if key.family == 6 else f"{address}:{key.port}"


def _title(meta):
    return literal(meta.name) if meta.name is not None else "current inventory"


def _owner_labels(binding):
    rows = []
    for owner in binding.owners[:3]:
        if owner.identity is None:
            rows.append(str(owner.status))
        else:
            name = literal(owner.name) if owner.name else "process"
            rows.append(f"{name} (PID {owner.pid})")
    if len(binding.owners) > 3:
        rows.append(f"+{len(binding.owners) - 3} owner rows")
    return ", ".join(rows)


def render_diff(console, baseline, target, result, *, compact):
    console.print(
        Text(
            f"Comparing {_title(baseline.summary)} -> {_title(target.summary)}",
            style="bold",
        )
    )
    if not result.coverage.compatible:
        console.print(
            Text(f"Incompatible comparison. {' '.join(result.coverage.limitations)}")
        )
        return
    console.print(
        Text(
            f"Socket visibility: {baseline.summary.coverage.lower()} -> {target.summary.coverage.lower()}."
        )
    )
    notes = dict.fromkeys(
        (*result.coverage.limitations, *baseline.notes, *target.notes)
    )
    for note in notes:
        console.print(Text(literal(note)))
    for change in result.changes:
        binding = change.after or change.before
        label = LABELS[change.kind]
        if "binding_scope_changed" in change.flags:
            label = "Binding scope changed"
        if "new_wildcard_binding" in change.flags:
            label += " / newly observed wildcard"
        if change.kind == Kind.MISSING and not result.coverage.comparable_visibility:
            label += " / limited visibility"
        console.print(Text(f"{binding.key.port}/{binding.key.protocol}  {label}"))
        if not compact:
            if change.before and change.after and change.before.key != change.after.key:
                console.print(
                    Text(
                        f"  {_address(change.before.key)} -> {_address(change.after.key)}"
                    )
                )
            else:
                console.print(Text(f"  {_address(binding.key)}"))
            if change.before and change.after and change.kind != Kind.BIND_CHANGED:
                console.print(
                    Text(
                        f"  {_owner_labels(change.before)} -> {_owner_labels(change.after)}"
                    )
                )
            else:
                console.print(Text(f"  {_owner_labels(binding)}"))
    if any("new_wildcard_binding" in change.flags for change in result.changes):
        console.print("Reachability depends on socket behavior, firewall, and routing.")
    if not result.changes:
        console.print("No observed changes.")
    totals = network_diff.summary(result)
    console.print(
        Text(
            f"{totals['added']} added / {totals['changed']} changed / {totals['not_observed']} not observed / "
            f"{totals['inconclusive_ownership']} owner comparisons inconclusive / {totals['unchanged']} unchanged"
        )
    )


def _summary_line(console, meta):
    console.print(
        Text(
            f"{_title(meta)}  {timestamp(meta.started) or 'Unknown time'}  "
            f"{meta.endpoint_count} bindings / {meta.verified_count} fully verified / "
            f"{meta.coverage.lower()} visibility / {memory(meta.logical_bytes)} logical"
        )
    )


def _require(found, name):
    if found is None:
        raise MissingSnapshot(
            f"Snapshot '{name}' was not found. Use snapshot list to view saved names."
        )
    return found


def _delete(console, path, args):
    identity = storage.file_identity(path)
    with storage.open_history(
        path, expected_identity=identity, allow_legacy=True
    ) as db:
        meta = _require(snapshot_store.lookup_summary(db, args.name), args.name)
    _summary_line(console, meta)
    if args.dry_run:
        return 0
    if not args.yes:
        if not interactive_terminal(console):
            raise storage.StorageError(
                "Snapshot deletion requires explicit confirmation. Use --yes to authorize deletion."
            )
        try:
            confirmed = input("Type yes to delete this snapshot: ").strip() == "yes"
        except (KeyboardInterrupt, EOFError):
            confirmed = False
        if not confirmed:
            console.print("Snapshot deletion cancelled.")
            return 0
    if identity is None or not identity[1]:
        raise storage.StorageError(
            "This filesystem cannot verify the database identity for deletion."
        )
    with storage.open_history(path, write=True, expected_identity=identity) as db:
        if db is None or not snapshot_store.delete(db, meta):
            raise storage.StorageError(
                "The snapshot changed after the preview. Review and authorize again."
            )
    console.print("Snapshot deleted. SQLite can reuse freed pages.")
    return 0


def _snapshot(console, args, path):
    if args.snapshot_action == "save":
        snapshot = snapshots.capture(args.name)
        payload = snapshot_store.encode(snapshot)
        with storage.open_history(path, write=True, create=True) as db:
            _summary_line(console, snapshot_store.save(db, snapshot, payload))
        for note in snapshot.notes:
            console.print(Text(literal(note)))
        return 0
    if args.snapshot_action == "delete":
        return _delete(console, path, args)
    with storage.open_history(path, allow_legacy=True) as db:
        if args.snapshot_action == "list":
            listing = snapshot_store.list_summaries(db)
            if not listing:
                console.print(
                    "No named snapshots. Use snapshot save NAME to capture one."
                )
            for meta in listing:
                _summary_line(console, meta)
            return 0
        snapshot = _require(snapshot_store.lookup(db, args.name), args.name)
    if args.json:
        _write_json(
            console,
            schema_version=JSON_VERSION,
            local_identifiers_included=False,
            snapshot=metadata(snapshot.summary),
            bindings=[endpoint(binding) for binding in snapshot.bindings],
            limitations=[*snapshots.public_notes(snapshot.notes), *LIMITATIONS],
        )
    else:
        _summary_line(console, snapshot.summary)
        for item in snapshot.bindings:
            console.print(
                Text(
                    f"{item.key.protocol.upper()} {_address(item.key)} / {item.scope} / {_owner_labels(item)}"
                )
            )
        for note in snapshot.notes:
            console.print(Text(literal(note)))
    return 0


def _diff(console, args, path):
    with storage.open_history(path, allow_legacy=True) as db:
        if db is not None:
            db.execute("BEGIN")
        baseline = _require(snapshot_store.lookup(db, args.baseline), args.baseline)
        target = (
            _require(snapshot_store.lookup(db, args.target), args.target)
            if args.target
            else None
        )
    if target is None:
        target = snapshots.capture()
    result = network_diff.compare(baseline, target)
    if args.json:
        _write_json(console, **diff_document(baseline, target, result))
    else:
        render_diff(console, baseline, target, result, compact=args.compact)
    if not result.coverage.compatible:
        return 4
    if not result.coverage.comparable_visibility or any(
        change.kind == Kind.UNCERTAIN for change in result.changes
    ):
        return 5
    return 0


def run(console, stderr, args):
    try:
        path = _state_path()
        with snapshot_store.local_path(path):
            if args.command == "diff":
                return _diff(console, args, path)
            return _snapshot(console, args, path)
    except MissingSnapshot as exc:
        stderr.print(Text(str(exc)))
        return 3
    except snapshot_store.IncompatibleSchema as exc:
        stderr.print(Text(str(exc)))
        return 4
    except (storage.StorageError, snapshots.CaptureError) as exc:
        stderr.print(Text(str(exc)))
        return 1
    except KeyboardInterrupt:
        stderr.print("Interrupted.")
        return 130
