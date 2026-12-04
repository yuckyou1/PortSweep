"""Display Docker metadata separately from verified host socket ownership."""

import json
from dataclasses import dataclass, replace

from rich.text import Text

from portsweep import docker, output
from portsweep.inventory import Inventory, collect


@dataclass(frozen=True, slots=True)
class DockerView:
    containers: tuple[docker.Container, ...] = ()
    error: str | None = None

    def for_ports(self, ports=None, protocol=None, project=None):
        selected = []
        for item in self.containers:
            if (
                project is not None
                and (item.project or "").casefold() != project.casefold()
            ):
                continue
            mappings = tuple(
                row
                for row in item.mappings
                if (ports is None or row.host_port in ports)
                and (protocol is None or row.protocol == protocol)
            )
            if ports is None or mappings:
                selected.append(replace(item, mappings=mappings))
        return DockerView(tuple(selected), self.error)

    def published_ports(self, protocol):
        return frozenset(
            row.host_port
            for item in self.containers
            for row in item.mappings
            if row.protocol == protocol
        )


def capture() -> DockerView:
    try:
        return DockerView(docker.list_containers())
    except docker.DockerError as exc:
        return DockerView(error=str(exc))


def _visible(inventory):
    return {
        (row.protocol, row.family, row.address, row.port) for row in inventory.endpoints
    }


def _visibility(row, visible, inventory):
    if (row.protocol, row.family, row.address, row.host_port) in visible:
        return "exact_bind_observed"
    if inventory.coverage == "Available":
        return "no_exact_bind_observed"
    return "no_exact_bind_in_incomplete_view"


def payload(view, inventory):
    visible = _visible(inventory)
    return {
        "schema_version": 1,
        "status": "unavailable" if view.error else "available",
        "message": view.error,
        "socket_coverage": inventory.coverage.lower(),
        "containers": [
            {
                "state": item.state
                if item.state
                in {
                    "running",
                    "paused",
                    "restarting",
                    "created",
                    "exited",
                    "dead",
                    "removing",
                }
                else "unknown",
                "host_network": item.host_network,
                "mappings": [
                    {
                        "host_port": row.host_port,
                        "target_port": row.target_port,
                        "protocol": row.protocol,
                        "binding_scope": row.scope,
                        "host_socket": _visibility(row, visible, inventory),
                    }
                    for row in item.mappings
                ],
            }
            for item in view.containers
        ],
    }


def render(console, view, inventory, *, compact=False):
    if view.error:
        console.print(Text(f"Docker: {view.error}"))
        return
    if not view.containers:
        console.print("Docker: no matching published mappings or containers.")
        return
    visible = _visible(inventory)
    console.print("Docker-reported mappings", style=output.ACCENT)
    labels = {
        "exact_bind_observed": "exact host bind visible",
        "no_exact_bind_observed": "no exact host bind observed",
        "no_exact_bind_in_incomplete_view": "no exact host bind in incomplete view",
    }
    for item in view.containers:
        title = (
            f"{item.name} / {item.state}"
            if compact
            else f"{item.name} [{item.identifier[:12]}] / {item.image} / {item.state}"
        )
        if item.project:
            title += f" / Compose {item.project}"
        if item.service:
            title += f" / service {item.service}"
        if item.host_network:
            title += " / host network reported"
        console.print(Text(output.literal(title)))
        if not item.mappings:
            console.print("  No published host port reported.")
        for row in item.mappings:
            address = f"[{row.address}]" if ":" in row.address else row.address
            console.print(
                Text(
                    f"  {output.literal(address)}:{row.host_port} -> {row.target_port}/{row.protocol}"
                    f" / {row.scope} / {labels[_visibility(row, visible, inventory)]}"
                )
            )
    console.print(
        "Mapping and socket observations are separate. Matching binds do not establish "
        "container ownership or external reachability."
    )


def run(console, args):
    ports = {args.port} if args.port is not None else None
    view = capture().for_ports(ports, project=args.project)
    inventory = (
        collect(port=args.port, resolve_owners=False)
        if not view.error
        else Inventory((), 0, "Unavailable")
    )
    if args.json:
        print(json.dumps(payload(view, inventory), indent=2))
    else:
        render(console, view, inventory, compact=args.compact)
        if not view.error:
            output._notes(console, inventory)
    return 1 if view.error else 0
