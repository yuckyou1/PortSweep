"""Run the actual dashboard on synthetic, read-only evidence for demonstrations."""

import argparse
import socket
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from time import monotonic, time

from dashboard_resource_fixtures import install_resources
from textual.binding import Binding

from portsweep import dashboard_data as data
from portsweep import docker, docker_cli, inventory, management, network_diff, snapshots
from portsweep.dashboard import VIEWS, Dashboard, ui
from portsweep.projects import Attribution


def listening(port, pid, name, used, address, protocol="tcp"):
    process = inventory.ProcessInfo(
        pid, time() - 1620, name, f"/demo/{name}", None, used * 1024**2
    )
    _, scope = inventory.classify_address(address, socket.AF_INET)
    return inventory.Endpoint(
        protocol,
        socket.AF_INET,
        address,
        port,
        pid,
        scope,
        inventory.Owner(inventory.OwnerStatus.VERIFIED, process),
    )


def install_fixtures():
    web = listening(3000, 4204, "node", 126, "127.0.0.1")
    hyperv = listening(2179, 4400, "vmms.exe", 42, "0.0.0.0")
    unresolved = tuple(
        replace(
            web,
            port=41000 + index // 2,
            protocol="udp" if index % 2 else "tcp",
            pid=4 if index < 9 else None,
            owner=inventory.Owner(
                inventory.OwnerStatus.DENIED
                if index < 9
                else inventory.OwnerStatus.MISSING_PID
            ),
        )
        for index in range(11)
    )
    host = inventory.Inventory(
        (
            web,
            replace(web, port=3001, protocol="udp"),
            listening(5173, 4501, "node", 84, "127.0.0.1"),
            listening(8000, 4316, "python", 64, "0.0.0.0"),
            listening(5432, 4602, "com.docker.backend", 72, "127.0.0.1"),
            listening(6379, 4700, "redis-server", 16, "127.0.0.1"),
            hyperv,
            *unresolved,
        ),
        time(),
        "Available",
    )
    inventory.collect = lambda **_: host

    def projects(inventory_frame):
        class ProjectFixtures:
            def attribute(self, process):
                projects = {
                    4204: ("demo-api", "package.json"),
                    4501: ("demo-web", "package.json"),
                    4316: ("demo-worker", "pyproject.toml"),
                }
                if process is None or process.pid not in projects:
                    return Attribution("unavailable")
                label, marker = projects[process.pid]
                return Attribution(
                    "cwd_marker", Path("demo-workspace") / label, (marker,)
                )

        return data.project_cli.group_associations(
            inventory_frame.endpoints, ProjectFixtures()
        )

    data.context_projects = projects

    def docker_context(_):
        port = docker.Mapping(
            "127.0.0.1", socket.AF_INET, inventory.Scope.LOOPBACK, 5432, 5432, "tcp"
        )
        container = docker.Container(
            "demo-db-id",
            "demo-db",
            "postgres:demo",
            "running",
            "demo-stack",
            "db",
            False,
            (port,),
        )
        return docker_cli.DockerView((container,)), [
            (container, port, "exact_bind_observed")
        ]

    data.context_docker = docker_context
    common = dict(
        started=time() - 420,
        finished=time() - 419,
        duration=1.0,
        version=snapshots.VERSION,
        platform="linux",
        scope=snapshots.FULL_SCOPE,
        coverage="Available",
        endpoint_count=1,
        verified_count=1,
        logical_bytes=142,
    )
    base = snapshots.SnapshotSummary("before", "before-dev", **common)
    current = snapshots.SnapshotSummary(
        None,
        None,
        **(
            common
            | {
                "endpoint_count": 2,
                "verified_count": 2,
                "started": time(),
                "finished": time(),
            }
        ),
    )
    local = snapshots.Context("demo", "demo-network", "demo-process", 1000)
    owner = (snapshots.Ownership(inventory.OwnerStatus.VERIFIED, 4316, 42, "python"),)
    old = snapshots.Binding(
        snapshots.Key(8000, "tcp", 4, "127.0.0.1"), inventory.Scope.LOOPBACK, owner
    )
    broad = replace(
        old, key=replace(old.key, address="0.0.0.0"), scope=inventory.Scope.WILDCARD
    )
    added = snapshots.Binding(
        snapshots.Key(3000, "tcp", 4, "127.0.0.1"),
        inventory.Scope.LOOPBACK,
        (snapshots.Ownership(inventory.OwnerStatus.VERIFIED, 4204, 24, "node"),),
    )
    before = snapshots.Snapshot(base, local, (), (old,))
    after = snapshots.Snapshot(current, local, (), (added, broad))
    data.snapshot_summaries = lambda: (base,)
    data.compare_snapshots = lambda *_: (
        before,
        after,
        network_diff.compare(before, after),
    )

    def preview(group):
        plan = management.prepare(
            host,
            (management.Request(group.endpoints[0].port, group.endpoints[0].protocol),),
            group.process.pid,
        )
        return data.Preview(
            plan,
            ("Synthetic demonstration: process actions are disabled.",),
            monotonic() + data.PREVIEW_SECONDS,
        )

    def disabled(*_):
        raise management.ActionError(
            "Synthetic demonstration. No local processes or state were changed."
        )

    data.preview_process = preview
    data.execute_preview = data.save_snapshot = disabled
    return install_resources(host)


class DemoDashboard(Dashboard):
    BINDINGS = [
        Binding("f12", "capture_demo", "Save demonstration frame", priority=True)
    ]

    def __init__(self, directory, *, monochrome=False, initial_view=ui.OVERVIEW):
        super().__init__(
            f"{version('portsweep')} / synthetic",
            interval=120,
            monochrome=monochrome,
            initial_view=initial_view,
        )
        self.directory = directory
        self.frames = 0

    def action_capture_demo(self):
        if self.directory:
            self.frames += 1
            self.save_screenshot(
                filename=f"{self.frames:02d}-{VIEWS[self.active].lower().replace(' / ', '-')}.svg",
                path=self.directory,
            )

    def check_action(self, action, parameters):
        return action == "capture_demo" or super().check_action(action, parameters)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--capture-dir",
        type=Path,
        help="write rendered SVG frames here when F12 is pressed",
    )
    parser.add_argument(
        "--no-color", action="store_true", help="use a monochrome theme"
    )
    args = parser.parse_args()
    if args.capture_dir:
        args.capture_dir.mkdir(parents=True, exist_ok=True)
    install_fixtures()
    DemoDashboard(args.capture_dir, monochrome=args.no_color).run()


if __name__ == "__main__":
    main()
