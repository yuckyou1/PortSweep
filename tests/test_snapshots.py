import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from dataclasses import replace
from threading import Barrier
from uuid import uuid4

import pytest
from test_monitor import endpoint as history_endpoint
from test_storage import record

from portsweep import (
    cli,
    network_diff,
    snapshot_cli,
    snapshot_store,
    snapshots,
    storage,
)
from portsweep.inventory import OwnerStatus, Scope
from portsweep.network_diff import Kind
from portsweep.snapshots import (
    Binding,
    Context,
    Key,
    Ownership,
    Snapshot,
    SnapshotSummary,
)

KNOWN = Ownership(OwnerStatus.VERIFIED, 28371, 1784552, "[red]private-tool")
REPLACEMENT = replace(KNOWN, started=KNOWN.started + 1)
UNKNOWN = Ownership(OwnerStatus.DENIED)
CONTEXT = Context("same-boot", None, None, 0)


def binding(address="127.0.0.1", *, port=3000, protocol="tcp", owners=(KNOWN,)):
    from socket import AF_INET, AF_INET6

    from portsweep.inventory import classify_address

    family = 6 if ":" in address else 4
    canonical, scope = classify_address(address, AF_INET6 if family == 6 else AF_INET)
    return Binding(Key(port, protocol, family, canonical), scope, owners)


def fixture(name="before", *rows, context=CONTEXT, visibility="Available"):
    return Snapshot(
        SnapshotSummary(
            uuid4().hex,
            name,
            1_700_000_000,
            1_700_000_001,
            1.0,
            1,
            "win32",
            snapshots.FULL_SCOPE,
            visibility,
            len(rows),
            sum(row.fully_verified for row in rows),
        ),
        context,
        (),
        tuple(sorted(rows, key=lambda row: row.key)),
    )


def save(db, snap):
    return snapshot_store.save(db, snap, snapshot_store.encode(snap))


@pytest.fixture
def state(tmp_path, monkeypatch):
    path = tmp_path / "state" / "history.sqlite3"
    monkeypatch.setattr(snapshot_cli, "_state_path", lambda: path)
    if sys.platform not in ("win32", "linux"):
        # Exercise storage/model/CLI behavior with synthetic local path proof.
        monkeypatch.setattr(snapshot_store, "local_path", lambda _: nullcontext())
    return path


@pytest.mark.parametrize("name", ["a_b-1", "A", "4", "a" * 48])
def test_valid_snapshot_names(name):
    assert snapshots.valid_name(name)


def test_snapshot_commands_fail_before_io_when_local_path_cannot_be_verified(
    tmp_path, monkeypatch, capsys
):
    from portsweep.local_fs import UnsafePath

    def reject(self, path):
        raise UnsafePath("unverified test filesystem")

    path = tmp_path / "never-created" / "history.sqlite3"
    monkeypatch.setattr(snapshot_cli, "_state_path", lambda: path)
    monkeypatch.setattr(snapshot_store.LocalFilesystem, "verify", reject)
    monkeypatch.setattr(snapshots, "capture", lambda _: pytest.fail("collected"))
    assert cli.main(["snapshot", "save", "refused"]) == 1
    assert "verified local state directory" in capsys.readouterr().err
    assert not path.parent.exists()


@pytest.mark.parametrize(
    "name", ["", "a" * 49, "a/b", "a.b", "é", "-name", "x\n", "x\x1b[31m"]
)
def test_invalid_name_refused_before_collection(name, monkeypatch, capsys):
    monkeypatch.setattr(snapshots, "capture", lambda _: pytest.fail("collected"))
    with pytest.raises(SystemExit) as error:
        cli.main(["snapshot", "save", name])
    assert error.value.code == 2
    assert "\x1b" not in capsys.readouterr().err


def test_lifecycle_and_redacted_inspection(state, monkeypatch, capsys):
    def capture(name):
        assert not state.exists() or name in ("site", "Site")
        return fixture(name, binding(owners=(replace(KNOWN, name="[red]\x1b[31mx"),)))

    monkeypatch.setattr(snapshots, "capture", capture)
    assert cli.main(["snapshot", "list"]) == 0 and not state.exists()
    assert "No named snapshots" in capsys.readouterr().out
    assert cli.main(["snapshot", "inspect", "site"]) == 3
    assert "was not found" in capsys.readouterr().err
    assert cli.main(["snapshot", "save", "site"]) == 0
    assert cli.main(["snapshot", "save", "Site"]) == 0
    assert cli.main(["snapshot", "save", "site"]) == 1
    assert "already exists" in capsys.readouterr().err
    assert cli.main(["snapshot", "list"]) == 0
    out = capsys.readouterr().out
    assert "Site" in out and "site" in out and "logical" in out
    assert cli.main(["snapshot", "inspect", "site", "--json"]) == 0
    raw = capsys.readouterr().out
    assert all(
        private not in raw
        for private in ("site", "127.0.0.1", "28371", "1784552", "[red]")
    )
    data = json.loads(raw)
    assert data["schema_version"] == 1 and data["bindings"][0]["port"] == 3000
    assert cli.main(["snapshot", "inspect", "site", "--no-color"]) == 0
    raw = capsys.readouterr().out
    assert r"[red]\x1b[31mx" in raw and "\x1b" not in raw


def test_deletion_requires_explicit_authorization_and_rechecks_id(
    state, monkeypatch, capsys
):
    with storage.open_history(state, write=True, create=True) as db:
        save(db, fixture("before", binding()))
    args = ["snapshot", "delete", "before"]
    assert cli.main([*args, "--dry-run"]) == 0
    assert cli.main(args) == 1 and "explicit confirmation" in capsys.readouterr().err
    monkeypatch.setattr(snapshot_cli, "interactive_terminal", lambda _: True)
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert cli.main(args) == 0 and "cancelled" in capsys.readouterr().out

    def replace_in_prompt(_):
        with storage.open_history(state, write=True) as db:
            snapshot_store.delete(db, snapshot_store.lookup_summary(db, "before"))
            save(db, fixture("before", binding(port=4000)))
        return "yes"

    monkeypatch.setattr("builtins.input", replace_in_prompt)
    assert cli.main(args) == 1 and "changed after" in capsys.readouterr().err
    with storage.open_history(state) as db:
        assert snapshot_store.lookup(db, "before").bindings[0].key.port == 4000
    assert cli.main([*args, "--yes"]) == 0
    assert cli.main([*args, "--yes"]) == 3


@pytest.mark.parametrize("revision", [1, 2])
def test_legacy_schemas_migrate_and_history_prune_preserves_snapshots(state, revision):
    state.parent.mkdir(mode=0o700)
    with closing(sqlite3.connect(state)) as db:
        storage._migrate(db)
        record(db, 50, history_endpoint())
        with db:
            db.execute("DROP TABLE named_snapshot")
            if revision == 1:
                for column in (
                    "clock_changed",
                    "appeared",
                    "disappeared",
                    "scope_changes",
                ):
                    db.execute(f"ALTER TABLE sample DROP COLUMN {column}")
                db.execute("ALTER TABLE session DROP COLUMN trailing_gaps")
            db.execute(f"PRAGMA user_version = {revision}")
    state.chmod(0o600)
    with storage.open_history(state, allow_legacy=True) as db:
        assert storage.schema_version(db) == revision
        assert snapshot_store.list_summaries(db) == ()
        assert storage.database_status(db)["observations"] == 1
    with storage.open_history(state, write=True, create=True) as db:
        assert storage.database_status(db)["observations"] == 1
        assert storage.schema_version(db) == 3
        save(db, fixture("before", binding()))
        plan = storage.preview_prune(db, 200)
        storage.prune(db, plan)
        assert storage.database_status(db)["observations"] == 0
        assert snapshot_store.lookup(db, "before").summary.endpoint_count == 1


def test_interrupted_migration_rolls_back_schema_and_history(state, monkeypatch):
    state.parent.mkdir(mode=0o700)
    with closing(sqlite3.connect(state)) as db:
        storage._migrate(db)
        record(db, 50, history_endpoint())
        with db:
            db.execute("DROP TABLE named_snapshot")
            db.execute("PRAGMA user_version = 2")
    state.chmod(0o600)
    original = storage.MIGRATIONS
    with monkeypatch.context() as patch:
        patch.setattr(
            storage, "MIGRATIONS", original[:2] + ((original[2][0], "INVALID"),)
        )
        with pytest.raises(storage.StorageError):
            with storage.open_history(state, write=True, create=True):
                pytest.fail("opened a partially migrated database")
    with storage.open_history(state) as db:
        assert storage.schema_version(db) == 2
        assert storage.database_status(db)["observations"] == 1
        assert not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='named_snapshot'"
        ).fetchone()
    with storage.open_history(state, write=True, create=True) as db:
        assert storage.schema_version(db) == 3
        assert storage.database_status(db)["observations"] == 1


def test_insert_rollback_capacity_and_corrupt_payload(state, monkeypatch):
    with storage.open_history(state, write=True, create=True) as db:
        with db:
            db.execute(
                "CREATE TRIGGER refuse_snapshot BEFORE INSERT ON named_snapshot BEGIN SELECT raise(ABORT, 'fixture failure'); END"
            )
        with pytest.raises(storage.StorageError), storage.safe_errors():
            save(db, fixture("before", binding()))
        assert snapshot_store.usage(db)["snapshots"] == 0
        with db:
            db.execute("DROP TRIGGER refuse_snapshot")
        save(db, fixture("before", binding()))
        with monkeypatch.context() as patch:
            patch.setattr(snapshot_store, "MAX_SNAPSHOTS", 1)
            with pytest.raises(storage.StorageError, match="capacity"):
                save(db, fixture("after", binding()))
        monkeypatch.setattr(snapshot_store, "MAX_LOGICAL_BYTES", 2)
        with pytest.raises(storage.StorageError, match="capacity"):
            save(db, fixture("after", binding()))
        assert snapshot_store.usage(db)["snapshots"] == 1
        with db:
            db.execute(
                "UPDATE named_snapshot SET snapshot_data=?, logical_bytes=1", (b"x",)
            )
        with pytest.raises(storage.StorageError, match="corrupt"):
            snapshot_store.lookup(db, "before")


def test_concurrent_duplicate_snapshot_has_exactly_one_commit(state):
    with storage.open_history(state, write=True, create=True):
        pass
    gate = Barrier(2)

    def writer(port):
        gate.wait(timeout=5)
        try:
            with storage.open_history(state, write=True) as db:
                save(db, fixture("same", binding(port=port)))
            return True
        except storage.StorageError as exc:
            assert "already exists" in str(exc)
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(writer, (3000, 3001))) == [False, True]
    with storage.open_history(state) as db:
        assert snapshot_store.usage(db)["snapshots"] == 1


def test_bad_snapshot_summary_fails_without_rendering_corrupt_local_values(
    state, capsys
):
    with storage.open_history(state, write=True, create=True) as db:
        save(db, fixture("before", binding()))
        with db:
            db.execute(
                "UPDATE named_snapshot SET name=?",
                (sqlite3.Binary(b"invalid fixture"),),
            )
    assert cli.main(["snapshot", "list"]) == 1
    outcome = capsys.readouterr()
    assert "metadata is invalid or corrupt" in outcome.err
    assert "invalid fixture" not in outcome.out + outcome.err


def test_shared_page_budget_preserves_committed_history_and_snapshots(
    state, monkeypatch
):
    with storage.open_history(state, write=True, create=True) as db:
        record(db, 50, history_endpoint())
        save(db, fixture("before", binding()))
    monkeypatch.setattr(storage, "MAX_BYTES", state.stat().st_size)
    rows = tuple(binding(port=port) for port in range(10000, 12000))
    with pytest.raises(storage.StorageError, match="storage limit"):
        with storage.open_history(state, write=True) as db:
            save(db, fixture("overflow", *rows))
    with storage.open_history(state) as db:
        assert storage.database_status(db)["observations"] == 1
        assert [item.name for item in snapshot_store.list_summaries(db)] == ["before"]
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_capture_refuses_overflow_instead_of_persisting_truncated_view(
    state, monkeypatch, capsys
):
    from test_monitor import snapshot as inventory_fixture

    oversized = replace(
        inventory_fixture(), endpoints=(history_endpoint(),) * (snapshots.MAX_ROWS + 1)
    )
    monkeypatch.setattr(snapshots.inventory, "collect", lambda **_: oversized)
    assert cli.main(["snapshot", "save", "overflow"]) == 1
    assert "exceeds" in capsys.readouterr().err and not state.exists()


def test_exact_binding_keys_and_deterministic_reversal():
    old = fixture(
        "before", binding("fe80::1%2"), binding("::ffff:127.0.0.1"), binding()
    )
    new = fixture(
        "after", binding("fe80::1%3"), binding("127.0.0.1", protocol="udp"), binding()
    )
    result = network_diff.compare(old, new)
    assert result.unchanged == 1
    assert [row.kind for row in result.changes].count(Kind.ADDED) == 2
    assert [row.kind for row in result.changes].count(Kind.MISSING) == 2
    assert network_diff.compare(old, old).unchanged == 3
    assert {
        (row.before if row.before else row.after).key for row in result.changes
    } == {
        (row.before if row.before else row.after).key
        for row in network_diff.compare(new, old).changes
    }
    assert [(row.after or row.before).key for row in result.changes] == sorted(
        (row.after or row.before).key for row in result.changes
    )


@pytest.mark.parametrize(
    ("old", "new", "kind"),
    [
        ((KNOWN,), (REPLACEMENT,), Kind.INSTANCE),
        ((KNOWN,), (KNOWN, replace(KNOWN, pid=28372)), Kind.OWNERS_CHANGED),
        ((KNOWN,), (UNKNOWN,), Kind.OWNER_LOST),
        ((UNKNOWN,), (KNOWN,), Kind.OWNER_FOUND),
        ((KNOWN, UNKNOWN), (REPLACEMENT, UNKNOWN), Kind.UNCERTAIN),
    ],
)
def test_exact_endpoint_owner_changes(old, new, kind):
    result = network_diff.compare(
        fixture("before", binding(owners=old)), fixture("after", binding(owners=new))
    )
    assert [change.kind for change in result.changes] == [kind]


@pytest.mark.parametrize(
    ("before", "after"), [("127.0.0.1", "0.0.0.0"), ("::1", "::"), ("127.0.0.1", "::")]
)
def test_correlates_unique_same_instance_changes(before, after):
    result = network_diff.compare(
        fixture("before", binding(before)), fixture("after", binding(after))
    )
    (change,) = result.changes
    assert change.kind == Kind.BIND_CHANGED
    assert "binding_scope_changed" in change.flags
    assert "new_wildcard_binding" in change.flags
    assert change.after.scope == Scope.WILDCARD


def test_ambiguous_and_incomplete_transitions_stay_separate():
    baseline = fixture("before", binding())
    target = fixture("after", binding("0.0.0.0"), binding("127.0.0.2"))
    result = network_diff.compare(baseline, target)
    assert {row.kind for row in result.changes} == {Kind.ADDED, Kind.MISSING}
    partial = fixture("partial", binding("0.0.0.0"), visibility="Partial")
    for first, second in ((baseline, partial), (partial, baseline)):
        result = network_diff.compare(first, second)
        assert not result.coverage.comparable_visibility
        assert {row.kind for row in result.changes} == {Kind.ADDED, Kind.MISSING}
        assert any(
            row.evidence == "limited_socket_visibility" for row in result.changes
        )


def test_localized_visibility_gap_limits_removals_but_allows_unaffected_rebind():
    baseline = fixture("before", binding(), binding(port=4000))
    target = fixture("after", binding("0.0.0.0"), visibility="Partial")
    target = replace(target, visibility_gaps=((5000, "udp"),))
    result = network_diff.compare(baseline, target)
    assert [row.kind for row in result.changes] == [Kind.BIND_CHANGED, Kind.MISSING]
    assert result.changes[1].evidence == "limited_socket_visibility"
    target = replace(target, visibility_gaps=((3000, "tcp"),))
    assert Kind.BIND_CHANGED not in {
        row.kind for row in network_diff.compare(baseline, target).changes
    }


def test_context_boundaries_for_boot_platform_privilege_and_namespaces():
    def linux(snap, context):
        return replace(
            snap, summary=replace(snap.summary, platform="linux"), context=context
        )

    baseline = fixture("before", binding())
    restarted = fixture("after", binding(), context=replace(CONTEXT, boot="other"))
    result = network_diff.compare(baseline, restarted)
    assert not result.coverage.comparable_identity
    assert [row.kind for row in result.changes] == [Kind.UNCERTAIN]
    privileged = fixture("after", binding(), context=replace(CONTEXT, access=1))
    assert not network_diff.compare(baseline, privileged).coverage.comparable_visibility
    first = replace(CONTEXT, network="one", processes="pid")
    other = replace(first, network="two")
    assert not network_diff.compare(
        linux(baseline, first), linux(restarted, other)
    ).coverage.compatible
    assert not network_diff.compare(
        baseline, linux(restarted, first)
    ).coverage.compatible
    changed_scope = replace(baseline, summary=replace(baseline.summary, scope="tcp"))
    assert not network_diff.compare(baseline, changed_scope).coverage.compatible


def test_saved_diff_is_offline_and_redacted_even_in_narrow_terminals(
    state, monkeypatch, capsys
):
    across = binding("192.0.2.8", owners=(replace(KNOWN, name="[red]\x1b[2J"),))
    with storage.open_history(state, write=True, create=True) as db:
        save(db, fixture("private-before", binding()))
        save(db, fixture("private-target", across))
    monkeypatch.setattr(
        snapshots, "capture", lambda: pytest.fail("collected a saved target")
    )
    args = ["diff", "private-before", "private-target"]
    assert cli.main([*args, "--json"]) == 0
    raw = capsys.readouterr().out
    assert all(
        value not in raw
        for value in (
            "private-before",
            "private-target",
            "192.0.2.8",
            "28371",
            "same-boot",
            "[red]",
        )
    )
    doc = json.loads(raw)
    assert (
        doc["schema_version"] == 1
        and doc["changes"][0]["classification"] == "binding_address_changed"
    )
    assert doc["changes"][0]["after"]["binding_scope"] == "Specific interface"
    monkeypatch.setenv("COLUMNS", "27")
    assert cli.main([*args, "--no-color"]) == 0
    assert "\x1b" not in capsys.readouterr().out
    with storage.open_history(state, write=True) as db, db:
        db.execute("UPDATE named_snapshot SET version=45 WHERE name='private-target'")
    assert cli.main([*args, "--json"]) == 4
    assert "schema or scope" in capsys.readouterr().err


def test_failed_capture_leaves_database_absent(state, monkeypatch, capsys):
    def fail(*args):
        raise snapshots.CaptureError("Socket collection failed.")

    monkeypatch.setattr(snapshots, "capture", fail)
    assert cli.main(["snapshot", "save", "before"]) == 1
    assert "collection failed" in capsys.readouterr().err and not state.exists()


def test_large_snapshot_round_trip_and_one_record_per_change(state):
    baseline = fixture("large", *(binding(port=port) for port in range(10000, 15000)))
    with storage.open_history(state, write=True, create=True) as db:
        save(db, baseline)
        result = snapshot_store.lookup(db, "large")
    assert result.bindings == baseline.bindings
    changed = network_diff.compare(result, fixture("other"))
    assert len(changed.changes) == 5000 and changed.unchanged == 0


@pytest.mark.skipif(
    sys.platform not in ("win32", "linux"),
    reason="native process identity available on Windows and Linux",
)
def test_raw_process_identity_survives_process_metadata_lookups():
    import os

    from portsweep.snapshot_identity import process_start

    start = process_start(os.getpid())
    assert isinstance(start, int) and start > 0
    assert process_start(os.getpid()) == start
