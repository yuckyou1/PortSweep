"""Terminal and JSON interfaces for passive checks and guided resolution."""

import json
import sys
from dataclasses import replace

from rich.text import Text

from portsweep import conflicts, output
from portsweep.inventory import Inventory, collect
from portsweep.inventory_view import verified_process
from portsweep.services import identify_service, is_docker_infrastructure

SCHEMA_VERSION = 1
DOCKER_HINTS = {"Docker daemon", "Docker port proxy", "Docker Desktop backend"}


def _binding(match, identifiers):
    row = match.endpoint
    process = verified_process(row)
    hint = identify_service(row) if process else None
    return {
        "relation": match.relation,
        "address": row.address if identifiers else None,
        "pid": row.pid if identifiers else None,
        "process_name": process.name if identifiers and process else None,
        "scope": row.scope,
        "owner_status": row.owner.status,
        "service_hint": hint.label if hint else None,
    }


def payload(view, assessments, *, identifiers=False):
    status = conflicts.overall(assessments)
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "exit_code": conflicts.EXIT_CODES[status],
        "protocol": view.protocol,
        "requested_address": str(view.address) if view.address is not None else None,
        "local_identifiers_included": identifiers,
        "coverage": {
            "status": view.inventory.coverage.lower(),
            "notes": list(view.inventory.notes),
        },
        "limitations": list(conflicts.LIMITATIONS),
        "assessments": [
            {
                "port": item.port,
                "status": item.status,
                "reason": item.reason,
                "bindings": [_binding(match, identifiers) for match in item.matches],
            }
            for item in assessments
        ],
    }


def _coverage(console, inventory: Inventory):
    console.print(f"Socket visibility: {inventory.coverage.lower()}.")
    for note in inventory.notes:
        console.print(Text(output.literal(note)))


def _assessment(console, view, item):
    address = f" at {view.address}" if view.address is not None else ""
    console.print(
        Text(
            f"{item.port}/{view.protocol}{address}: {conflicts.LABELS[item.status]}",
            style=output.ACCENT,
        )
    )
    if item.reason:
        console.print(item.reason)
    for match in item.matches:
        row = match.endpoint
        process = verified_process(row)
        name = (
            output.literal(process.name)
            if process and process.name
            else "name unavailable"
        )
        pid = f"PID {row.pid}" if row.pid is not None else "PID unavailable"
        hint = identify_service(row) if process else None
        details = f"{pid} / {name} / {row.owner.status}"
        if hint:
            details += f" / {hint.label}"
        if match.relation == "possible":
            details += " / address overlap unverified"
        console.print(Text(f"  {output._address(row)} / {row.scope} / {details}"))


def check(console, stderr, args):
    requested = list(dict.fromkeys(args.ports))
    inventory = collect(
        protocol=args.protocol, ports=frozenset(requested), details=False
    )
    view = conflicts.PortView(inventory, args.protocol, args.address)
    assessments = [view.assess(port) for port in requested]
    status = conflicts.overall(assessments)
    docker_view = None
    if args.docker:
        from portsweep import docker_cli

        docker_view = docker_cli.capture().for_ports(set(requested), args.protocol)
    if args.json:
        document = payload(
            view, assessments, identifiers=args.include_local_identifiers
        )
        if docker_view is not None:
            document["docker"] = docker_cli.payload(docker_view, inventory)
        print(json.dumps(document, indent=2))
        if status == conflicts.Status.FAILED:
            stderr.print("Socket collection failed. Run portsweep doctor for details.")
    else:
        for item in assessments:
            _assessment(console, view, item)
        _coverage(console, inventory)
        for limitation in conflicts.LIMITATIONS:
            console.print(limitation)
        if any(item.matches for item in assessments):
            console.print(
                f"Inspect a port with portsweep inspect PORT/{view.protocol}."
            )
        elif not inventory.usable:
            console.print("Run portsweep doctor for details.")
        if docker_view is not None:
            docker_cli.render(console, docker_view, inventory)
    return conflicts.EXIT_CODES[status]


def suggest(console, args, docker_view=None):
    inventory = collect(protocol=args.protocol, resolve_owners=False)
    view = conflicts.PortView(inventory, args.protocol, args.address)
    excluded = frozenset()
    if args.docker:
        from portsweep import docker_cli

        if docker_view is None:
            docker_view = docker_cli.capture()
        if docker_view.error:
            console.print(
                Text(
                    f"Docker: {docker_view.error} Candidates use host socket evidence."
                )
            )
        else:
            excluded = docker_view.published_ports(args.protocol)
            console.print(
                "Docker-reported published ports for this protocol are excluded."
            )
    candidates = view.candidates(
        args.port, args.port_range, args.count or 3, excluded=excluded
    )
    if candidates:
        address = f" at {args.address}" if args.address is not None else ""
        console.print(
            Text(
                f"Candidate ports ({args.protocol.upper()}{address}): "
                + ", ".join(map(str, candidates)),
                style=output.ACCENT,
            )
        )
        console.print(
            "No matching binding was observed for these candidates. They are unreserved "
            "and another process can bind before use."
        )
        console.print(conflicts.LIMITATIONS[1])
    else:
        console.print(
            "No candidate port found in the selected range."
            if inventory.usable
            else "Socket visibility is unavailable. Candidate selection skipped."
        )
    _coverage(console, inventory)
    return 0 if candidates else 1


def free(console, args):
    from portsweep import management, management_cli

    before = management.snapshot()
    view = conflicts.PortView(before, args.protocol)
    item = view.assess(args.port)
    _assessment(console, view, item)
    _coverage(console, before)
    docker_view = None
    if args.docker:
        from portsweep import docker_cli

        docker_view = docker_cli.capture()
        mapped = docker_view.for_ports({args.port}, args.protocol)
        docker_cli.render(console, mapped, before)
        if mapped.containers:
            console.print(
                "A shared Docker backend can serve unrelated containers. "
                "Use portsweep docker --port PORT for read-only details or free --docker --suggest for candidates."
            )
    if not item.matches:
        console.print(conflicts.LIMITATIONS[0])
        return 0 if item.status == conflicts.Status.CLEAR else 1

    rows = tuple(match.endpoint for match in item.matches)
    request = (management.Request(args.port, args.protocol),)
    processes = [verified_process(row) for row in rows]
    pids = {process.pid for process in processes if process is not None}
    unresolved = any(process is None for process in processes)
    docker_pids = {
        row.pid
        for row in rows
        if (
            (process := verified_process(row)) is not None
            and is_docker_infrastructure(process.name, process.executable)
        )
        or ((hint := identify_service(row)) is not None and hint.label in DOCKER_HINTS)
    }
    if docker_pids:
        console.print(
            "A Docker backend or proxy is visible. Use Docker tooling to inspect published "
            "ports. Container attribution is planned for Phase C."
        )
    elif any(
        (hint := identify_service(row)) is not None
        and hint.label in management.PROTECTED_HINTS
        for row in rows
    ):
        console.print(
            "A recognized service is visible. Review it with its service manager."
        )

    if unresolved:
        console.print(
            "Ownership is unresolved on the requested port. Termination is blocked."
        )
    if args.dry_run or not management_cli._interactive(console):
        console.print(
            "Read-only alternatives: portsweep free "
            f"{args.port} --{args.protocol} --suggest"
        )
        if unresolved:
            return 1
        plan = management.prepare(before, request, args.pid)
        return management_cli.preview_action(console, plan, before, dry_run=True)

    # An interactive choice selects from this exact snapshot. Preparation and
    # the pinned action each use the same reviewed plan as kill.
    can_preview = (
        not unresolved
        and (
            before.coverage == "Available"
            or (sys.platform.startswith("linux") and args.pid is not None)
        )
        and (sys.platform == "win32" or sys.platform.startswith("linux"))
    )
    eligible = (pids - docker_pids) if can_preview else set()
    if args.pid is not None:
        eligible.intersection_update({args.pid})
        if args.pid not in pids:
            console.print("The supplied PID is not a verified owner of this request.")
    if (
        before.coverage == "Partial"
        and sys.platform.startswith("linux")
        and args.pid is None
    ):
        console.print(
            "Partial Linux visibility requires an explicit --pid for management."
        )
    if not (sys.platform == "win32" or sys.platform.startswith("linux")):
        console.print("This platform has no validated process management backend.")
    while True:
        options = "[i] Inspect  [a] Candidate ports"
        if eligible:
            options += "  [p] Preview termination"
        selection = management_cli._read(f"{options}  [Enter] Cancel: ").casefold()
        if not selection:
            console.print("Cancelled. No termination attempted.")
            return 0
        if selection == "i":
            output.inspect(
                console, args.port, args.protocol, replace(before, endpoints=rows)
            )
        elif selection == "a":
            return suggest(console, args, docker_view)
        elif selection == "p" and eligible:
            pid = args.pid
            if pid is None and len(pids) > 1:
                options = {str(value): value for value in eligible}
                answer = management_cli._read(
                    "Select a PID ("
                    + ", ".join(map(str, sorted(eligible)))
                    + "). Enter cancels: "
                )
                if not answer:
                    console.print("Cancelled. No termination attempted.")
                    return 0
                if answer not in options:
                    console.print("Select a listed PID. No termination attempted.")
                    continue
                pid = options[answer]
            plan = management.prepare(before, request, pid)
            return management_cli.preview_action(console, plan, before, dry_run=False)
        else:
            console.print("Choose one of the listed actions.")
