import os
import socket
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from threading import Barrier

import pytest
from test_monitor import FakeClock, endpoint, snapshot

from portsweep import storage
from portsweep.monitor import Finish, Sample


def record(db, utc, row=None, *, activity=0, coverage="Available"):
    run = storage.start_session(db, utc, 2, "all")
    inventory = replace(
        snapshot(row, coverage=coverage),
        observed=utc,
        activity={row: activity} if row else {},
    )
    storage.write_sample(db, run, Sample(0, utc, 0, 0.02, 0, False, inventory))
    storage.finish_session(db, run, Finish(utc + 1, 1, 0, "completed"))
    return run


def test_reads_do_not_create_storage(tmp_path):
    path = tmp_path / "nested" / "db.sqlite3"
    with storage.open_history(path) as db:
        assert db is None
    assert not path.parent.exists()


@pytest.mark.skipif(sys.platform == "darwin", reason="verified local directory backend")
def test_history_rejects_nested_directory_alias_before_creating_database(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "state").mkdir(mode=0o700)
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("environment does not permit directory symlinks")
    with pytest.raises(storage.StorageError, match="verified local directory"):
        with storage.open_history(
            alias / "state" / "history.sqlite3", write=True, create=True
        ):
            pytest.fail("a linked ancestor was accepted")
    assert not (real / "state" / "history.sqlite3").exists()


def test_recording_migrates_version_one(tmp_path):
    path = tmp_path / "db.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        for statement in storage.MIGRATIONS[0]:
            db.execute(statement)
        db.execute(f"PRAGMA application_id={storage.APPLICATION_ID}")
        db.execute("PRAGMA user_version=1")
        run = storage.start_session(db, 100, 2, "all")
        db.execute(
            """INSERT INTO sample(session_id, slot, utc, elapsed, collection, coverage, notes, skipped)
                      VALUES (?, 0, 100, 0, 0, 'Failed', '', 0)""",
            (run,),
        )

    path.chmod(0o600)
    with pytest.raises(storage.StorageError, match="schema differs"):
        with storage.open_history(path):
            pass
    with storage.open_history(path, write=True, create=True) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == storage.SCHEMA_VERSION
        assert tuple(
            db.execute(
                "SELECT coverage, clock_changed, appeared FROM sample"
            ).fetchone()
        ) == ("Failed", 0, None)


def test_history_distinguishes_restart_and_keeps_failed_slots_and_no_private_metadata(
    tmp_path,
):
    path = tmp_path / "db.sqlite3"
    now = FakeClock.wall
    with storage.open_history(path, write=True, create=True) as db:
        first = endpoint()
        later = endpoint(first.process.created + 5)
        run = storage.start_session(db, now, 2, "all")
        for slot, row, signal, coverage in [
            (0, first, 3, "Available"),
            (1, None, None, "Failed"),
            (2, first, 0, "Available"),
            (4, later, 0, "Available"),
        ]:
            utc = now + slot * 2
            snap = replace(
                snapshot(row, coverage=coverage),
                observed=utc,
                activity={row: signal} if row else {},
            )
            storage.write_sample(
                db, run, Sample(slot, utc, slot * 2, 0.01, int(slot == 4), False, snap)
            )
        storage.finish_session(db, run, Finish(now + 9, 9, 2, "interrupted"))
        record(db, now + 10, endpoint(protocol="udp", port=9000), activity=4)
    with storage.open_history(path) as db:
        selected = list(storage.summaries(db, now, 5432))
        assert len(selected) == 2
        assert [row["samples"] for row in selected] == [2, 1]
        assert [row["created"] for row in selected] == [
            first.process.created,
            later.process.created,
        ]
        assert [row["hits"] for row in selected] == [1, 0]
        assert selected[0]["slots"] == 3 and selected[0]["eligible"] == 2
        assert storage.coverage_summary(db, now)["failed"] == 1
        assert storage.coverage_summary(db, now)["skipped"] == 1
        assert storage.coverage_summary(db, now)["trailing"] == 2
        assert storage.database_status(db)["observations"] == 4
        (udp,) = storage.summaries(db, now, 9000)
        assert udp["eligible"] == 0 and udp["last_hit"] is None
        dump = "\n".join(db.iterdump())
        assert "sensitive path" not in dump and "sensitive account" not in dump
        assert not any(
            field in dump
            for field in ("peer_address", "remote_ip", "payload", "cmdline", "rss")
        )
        assert list(storage.summaries(db, now + 1, 5432))[0]["samples"] == 1


def test_failed_sample_transaction_rolls_back_all_rows(tmp_path):
    path = tmp_path / "db.sqlite3"
    with storage.open_history(path, write=True, create=True) as db:
        run_id = storage.start_session(db, FakeClock.wall, 2, "all")
        row = endpoint()
        invalid = replace(snapshot(row), endpoints=(row, row))
        with pytest.raises(sqlite3.IntegrityError):
            storage.write_sample(
                db, run_id, Sample(0, FakeClock.wall, 0, 0, 0, False, invalid)
            )
        assert storage.database_status(db)["samples"] == 0
        assert db.execute("SELECT count(*) FROM endpoint").fetchone()[0] == 0
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_concurrent_creation_reading_and_busy_error(tmp_path, monkeypatch):
    path = tmp_path / "db.sqlite3"
    barrier = Barrier(2)

    def create_record():
        barrier.wait(timeout=3)
        with storage.open_history(path, write=True, create=True) as db:
            return record(db, FakeClock.wall, endpoint())

    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(create_record) for _ in range(2)]
        assert len({job.result(timeout=5) for job in jobs}) == 2
    monkeypatch.setattr(storage, "BUSY_SECONDS", 0.01)
    with storage.open_history(path, write=True) as db:
        db.execute("BEGIN IMMEDIATE")
        with storage.open_history(path) as reader:
            assert storage.database_status(reader)["sessions"] == 2
        with pytest.raises(storage.StorageError, match="busy"):
            with storage.open_history(path, write=True) as competing:
                record(competing, FakeClock.wall, endpoint())
        db.rollback()


@pytest.mark.parametrize("corrupt", [True, False])
def test_corrupt_or_unrelated_database_is_unchanged(tmp_path, corrupt):
    path = tmp_path / "db.sqlite3"
    if corrupt:
        path.write_bytes(b"This file is not a database." * 10)
    else:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE unrelated(item)")
    path.chmod(0o600)
    original = path.read_bytes()
    with pytest.raises(storage.StorageError, match="corrupt|another application"):
        with storage.open_history(path, write=True, create=True):
            pass
    assert path.read_bytes() == original


def test_capacity_preserves_history_and_rolls_back_full_sample(tmp_path, monkeypatch):
    path = tmp_path / "db.sqlite3"
    with storage.open_history(path, write=True, create=True) as db:
        record(db, FakeClock.wall, endpoint())
    size = path.stat().st_size
    monkeypatch.setattr(storage, "MAX_BYTES", size)
    with pytest.raises(storage.StorageError, match="storage limit"):
        with storage.open_history(path, write=True, create=True) as db:
            run_id = storage.start_session(db, FakeClock.wall, 2, "all")
            rows = tuple(endpoint(port=port) for port in range(10000, 13000))
            large = replace(snapshot(), endpoints=rows)
            storage.write_sample(
                db, run_id, Sample(0, FakeClock.wall, 0, 0, 0, False, large)
            )
    with storage.open_history(path) as db:
        assert storage.database_status(db)["observations"] == 1
    assert path.stat().st_size <= size


def test_pruning_keeps_new_rows_and_preserves_open_sessions(tmp_path):
    path = tmp_path / "db.sqlite3"
    with storage.open_history(path, write=True, create=True) as db:
        record(db, 100, endpoint())
        record(db, 300, endpoint())
        current = storage.start_session(db, 100, 2, "all")
        plan = storage.preview_prune(db, 200)
        assert (plan.samples, plan.observations, plan.sessions) == (1, 1, 1)
        record(db, 100, endpoint(port=4321))
        storage.prune(db, plan)
        assert storage.database_status(db)["observations"] == 2
        assert storage.database_status(db)["unfinalized"] == 1
        assert (
            db.execute("SELECT status FROM session WHERE id=?", (current,)).fetchone()[
                0
            ]
            == "open"
        )
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_stale_prune_plan_aborts(tmp_path):
    path = tmp_path / "db.sqlite3"
    with storage.open_history(path, write=True, create=True) as db:
        record(db, 100, endpoint())
        plan = storage.preview_prune(db, 200)
        storage.prune(db, plan)
        with pytest.raises(storage.StorageError, match="fresh prune preview"):
            storage.prune(db, plan)


def test_prune_rejects_replaced_database_with_same_counts(tmp_path):
    approved, replacement = (
        tmp_path / name for name in ("approved.sqlite3", "replacement.sqlite3")
    )
    for path in (approved, replacement):
        with storage.open_history(path, write=True, create=True) as db:
            record(db, 100, endpoint())
    with storage.open_history(approved) as db:
        plan = storage.preview_prune(db, 200)
        identity = storage.file_identity(approved)
    os.replace(replacement, approved)
    with storage.open_history(approved) as db:
        assert storage.preview_prune(db, 200) == plan
    with pytest.raises(storage.StorageError, match="changed after the preview"):
        with storage.open_history(approved, write=True, expected_identity=identity):
            pytest.fail("replacement database reached the write path")
    with storage.open_history(approved) as db:
        assert storage.database_status(db)["observations"] == 1


@pytest.mark.parametrize("suffix", ["", "-journal", "-wal", "-shm"])
def test_history_rejects_hardlinked_files(tmp_path, suffix):
    path = tmp_path / "db.sqlite3"
    with storage.open_history(path, write=True, create=True):
        pass
    unrelated = tmp_path / "sentinel"
    unrelated.write_bytes(b"synthetic data")
    unrelated.chmod(0o600)
    linked = path.with_name(path.name + suffix)
    if not suffix:
        path.unlink()
    os.link(unrelated, linked)
    with pytest.raises(storage.StorageError, match="regular, unlinked"):
        with storage.open_history(path, write=True, create=True):
            pytest.fail("linked file reached SQLite")
    assert unrelated.read_bytes() == b"synthetic data"


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_history_rejects_existing_nonprivate_directory(tmp_path):
    directory = tmp_path / "shared"
    directory.mkdir(mode=0o755)
    path = directory / "history.sqlite3"
    with pytest.raises(storage.StorageError, match="be private"):
        with storage.open_history(path, create=True, write=True):
            pytest.fail("history creation reached nonprivate directory")
    assert not path.exists()


def test_mapped_ipv6_dotted_history_identity_is_reused(tmp_path):
    path = tmp_path / "history.sqlite3"
    row = replace(endpoint(), family=socket.AF_INET6, address="::ffff:127.0.0.1")
    with storage.open_history(path, write=True, create=True) as db:
        record(db, FakeClock.wall, row)
        record(db, FakeClock.wall + 1, replace(row, address="::ffff:7f00:1"))
        (history,) = storage.summaries(db, 0, row.port)
        assert history["samples"] == 2
