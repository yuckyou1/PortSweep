"""Management previews, explicit authorization, and terminal outcomes."""

import sys
from contextlib import ExitStack

import psutil
from rich.text import Text

from portsweep import management, review, storage
from portsweep.history_cli import _state_path
from portsweep.output import ACCENT, interactive_terminal, literal, memory, uptime
from portsweep.reports import timestamp
from portsweep.review_cli import _review
from portsweep.services import identify_service

DEFAULT_TIMEOUT = 5.0


def _interactive(console):
    return interactive_terminal(console)


def _read(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def _confirm():
    return _read("Type yes to authorize. Enter cancels [No]: ").casefold() == "yes"


def _bind(row):
    address = literal(row.address)
    if ":" in address:
        address = f"[{address}]"
    return f"{row.protocol.upper()} {address}:{row.port} / {row.scope}"


def _preview(console, plan, inventory, evidence, *, force=False):
    target = plan.target
    created = timestamp(target.created) or "unavailable"
    name = literal(target.name or "name unavailable")
    console.print(Text(f"Selected process: {name} / PID {target.pid}", style=ACCENT))
    console.print(
        f"Created {created} / RSS {memory(target.rss)} / uptime {uptime(target.uptime(plan.observed))}"
    )
    console.print("Requested: " + ", ".join(map(str, plan.requested)))
    console.print("Visible affected endpoints:")
    for row in plan.affected:
        console.print(Text(f"  {_bind(row)}"))
        hint = identify_service(row)
        if hint:
            console.print(
                Text(f"    Service hint: {hint.label} ({literal(hint.evidence)})")
            )
        matches = inventory.activity.get(row)
        signal = (
            "UDP activity unmeasured"
            if row.protocol == "udp"
            else (
                "TCP activity unknown"
                if matches is None
                else f"TCP matches in this sample: {matches}"
            )
        )
        console.print(f"    {signal}")
        item = evidence.get(
            (row.protocol, row.address, row.port, row.pid, target.created)
        )
        if item is not None:
            console.print(
                Text(
                    f"    Review: {review.LABELS[item.classification]}. {item.reasons[0]}"
                )
            )
    if len(plan.affected) > 1:
        console.print(
            "Multiple endpoints may serve different applications. All are affected by process exit."
        )
    for note in inventory.notes:
        console.print(Text(literal(note)))
    if sys.platform == "win32":
        console.print(
            "Windows termination is immediate and can lose unsaved data. --force has the same behavior."
        )
    elif sys.platform.startswith("linux"):
        console.print(
            "Action: SIGKILL (forced)."
            if force
            else "Action: SIGTERM. A timeout triggers no escalation."
        )
    console.print(
        "The preview cannot establish every dependency. Sampled inactivity does not establish safety."
    )


def _history(console, inventory):
    try:
        with storage.open_history(_state_path()) as db:
            if db is None:
                console.print("No recorded history is available for context.")
                return ()
            db.execute("BEGIN")
            return review.findings(
                db, inventory, inventory.observed - 7 * review.DAY, review.Policy()
            )
    except storage.StorageError:
        console.print(
            "Review history is unavailable. Current endpoint and protection checks still apply."
        )
        return ()


def _evidence(rows):
    return {
        (item.protocol, item.address, item.port, item.pid, item.created): item
        for item in rows
        if item.current
    }


def _outcome(console, outcome, plan):
    console.print(outcome.detail)
    for row in outcome.bindings:
        owner = f"PID {row.pid}" if row.process else "owner unverified"
        if row.process and (row.pid, row.process.created) != (
            plan.target.pid,
            plan.target.created,
        ):
            owner += " (different process instance)"
        console.print(Text(f"  Still observed: {_bind(row)} / {owner}"))
    if outcome.possible_restart:
        console.print(
            "A different process instance with the same name is visible on an affected port. Possible restart."
        )
    if outcome.complete:
        remaining = {(row.protocol, row.port) for row in outcome.bindings}
        absent = sorted({(row.protocol, row.port) for row in plan.affected} - remaining)
        if absent:
            console.print(
                "Affected protocol/port pairs no longer observed: "
                + ", ".join(f"{port}/{kind}" for kind, port in absent)
            )
    console.print(
        f"Re-check, action and outcome: {outcome.seconds:.3f}s / exit and socket verification: "
        f"{outcome.verification_seconds:.3f}s."
    )


def preview_action(
    console,
    plan,
    before,
    *,
    dry_run,
    yes=False,
    force=False,
    timeout=DEFAULT_TIMEOUT,
    include_history=False,
):
    """Share the pinned preview, confirmation and outcome path with guided free."""
    evidence = _evidence(_history(console, before)) if include_history else {}
    _preview(console, plan, before, evidence, force=force)
    with management.pin(plan) as handle:
        if dry_run:
            console.print("Dry run. No termination attempted.")
            return 0
        if not yes:
            if not _interactive(console):
                raise management.ActionError(
                    "Non-interactive termination requires explicit --yes. No action taken."
                )
            if not _confirm():
                console.print("Cancelled. No termination attempted.")
                return 0
        outcome = management.execute(
            plan,
            handle,
            force=force,
            timeout=timeout,
            on_sent=lambda: console.print(
                f"Termination requested for PID {plan.target.pid}. Verifying outcome."
            ),
        )
    _outcome(console, outcome, plan)
    return 0 if outcome.released else 1


def kill(console, args):
    before = management.snapshot()
    plan = management.prepare(
        before, (management.Request(args.port, args.protocol),), args.pid
    )
    return preview_action(
        console,
        plan,
        before,
        dry_run=args.dry_run,
        yes=args.yes,
        force=args.force,
        timeout=args.timeout,
        include_history=True,
    )


def _candidates(console, findings, snapshot):
    candidates = {}
    for item in findings:
        if item.classification != review.CANDIDATE or not item.current:
            continue
        request = management.Request(item.port, item.protocol)
        candidates.setdefault(item.pid, set()).add(request)
    plans = {}
    for pid, requests in sorted(candidates.items()):
        try:
            plans[pid] = management.prepare(
                snapshot,
                tuple(sorted(requests, key=lambda item: (item.port, item.protocol))),
                pid,
            )
        except management.ActionError as exc:
            console.print(Text(f"PID {pid}: {exc}"))
    return plans


def cleanup(console, args):
    snapshot = management.snapshot()
    findings, _, _, _, _ = _review(args, snapshot)
    evidence = _evidence(findings)
    if not snapshot.usable:
        raise management.ActionError(
            "Socket inventory is unavailable. Cleanup cannot select any processes."
        )
    console.print("PortSweep / Cleanup review", style=ACCENT)
    plans = _candidates(console, findings, snapshot)
    if not plans:
        console.print(
            "No current review candidates match. Use idle --explain to see the evidence."
        )
        return 0
    for plan in plans.values():
        _preview(console, plan, snapshot, evidence)
    rss = [plan.target.rss for plan in plans.values() if plan.target.rss is not None]
    console.print(
        f"{len(plans)} candidate process instances / known associated RSS: {memory(sum(rss) if rss else None)}."
    )
    if args.dry_run or not _interactive(console):
        console.print("Preview only. No termination attempted.")
        return 0
    answer = _read("Select individual PIDs (comma separated). Enter cancels: ")
    if not answer:
        console.print("Cancelled. No targets selected.")
        return 0
    tokens = [value.strip() for value in answer.split(",")]
    allowed = {str(pid): plan for pid, plan in plans.items()}
    if len(set(tokens)) != len(tokens) or any(token not in allowed for token in tokens):
        raise management.ActionError(
            "Select distinct PIDs from the current review. No action taken."
        )
    approved = []
    failures = 0
    with ExitStack() as stack:
        console.print("Selected impact preview", style=ACCENT)
        for token in tokens:
            plan = allowed[token]
            try:
                handle = stack.enter_context(management.pin(plan))
            except management.ActionError as exc:
                console.print(Text(f"PID {token}: {exc}"))
                failures += 1
            else:
                _preview(console, plan, snapshot, evidence)
                approved.append((plan, handle))
        if not approved:
            return 1
        console.print(
            "Targets eligible for authorization: "
            + ", ".join(str(plan.target.pid) for plan, _ in approved)
        )
        if not _confirm():
            console.print("Cancelled. No termination attempted.")
            return 0
        for plan, handle in approved:
            try:
                outcome = management.execute(
                    plan,
                    handle,
                    force=False,
                    timeout=DEFAULT_TIMEOUT,
                    on_sent=lambda: console.print(
                        f"Termination requested for PID {plan.target.pid}. Verifying outcome."
                    ),
                )
            except (management.ActionError, OSError, psutil.Error) as exc:
                console.print(
                    Text(f"PID {plan.target.pid}: {management.describe_error(exc)}")
                )
                failures += 1
            else:
                console.print(f"PID {plan.target.pid} outcome")
                _outcome(console, outcome, plan)
                failures += not outcome.released
    return 1 if failures else 0
