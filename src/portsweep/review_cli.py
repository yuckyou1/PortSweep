"""Command orchestration and rendering for service review and reports."""

import socket
import sys
import time
from dataclasses import asdict

from rich.text import Text

from portsweep import reports, review, storage
from portsweep.history_cli import _state_path
from portsweep.inventory import Scope, collect
from portsweep.output import ACCENT, literal, memory, uptime


def _policy(args):
    return review.Policy(
        **{name: getattr(args, name) for name in review.Policy.__dataclass_fields__}
    )


def _local(address, port):
    address = literal(str(address))
    port = literal(str(port))
    return f"[{address}]:{port}" if ":" in address else f"{address}:{port}"


def _when(value):
    stamp = reports.timestamp(value)
    return stamp[:19].replace("T", " ") + " UTC" if stamp else "-"


def _review(args, inventory=None):
    if inventory is None:
        inventory = collect(observe_activity=True)
    policy = _policy(args)
    with storage.open_history(_state_path()) as db:
        if db is not None:
            db.execute("BEGIN")
        rows = review.findings(
            db, inventory, inventory.observed - args.days * review.DAY, policy
        )
        missing = db is None
    selected = review.select(
        rows, port=args.port, non_loopback=args.non_loopback, order=args.sort
    )
    processes = {
        (row.pid, row.created): row.rss
        for row in selected
        if row.current and row.created is not None
    }
    known = [rss for rss in processes.values() if rss is not None]
    summary = {
        "review_candidates": sum(
            row.classification == review.CANDIDATE for row in selected
        ),
        "verified_processes": len(processes),
        "processes_with_rss": len(known),
        "associated_rss_bytes": sum(known) if known else None,
    }
    return selected, inventory, policy, missing, summary


def idle(console, args):
    rows, inventory, policy, missing, summary = _review(args)
    console.print("PortSweep / Service review", style=ACCENT)
    console.print(f"Socket visibility: {inventory.coverage}.")
    for note in inventory.notes:
        console.print(Text(literal(note)))
    if missing:
        console.print("No history database. Use watch --record to collect evidence.")
    elif not any(row.first is not None for row in rows):
        console.print("No recorded observations match the selected window.")
    if not rows:
        console.print("No endpoints match the review filters.")
    for item in rows:
        console.print(
            Text(
                f"{review.LABELS[item.classification]} / {literal(item.protocol.upper())} "
                f"{_local(item.address, item.port)} / {literal(item.scope)}",
                style=ACCENT if item.classification == review.CANDIDATE else "",
            )
        )
        if item.created is not None:
            name = literal(item.name) if item.name else "Name unavailable"
            console.print(
                Text(
                    f"  {name} / PID {literal(str(item.pid))} / RSS {memory(item.rss)} / uptime {uptime(item.uptime)}"
                )
            )
        if item.classification == review.CANDIDATE or args.explain:
            window = item.window
            if item.created is not None:
                console.print(f"  Verified creation time: {_when(item.created)}")
            console.print(
                f"  First observed: {_when(item.first)} / Last observed: {_when(item.last)}"
            )
            console.print(f"  Last TCP match: {_when(item.last_hit)}")
            if item.last_hit is not None:
                console.print(
                    f"  Time since match: {uptime(inventory.observed - item.last_hit)}"
                )
            if window.slots:
                console.print(
                    f"  One-session span: {uptime(window.span)} / eligible: "
                    f"{window.eligible}/{window.slots} / successful: {window.successful}"
                )
                console.print(
                    f"  Failed: {window.failed} / skipped: {window.skipped} / "
                    f"longest evidence gap: {window.max_gap} slots / TCP matches: {window.matches}"
                )
            for reason in item.reasons:
                console.print(Text(f"  {reason}"))
        else:
            console.print(Text(f"  {item.reasons[0]}"))
    console.print(
        f"Review candidates: {summary['review_candidates']} / verified current processes: "
        f"{summary['verified_processes']} / known associated RSS: {memory(summary['associated_rss_bytes'])}"
    )
    console.print(
        "RSS counts each verified process once. Sampled absence cannot establish inactivity."
    )
    if args.explain:
        console.print(
            f"Policy: {policy.min_samples} samples, {policy.min_span:g}s minimum span, "
            f"{policy.min_coverage}% eligible slots, max gap {policy.max_gap} slots, "
            f"latest sample within {policy.max_age:g}s, recent activity within {policy.recent_minutes}m."
        )
    return 0 if inventory.usable else 1


def _inventory_coverage(inventory):
    return {"status": inventory.coverage.casefold(), "notes": inventory.notes}


def _within(now, then):
    return now - then if then is not None and then <= now else None


def _scan(args):
    inventory = collect(protocol=args.protocol, port=args.port, details=False)
    rows = [
        row
        for row in inventory.endpoints
        if not args.non_loopback or row.scope in (Scope.WILDCARD, Scope.SPECIFIC)
    ]
    include = args.include_local_identifiers
    records = [
        reports.record(
            protocol=row.protocol,
            family=4 if row.family == socket.AF_INET else 6,
            port=row.port,
            scope=row.scope,
            current=True,
            created=row.process.created if row.process else None,
            address=row.address,
            pid=row.pid,
            name=row.process.name if row.process else None,
            include=include,
            rss_bytes=row.process.rss if row.process else None,
            uptime_seconds=row.process.uptime(inventory.observed)
            if row.process
            else None,
        )
        for row in rows
    ]
    return reports.document(
        "scan",
        inventory.observed,
        include,
        records,
        coverage=_inventory_coverage(inventory),
        summary={"endpoints": len(rows)},
    ), inventory


def _history(args):
    now = time.time()
    cutoff = now - args.days * review.DAY
    include = args.include_local_identifiers
    records = []
    with storage.open_history(_state_path()) as db:
        if db is None:
            coverage = {"status": "missing_history"}
        else:
            db.execute("BEGIN")
            coverage = {"status": "recorded"} | dict(
                storage.coverage_summary(db, cutoff)
            )
            for row in storage.summaries(db, cutoff, args.port):
                if row["protocol"] == "udp":
                    status = review.UDP
                elif row["hits"]:
                    status = "tcp_activity_observed"
                elif not row["eligible"]:
                    status = review.UNKNOWN
                elif row["eligible"] < 2 or row["eligible"] < row["slots"]:
                    status = review.INSUFFICIENT
                else:
                    status = "no_tcp_activity_sampled"
                tcp = row["protocol"] == "tcp"
                records.append(
                    reports.record(
                        protocol=row["protocol"],
                        family=row["family"],
                        port=row["port"],
                        scope=row["scope"],
                        current=None,
                        created=row["created"],
                        address=row["address"],
                        pid=row["pid"],
                        name=row["name"],
                        include=include,
                        classification=status,
                        first_observed_at=reports.timestamp(row["first"]),
                        last_observed_at=reports.timestamp(row["last"]),
                        last_tcp_activity_at=reports.timestamp(row["last_hit"]),
                        seconds_since_tcp_activity=_within(now, row["last_hit"]),
                        eligible_samples=row["eligible"] if tcp else None,
                        visible_samples=row["samples"],
                        tcp_matching_samples=(row["hits"] or 0) if tcp else None,
                        scheduled_slots=row["slots"],
                        span_seconds=row["span"],
                        sessions=row["sessions"],
                    )
                )
    return reports.document(
        "history",
        now,
        include,
        records,
        coverage=coverage,
        summary={"endpoints": len(records), "lookback_days": args.days},
    ), None


def _idle_report(args):
    rows, inventory, policy, missing, summary = _review(args)
    include = args.include_local_identifiers
    records = []
    for row in rows:
        window = row.window
        evidence = (
            dict(
                eligible_samples=window.eligible,
                successful_samples=window.successful,
                failed_samples=window.failed,
                skipped_samples=window.skipped,
                scheduled_slots=window.slots,
                longest_gap_slots=window.max_gap,
                clock_changed=window.clock_changed,
                span_seconds=window.span,
                tcp_matching_samples=window.matches,
                visible_samples=window.visible,
                sessions=1,
            )
            if window.slots
            else {}
        )
        records.append(
            reports.record(
                protocol=row.protocol,
                family=row.family,
                port=row.port,
                scope=row.scope,
                current=row.current,
                created=row.created,
                address=row.address,
                pid=row.pid,
                name=row.name,
                include=include,
                classification=row.classification,
                reasons=row.reasons,
                rss_bytes=row.rss,
                uptime_seconds=row.uptime,
                first_observed_at=reports.timestamp(row.first),
                last_observed_at=reports.timestamp(row.last),
                last_tcp_activity_at=reports.timestamp(row.last_hit),
                seconds_since_tcp_activity=_within(inventory.observed, row.last_hit),
                **evidence,
            )
        )
    return reports.document(
        "idle",
        inventory.observed,
        include,
        records,
        thresholds=asdict(policy),
        summary=summary | {"lookback_days": args.days},
        coverage=_inventory_coverage(inventory)
        | {"history_database_present": not missing},
    ), inventory


def report(stderr, args):
    payload, inventory = {"scan": _scan, "history": _history, "idle": _idle_report}[
        args.report_source
    ](args)
    reports.write(sys.stdout, payload, args.format, args.output)
    if inventory is not None and not inventory.usable:
        stderr.print("Socket inventory unavailable. Run portsweep doctor for details.")
        return 1
    return 0
