"""Bounded, local SQLite recording and history queries."""

import os
import socket
import stat
import sys
from contextlib import ExitStack, closing, contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path

from portsweep.inventory import Endpoint, mapped_dotted_alias
from portsweep.local_fs import LocalFilesystem
from portsweep.monitor import Finish, Sample
from portsweep.paths import ordinary_windows_path

try:
    import sqlite3
except ImportError:
    sqlite3 = None

APPLICATION_ID = 0x50535750
MAX_BYTES = 64 * 1024 * 1024
RETENTION_DAYS = 30
BUSY_SECONDS = 1
HISTORY_SCHEMA_VERSION = 2
SNAPSHOT_SCHEMA_VERSION = 3
MIGRATIONS = (
    (
        """CREATE TABLE session (
            id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL NOT NULL, ended REAL,
            interval REAL NOT NULL, elapsed REAL, status TEXT NOT NULL, filters TEXT NOT NULL
        )""",
        """CREATE TABLE sample (
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL
              REFERENCES session(id) ON DELETE CASCADE,
            slot INTEGER NOT NULL, utc REAL NOT NULL, elapsed REAL NOT NULL,
            collection REAL NOT NULL, coverage TEXT NOT NULL, notes TEXT NOT NULL,
            skipped INTEGER NOT NULL, UNIQUE (session_id, slot)
        )""",
        "CREATE INDEX sample_time ON sample(utc)",
        """CREATE TABLE process_instance (
            id INTEGER PRIMARY KEY, pid INTEGER NOT NULL, created REAL NOT NULL, name TEXT,
            UNIQUE (pid, created)
        )""",
        """CREATE TABLE endpoint (
            id INTEGER PRIMARY KEY, protocol TEXT NOT NULL, family INTEGER NOT NULL,
            address TEXT NOT NULL, port INTEGER NOT NULL, scope TEXT NOT NULL, pid INTEGER,
            process_id INTEGER REFERENCES process_instance(id),
            unresolved_session INTEGER REFERENCES session(id)
        )""",
        """CREATE UNIQUE INDEX endpoint_identity ON endpoint (
            protocol, family, address, port, coalesce(pid, 0), coalesce(process_id, 0),
            coalesce(unresolved_session, 0)
        )""",
        "CREATE INDEX endpoint_port ON endpoint(port)",
        "CREATE INDEX endpoint_process ON endpoint(process_id)",
        """CREATE TABLE observation (
            sample_id INTEGER NOT NULL REFERENCES sample(id) ON DELETE CASCADE,
            endpoint_id INTEGER NOT NULL REFERENCES endpoint(id),
            owner_status TEXT NOT NULL, activity INTEGER CHECK (activity IN (0, 1)),
            PRIMARY KEY (sample_id, endpoint_id)
        ) WITHOUT ROWID""",
        "CREATE INDEX observation_endpoint ON observation(endpoint_id, sample_id)",
    ),
    (
        "ALTER TABLE sample ADD COLUMN clock_changed INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE sample ADD COLUMN appeared INTEGER",
        "ALTER TABLE sample ADD COLUMN disappeared INTEGER",
        "ALTER TABLE sample ADD COLUMN scope_changes INTEGER",
        "ALTER TABLE session ADD COLUMN trailing_gaps INTEGER NOT NULL DEFAULT 0",
    ),
    (
        """CREATE TABLE named_snapshot (
            id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL UNIQUE COLLATE BINARY,
            started REAL NOT NULL, finished REAL NOT NULL, duration REAL NOT NULL,
            version INTEGER NOT NULL, platform TEXT NOT NULL, scope TEXT NOT NULL,
            coverage TEXT NOT NULL, endpoint_count INTEGER NOT NULL,
            verified_count INTEGER NOT NULL, logical_bytes INTEGER NOT NULL,
            snapshot_data BLOB NOT NULL CHECK(length(snapshot_data) = logical_bytes)
        )""",
        "CREATE INDEX named_snapshot_capture ON named_snapshot(started DESC, name)",
    ),
)
SCHEMA_VERSION = len(MIGRATIONS)


class StorageError(Exception):
    """An actionable storage failure without underlying SQL data."""


@contextmanager
def safe_errors():
    try:
        yield
    except sqlite3.Error as exc:
        code = (getattr(exc, "sqlite_errorcode", 0) or 0) & 0xFF
        if code in (sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_BUSY):
            message = (
                "History database is busy. Retry when the other operation finishes."
            )
        elif code == sqlite3.SQLITE_FULL:
            message = "Local storage limit or disk capacity reached. Review storage status, then prune history or delete a named snapshot explicitly."
        elif code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            message = "History database appears corrupt or is not a SQLite database."
        else:
            message = "History database operation failed. Check the path, permissions, and schema."
        raise StorageError(message) from exc
    except OSError as exc:
        raise StorageError(
            "History path is inaccessible. Check the per-user data directory."
        ) from exc


def schema_version(db) -> int:
    return db.execute("PRAGMA user_version").fetchone()[0]


def _application(db) -> int:
    return db.execute("PRAGMA application_id").fetchone()[0]


def _migrate(db):
    with db:
        db.execute("BEGIN IMMEDIATE")
        version, app_id = schema_version(db), _application(db)
        if app_id != APPLICATION_ID:
            if (
                app_id
                or version
                or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
            ):
                raise StorageError(
                    "The history path contains a database owned by another application."
                )
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        if version > SCHEMA_VERSION:
            raise StorageError(
                "History schema is newer than this version of PortSweep."
            )
        for revision, statements in enumerate(MIGRATIONS[version:], version + 1):
            for sql in statements:
                db.execute(sql)
            db.execute(f"PRAGMA user_version = {revision}")


def _metadata(path: Path, *, directory: bool = False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    reparse = bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )
    valid_type = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if reparse or not valid_type or (not directory and info.st_nlink != 1):
        raise StorageError(
            "History requires an ordinary directory and regular, unlinked database files."
        )
    if os.name != "nt" and (info.st_uid != os.geteuid() or info.st_mode & 0o077):
        raise StorageError(
            "History directory and files must belong to the current user and be private."
        )
    return info


def file_identity(path: Path) -> tuple[int, int] | None:
    if sqlite3 is None:
        raise StorageError("This Python installation has no SQLite support.")
    with safe_errors():
        if os.name == "nt" and not ordinary_windows_path(path):
            raise StorageError("History requires an ordinary local path.")
        if _metadata(path.parent, directory=True) is None:
            return None
        info = _metadata(path)
        return (info.st_dev, info.st_ino) if info is not None else None


@contextmanager
def local_state_path(path):
    """Verify and hold the closest existing local state-directory chain."""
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
            raise StorageError(
                "PortSweep state requires a verified local directory. Check the path and filesystem."
            ) from exc
        yield


@contextmanager
def open_history(
    path: Path,
    *,
    write: bool = False,
    create: bool = False,
    expected_identity: tuple[int, int] | None = None,
    allow_legacy: bool = False,
):
    """Open read-only by default. Recording and snapshot saving may create it."""
    if sqlite3 is None:
        raise StorageError("This Python installation has no SQLite support.")
    path = path.absolute()
    guard = (
        local_state_path(path)
        if sys.platform == "win32" or sys.platform.startswith("linux")
        else nullcontext()
    )
    with safe_errors(), guard:
        identity = file_identity(path)
        if expected_identity is not None and identity != expected_identity:
            raise StorageError(
                "History database changed after the preview. Review and authorize again."
            )
        if create:
            if identity is None:
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                _metadata(path.parent, directory=True)
                try:
                    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                except FileExistsError:
                    pass
                else:
                    os.close(fd)
                identity = file_identity(path)
        elif identity is None:
            yield None
            return
        for suffix in ("-journal", "-wal", "-shm"):
            _metadata(path.with_name(path.name + suffix))
        mode = "rw" if write else "ro"
        uri = f"{path.absolute().as_uri()}?mode={mode}"
        with closing(sqlite3.connect(uri, uri=True, timeout=BUSY_SECONDS)) as db:
            if file_identity(path) != identity:
                raise StorageError(
                    "History database changed while it was being opened."
                )
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA trusted_schema = OFF")
            if not write:
                db.execute("PRAGMA query_only = ON")
            if write:
                page_size = db.execute("PRAGMA page_size").fetchone()[0]
                db.execute(f"PRAGMA max_page_count = {max(1, MAX_BYTES // page_size)}")
                if create:
                    _migrate(db)
            if _application(db) != APPLICATION_ID:
                raise StorageError(
                    "The history path does not contain a PortSweep database."
                )
            version = schema_version(db)
            supported = version in (HISTORY_SCHEMA_VERSION, SCHEMA_VERSION)
            if not supported and not (allow_legacy and 0 < version < SCHEMA_VERSION):
                raise StorageError(
                    "History schema differs from this version. A recorded watch or snapshot save can upgrade older databases."
                )
            yield db


def start_session(db, utc, interval, filters) -> int:
    with db:
        return db.execute(
            "INSERT INTO session(started, interval, filters, status) VALUES (?, ?, ?, 'open')",
            (utc, interval, filters),
        ).lastrowid


def finish_session(db, session_id: int, result: Finish):
    with db:
        db.execute(
            "UPDATE session SET ended=?, elapsed=?, status=?, trailing_gaps=? WHERE id=?",
            (
                result.utc,
                result.elapsed,
                result.status,
                result.trailing_gaps,
                session_id,
            ),
        )


def _endpoint_id(db, session_id: int, row: Endpoint, owners) -> int:
    process_id = None
    if (process := row.process) is not None:
        key = (process.pid, process.created)
        if key not in owners:
            existing = db.execute(
                "SELECT id FROM process_instance WHERE pid=? AND created=?", key
            ).fetchone()
            owners[key] = (
                existing[0]
                if existing
                else db.execute(
                    "INSERT INTO process_instance(pid, created, name) VALUES (?, ?, ?)",
                    (*key, process.name[:256] if process.name else None),
                ).lastrowid
            )
        process_id = owners[key]
    values = (
        row.protocol,
        4 if row.family == socket.AF_INET else 6,
        row.address,
        row.port,
        row.scope,
        row.pid,
        process_id,
        session_id if process_id is None else None,
    )
    find_endpoint = """SELECT id FROM endpoint WHERE protocol=? AND family=? AND address=? AND port=?
           AND coalesce(pid, 0)=coalesce(?, 0) AND coalesce(process_id, 0)=coalesce(?, 0)
           AND coalesce(unresolved_session, 0)=coalesce(?, 0)"""
    existing = db.execute(find_endpoint, (*values[:4], *values[5:])).fetchone()
    if not existing and row.family == socket.AF_INET6:
        alias = mapped_dotted_alias(row.address)
        if alias and alias != row.address:
            existing = db.execute(
                find_endpoint, (*values[:2], alias, values[3], *values[5:])
            ).fetchone()
    if existing:
        return existing[0]
    return db.execute(
        """INSERT INTO endpoint(protocol, family, address, port, scope, pid, process_id,
                                unresolved_session)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        values,
    ).lastrowid


def write_sample(db, session_id: int, sample: Sample):
    """Commit coverage and all rows for a slot together."""
    snapshot = sample.inventory
    with db:
        sample_id = db.execute(
            """INSERT INTO sample(session_id, slot, utc, elapsed, collection, coverage, notes,
                                  skipped, clock_changed, appeared, disappeared, scope_changes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                session_id,
                sample.slot,
                sample.utc,
                sample.elapsed,
                sample.collection,
                snapshot.coverage,
                "; ".join(snapshot.notes),
                sample.skipped,
                sample.clock_changed,
                sample.appeared if sample.comparable else None,
                sample.disappeared if sample.comparable else None,
                sample.scope_changes if sample.comparable else None,
            ),
        ).lastrowid
        # The sample INSERT holds the writer transaction while identities are looked up.
        owners = {}
        observations = []
        for row in snapshot.endpoints:
            match = sample.activity(row)
            observations.append(
                (
                    sample_id,
                    _endpoint_id(db, session_id, row, owners),
                    row.owner.status,
                    None if match is None or row.protocol == "udp" else int(match > 0),
                ),
            )
        db.executemany(
            """INSERT INTO observation(sample_id, endpoint_id, owner_status, activity)
               VALUES (?, ?, ?, ?)""",
            observations,
        )


def database_status(db):
    return db.execute(
        """SELECT (SELECT count(*) FROM session) AS sessions,
                  (SELECT count(*) FROM session WHERE status='open') AS unfinalized,
                  (SELECT count(*) FROM observation) AS observations,
                  (SELECT count(*) FROM sample) AS samples,
                  (SELECT min(s.utc) FROM sample s JOIN observation o ON s.id=o.sample_id) AS oldest,
                  (SELECT max(s.utc) FROM sample s JOIN observation o ON s.id=o.sample_id) AS newest,
                  (SELECT freelist_count * page_size
                   FROM pragma_freelist_count(), pragma_page_size()) AS reusable"""
    ).fetchone()


def summaries(db, cutoff: float, port: int | None):
    port_clause = (
        "AND o.endpoint_id IN (SELECT id FROM endpoint WHERE port=?)"
        if port is not None
        else ""
    )
    parameters = (cutoff, port) if port is not None else (cutoff,)
    return db.execute(
        f"""WITH selected AS (
               SELECT o.endpoint_id, o.activity, o.owner_status, s.session_id, s.slot,
                      s.elapsed, s.utc, s.clock_changed
               FROM observation o JOIN sample s ON s.id=o.sample_id
               WHERE s.utc >= ? {port_clause}
           ), windows AS (
               SELECT endpoint_id, max(slot)-min(slot)+1 AS slots, max(elapsed)-min(elapsed) AS span
               FROM selected GROUP BY endpoint_id, session_id
           ), coverage AS (
               SELECT endpoint_id, sum(slots) AS slots, sum(span) AS span
               FROM windows GROUP BY endpoint_id
           )
           SELECT e.protocol, e.family, e.address, e.port, e.scope, e.pid, p.created, p.name,
                  e.unresolved_session, min(s.utc) AS first, max(s.utc) AS last,
                  count(*) AS samples, count(DISTINCT s.session_id) AS sessions,
                  count(s.activity) AS eligible, sum(s.activity=1) AS hits,
                  max(CASE WHEN s.activity=1 THEN s.utc END) AS last_hit,
                  max(CASE WHEN s.clock_changed=0 THEN s.utc-p.created END) AS lifetime,
                  group_concat(DISTINCT s.owner_status) AS owner_statuses, c.slots, c.span
           FROM selected s JOIN endpoint e ON e.id=s.endpoint_id JOIN coverage c ON c.endpoint_id=e.id
           LEFT JOIN process_instance p ON p.id=e.process_id
           GROUP BY e.id ORDER BY e.port, e.protocol, e.family, e.address, e.pid, p.created,
                                 e.unresolved_session""",
        parameters,
    )


def coverage_summary(db, cutoff: float):
    return db.execute(
        """WITH windows AS (
               SELECT session_id, count(*) AS samples, max(elapsed)-min(elapsed) AS span,
                      sum(coverage='Partial') AS partial,
                      sum(coverage NOT IN ('Available','Partial')) AS failed,
                      sum(skipped) AS skipped, sum(clock_changed) AS clock_changes
               FROM sample WHERE utc >= ? GROUP BY session_id
           )
           SELECT count(*) AS sessions, coalesce(sum(samples),0) AS samples,
                  coalesce(sum(span),0) AS span, coalesce(sum(partial),0) AS partial,
                  coalesce(sum(failed),0) AS failed, coalesce(sum(skipped),0) AS skipped,
                  coalesce(sum(clock_changes),0) AS clock_changes,
                  (SELECT coalesce(sum(trailing_gaps),0) FROM session WHERE ended >= ?) AS trailing,
                  (SELECT count(*) FROM session WHERE status='open' AND
                     (started >= ? OR id IN (SELECT session_id FROM windows))) AS unfinalized
           FROM windows""",
        (cutoff, cutoff, cutoff),
    ).fetchone()


def coverage_notes(db, cutoff: float):
    return db.execute(
        "SELECT DISTINCT notes FROM sample WHERE utc >= ? AND notes <> '' ORDER BY notes",
        (cutoff,),
    )


def review_history(db, cutoff, now):
    return db.execute(
        """WITH totals AS (
               SELECT o.endpoint_id, min(s.utc) AS first, max(s.utc) AS last,
                      max(s.id) AS latest_sample, max(CASE WHEN o.activity=1 THEN s.utc END) AS last_hit
               FROM sample s JOIN observation o ON o.sample_id=s.id
               WHERE s.utc BETWEEN ? AND ? GROUP BY o.endpoint_id
           )
           SELECT e.*, p.created, p.name, t.first, t.last, t.last_hit, t.latest_sample, s.session_id
           FROM totals t JOIN sample s ON s.id=t.latest_sample JOIN endpoint e ON e.id=t.endpoint_id
           LEFT JOIN process_instance p ON p.id=e.process_id
           ORDER BY e.port, e.protocol, e.family, e.address, e.pid, p.created, e.id""",
        (cutoff, now),
    )


def review_window(db, record, cutoff):
    session = record["session_id"]
    last_hit = record["last_hit"]
    endpoint = record["id"]
    start = db.execute(
        """SELECT s.slot FROM sample s JOIN observation o ON o.sample_id=s.id
           WHERE s.session_id=? AND o.endpoint_id=? AND s.utc>=?
             AND (? IS NULL OR s.utc>?) ORDER BY s.slot LIMIT 1""",
        (session, endpoint, cutoff, last_hit, last_hit),
    ).fetchone()
    if start is None:
        return (), 0
    trailing = db.execute(
        "SELECT trailing_gaps FROM session WHERE id=?", (session,)
    ).fetchone()[0]
    return db.execute(
        """SELECT s.slot, s.utc, s.elapsed, s.coverage, s.clock_changed,
                  o.activity, o.endpoint_id IS NOT NULL AS visible
           FROM sample s LEFT JOIN observation o ON o.sample_id=s.id AND o.endpoint_id=?
           WHERE s.session_id=? AND s.slot>=? ORDER BY s.slot""",
        (endpoint, session, start[0]),
    ), trailing


@dataclass(frozen=True, slots=True)
class PrunePlan:
    cutoff: float
    last_sample: int
    last_session: int
    samples: int
    observations: int
    sessions: int


def preview_prune(
    db, cutoff: float, *, last_sample=None, last_session=None
) -> PrunePlan:
    if last_sample is None:
        last_sample = db.execute("SELECT coalesce(max(id),0) FROM sample").fetchone()[0]
    if last_session is None:
        last_session = db.execute("SELECT coalesce(max(id),0) FROM session").fetchone()[
            0
        ]
    samples, observations, sessions = db.execute(
        """SELECT
          (SELECT count(*) FROM sample WHERE utc < ? AND id <= ?),
          (SELECT count(*) FROM observation o JOIN sample s ON s.id=o.sample_id
           WHERE s.utc < ? AND s.id <= ?),
          (SELECT count(*) FROM session r WHERE r.ended < ? AND r.id <= ?
           AND NOT EXISTS (SELECT 1 FROM sample s WHERE s.session_id=r.id
                           AND (s.utc >= ? OR s.id > ?)))""",
        (
            cutoff,
            last_sample,
            cutoff,
            last_sample,
            cutoff,
            last_session,
            cutoff,
            last_sample,
        ),
    ).fetchone()
    return PrunePlan(cutoff, last_sample, last_session, samples, observations, sessions)


def prune(db, plan: PrunePlan):
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = preview_prune(
            db,
            plan.cutoff,
            last_sample=plan.last_sample,
            last_session=plan.last_session,
        )
        if current != plan:
            raise StorageError(
                "History changed after the preview. Review a fresh prune preview."
            )
        db.execute(
            "DELETE FROM sample WHERE utc < ? AND id <= ?",
            (plan.cutoff, plan.last_sample),
        )
        db.execute(
            "DELETE FROM endpoint WHERE NOT EXISTS (SELECT 1 FROM observation WHERE endpoint_id=endpoint.id)"
        )
        db.execute(
            "DELETE FROM process_instance WHERE NOT EXISTS (SELECT 1 FROM endpoint WHERE process_id=process_instance.id)"
        )
        db.execute(
            """DELETE FROM session WHERE ended < ? AND id <= ?
               AND NOT EXISTS (SELECT 1 FROM sample WHERE session_id=session.id)""",
            (plan.cutoff, plan.last_session),
        )
