"""Terminal views and command orchestration for monitoring and history."""

import time
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime

from rich.console import Group
from rich.live import Live
from rich.table import Table
from rich.text import Text

from portsweep import storage
from portsweep.inventory import Scope, collect
from portsweep.monitor import Sampler
from portsweep.output import ACCENT, interactive_terminal, literal, memory, uptime
from portsweep.paths import history_path

DAY = 86400


def _utc(value):
    try:
        return (
            datetime.fromtimestamp(value, UTC).isoformat(timespec="seconds")
            if value is not None
            else "-"
        )
    except (OverflowError, OSError, TypeError, ValueError):
        return "-"


def _address(address, port):
    address = literal(str(address))
    port = literal(str(port))
    return f"[{address}]:{port}" if ":" in address else f"{address}:{port}"


def _state_path():
    try:
        return history_path()
    except (OSError, RuntimeError) as exc:
        raise storage.StorageError(
            "The per-user history directory could not be resolved."
        ) from exc


def _watch_view(sample, interval, record, totals, width, height):
    snapshot = sample.inventory
    heading = Text("PortSweep / Watch", style=ACCENT)
    timing = Text(
        f"{_utc(sample.utc)}   Elapsed {sample.elapsed:.1f}s   Every {interval:g}s"
        f"   Recording {'on' if record else 'off'}"
    )
    stats = Text(
        f"{len(snapshot.endpoints)} visible endpoints   {snapshot.coverage}   "
        f"{totals['usable']} usable / {totals['failed']} failed / {totals['skipped']} skipped"
    )
    processes = {
        (row.process.pid, row.process.created): row.process
        for row in snapshot.endpoints
        if row.process
    }
    rss_values = [
        process.rss for process in processes.values() if process.rss is not None
    ]
    rss_total = memory(sum(rss_values)) if rss_values else "-"
    ownership = Text(
        f"{len(processes)} verified owners / {rss_total} known whole-process RSS"
    )
    diagnostics = list(snapshot.notes)
    if sample.clock_changed:
        diagnostics.append(
            "Wall clock changed or diverged from the timer; elapsed time is monotonic."
        )
    if sample.comparable:
        diagnostics.append(
            f"Changes: +{sample.appeared} / -{sample.disappeared} / "
            f"{sample.scope_changes} binding scope changes."
        )
        for label, rows in (
            ("New", sample.new_endpoints),
            ("Disappeared", sample.missing_endpoints),
        ):
            if rows:
                endpoint = rows[0]
                more = f" +{len(rows) - 1} more" if len(rows) > 1 else ""
                diagnostics.append(
                    f"{label}: {endpoint.protocol.upper()} "
                    f"{_address(endpoint.address, endpoint.port)}{more}"
                )
    elif sample.slot:
        diagnostics.append(
            "Endpoint changes are indeterminate across the coverage break."
        )
    if not snapshot.endpoints:
        detail = Text(
            "No visible endpoints match."
            if snapshot.usable
            else "Socket observation unavailable."
        )
    else:
        # One update per sample. Bound the viewport while retaining aggregate coverage.
        limit = max(
            1, min(12, (height - 9 - len(diagnostics)) // (2 if width < 74 else 1))
        )
        rows = sorted(
            snapshot.endpoints, key=lambda row: not bool(sample.activity(row))
        )
        table = Table(box=None, pad_edge=False, header_style=ACCENT)
        table.add_column("Binding / scope", overflow="fold")
        if width >= 74:
            table.add_column("Process / RSS / age", overflow="fold")
        table.add_column("Activity", overflow="fold")
        for row in rows[:limit]:
            process = row.process
            owner = literal(process.name) if process and process.name else "unresolved"
            pid = row.pid if row.pid is not None else "-"
            age = uptime(
                process.uptime(snapshot.observed)
                if process and not sample.clock_changed
                else None
            )
            rss = memory(process.rss if process else None)
            bind = f"{row.protocol.upper()} {_address(row.address, row.port)} / {row.scope}"
            process_text = f"{owner} ({pid}) / {rss} / {age}"
            activity = sample.activity(row)
            if row.protocol == "udp":
                signal = "UDP not measured"
            elif activity is None:
                signal = "TCP unknown"
            elif activity:
                signal = f"TCP observed ({activity})"
            else:
                signal = "No TCP match sampled"
            cells = (
                (bind, process_text, signal)
                if width >= 74
                else (f"{bind}\n{process_text}", signal)
            )
            table.add_row(*(Text(cell) for cell in cells))
        detail = (
            Group(
                table,
                Text(f"Showing {limit} of {len(rows)} endpoints. Use --port to focus."),
            )
            if len(rows) > limit
            else table
        )
    return Group(
        heading, timing, stats, ownership, *(Text(note) for note in diagnostics), detail
    )


def watch(console, args):
    def snapshot():
        result = collect(protocol=args.protocol, port=args.port, observe_activity=True)
        if args.non_loopback:
            rows = tuple(
                row
                for row in result.endpoints
                if row.scope in (Scope.WILDCARD, Scope.SPECIFIC)
            )
            result = replace(
                result,
                endpoints=rows,
                activity={
                    row: result.activity[row] for row in rows if row in result.activity
                },
            )
        return result

    path_context = (
        storage.open_history(_state_path(), write=True, create=True)
        if args.record
        else nullcontext()
    )
    with path_context as db:
        sampler = Sampler(snapshot, args.interval, args.duration)
        run_id = None
        if db is not None:
            selection = f"{args.protocol or 'all'} port={args.port or 'all'} non-loopback={args.non_loopback}"
            run_id = storage.start_session(
                db, sampler.wall_started, args.interval, selection
            )
        live = (
            Live(
                console=console,
                auto_refresh=False,
                redirect_stdout=False,
                redirect_stderr=False,
            )
            if console.file.isatty() and not console.is_dumb_terminal
            else nullcontext()
        )
        totals = dict(usable=0, failed=0, skipped=0)
        status = "completed"
        problem = None
        try:
            with live as display:
                for sample in sampler:
                    totals["usable" if sample.inventory.usable else "failed"] += 1
                    totals["skipped"] += sample.skipped
                    if db is not None:
                        with storage.safe_errors():
                            storage.write_sample(db, run_id, sample)
                    view = _watch_view(
                        sample,
                        args.interval,
                        args.record,
                        totals,
                        console.width,
                        console.height,
                    )
                    if display is not None:
                        display.update(view, refresh=True)
                    else:
                        console.print(view)
        except KeyboardInterrupt:
            status = "interrupted"
        except storage.StorageError as exc:
            status, problem = "recording failed", exc
        except Exception:
            status = "failed"
            raise
        finally:
            result = sampler.finish(status)
            if db is not None:
                try:
                    with storage.safe_errors():
                        storage.finish_session(db, run_id, result)
                except storage.StorageError as exc:
                    if problem is None:
                        raise
                    problem = storage.StorageError(
                        f"{problem} Session finalization also failed: {exc}"
                    )
        console.print(
            f"Watch {status}: {result.elapsed:.1f}s elapsed / {totals['usable']} usable / "
            f"{totals['failed']} failed / {totals['skipped'] + result.trailing_gaps} skipped."
        )
        if problem:
            raise problem
        return 130 if status == "interrupted" else 0 if totals["usable"] else 1


def _evidence(row):
    if row["protocol"] == "udp":
        return "UDP activity not measured"
    if row["hits"]:
        return "TCP activity observed"
    if not row["eligible"]:
        return "Unknown TCP activity"
    if row["eligible"] < 2 or row["eligible"] < row["slots"]:
        return "Insufficient observation coverage"
    return "No TCP activity observed during available samples"


def history(console, days, port):
    now = time.time()
    cutoff = now - days * DAY
    console.print(f"PortSweep / History   Last {days} day(s)", style=ACCENT)
    with storage.open_history(_state_path()) as db:
        if db is None:
            console.print("No history database. Record a watch with --record.")
            return 0
        db.execute("BEGIN")
        coverage = storage.coverage_summary(db, cutoff)
        console.print(
            f"All watches in range: {coverage['sessions']} sampled sessions / "
            f"{uptime(coverage['span'])} summed within-session span (includes gaps)."
        )
        console.print(
            f"{coverage['samples']} sampled slots / {coverage['partial']} partial / "
            f"{coverage['failed']} failed / {coverage['skipped'] + coverage['trailing']} skipped / "
            f"{coverage['clock_changes']} clock changes / {coverage['unfinalized']} unfinalized sessions."
        )
        for (note,) in storage.coverage_notes(db, cutoff):
            console.print(Text(literal(note)))
        found = False
        for row in storage.summaries(db, cutoff, port):
            found = True
            bind = _address(row["address"], row["port"])
            console.print(
                Text(
                    f"\n{literal(row['protocol'].upper())} {bind} / {literal(row['scope'])}",
                    style=ACCENT,
                )
            )
            if row["created"] is not None:
                name = literal(row["name"]) if row["name"] else "name unavailable"
                console.print(
                    Text(
                        f"{name} / PID {literal(str(row['pid']))} / created {_utc(row['created'])}"
                    )
                )
                console.print(
                    f"Process age at observations reached {uptime(row['lifetime'])}."
                )
            else:
                console.print(
                    Text(
                        f"Unverified owner in session {literal(str(row['unresolved_session']))} "
                        f"({literal(row['owner_statuses'])}) / observed PID {literal(str(row['pid'] or '-'))}."
                    )
                )
            console.print(f"First {_utc(row['first'])} / Last {_utc(row['last'])}")
            console.print(
                f"{row['samples']} successful endpoint observations in {row['sessions']} session(s) / "
                f"{uptime(row['span'])} summed within-session span."
            )
            console.print(_evidence(row))
            if row["protocol"] == "tcp":
                console.print(
                    f"{row['eligible']} eligible TCP observations across {row['slots']} slots "
                    f"between sightings / {row['hits'] or 0} with a match."
                )
                if row["last_hit"] is not None:
                    since = (
                        f"{uptime(now - row['last_hit'])} ago by UTC clock"
                        if now >= row["last_hit"]
                        else "UTC clock differs"
                    )
                    console.print(f"Last TCP match {_utc(row['last_hit'])} ({since}).")
        if not found:
            console.print("No recorded endpoints match.")
        console.print(
            "Sampled evidence has gaps between polls and sessions. It cannot establish continuous "
            "uptime or prove inactivity. Partial, failed, or ambiguous samples limit coverage."
        )
    return 0


def manage(console, args):
    path = _state_path()
    if args.storage_action == "status":
        from portsweep import snapshot_store

        console.print("PortSweep / Storage", style=ACCENT)
        console.print(Text(f"Database: {literal(str(path))}"))
        console.print(
            f"Capacity {memory(storage.MAX_BYTES)} / suggested retention {storage.RETENTION_DAYS} days / "
            "manual pruning only."
        )
        with storage.open_history(path, allow_legacy=True) as db:
            if db is None:
                console.print("No history database.")
            else:
                stats = storage.database_status(db)
                console.print(
                    f"Size {memory(path.stat().st_size)} / reusable {memory(stats['reusable'])} / "
                    f"schema {storage.schema_version(db)}"
                )
                console.print(
                    f"{stats['sessions']} sessions ({stats['unfinalized']} unfinalized) / "
                    f"{stats['samples']} samples / {stats['observations']} observations"
                )
                console.print(
                    f"Oldest {_utc(stats['oldest'])} / Newest {_utc(stats['newest'])}"
                )
            named = snapshot_store.usage(db)
            console.print(
                f"Named snapshots: {named['snapshots']} / {snapshot_store.MAX_SNAPSHOTS}; "
                f"logical payload {memory(named['snapshot_bytes'])} / {memory(snapshot_store.MAX_LOGICAL_BYTES)}."
            )
        return 0
    cutoff = time.time() - args.days * DAY
    identity = storage.file_identity(path)
    if identity is None:
        console.print("No history database.")
        return 0
    with storage.open_history(path, expected_identity=identity) as db:
        if db is None:
            console.print("No history database.")
            return 0
        db.execute("BEGIN")
        plan = storage.preview_prune(db, cutoff)
    console.print(f"Prune preview before {_utc(cutoff)}")
    console.print(
        f"Samples: {plan.samples} / Endpoint observations: {plan.observations} / "
        f"Finished sessions: {plan.sessions}"
    )
    if args.dry_run or not (plan.samples or plan.sessions):
        return 0
    if not args.yes:
        if not interactive_terminal(console):
            console.print(
                "Pruning requires explicit confirmation. Use --yes to apply this selection."
            )
            return 1
        try:
            confirmed = input("Type yes to delete these records: ").strip() == "yes"
        except (KeyboardInterrupt, EOFError):
            confirmed = False
        if not confirmed:
            console.print("Prune cancelled.")
            return 0
    if not identity[1]:
        raise storage.StorageError(
            "This filesystem cannot verify the database identity for pruning."
        )
    with storage.open_history(path, write=True, expected_identity=identity) as db:
        if db is None:
            raise storage.StorageError(
                "History database disappeared after the preview."
            )
        storage.prune(db, plan)
    console.print("Selected records pruned. SQLite can reuse freed pages.")
    return 0
