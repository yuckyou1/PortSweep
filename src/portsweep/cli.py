"""Command-line entry point for PortSweep."""

import argparse
import os
from importlib.metadata import version
from shutil import get_terminal_size

from rich.console import Console

from portsweep import diagnostics, output
from portsweep.inventory import Scope, collect, sort_endpoints


def _port(value: str) -> tuple[int, str | None]:
    number, sep, protocol = value.partition("/")
    protocol = protocol.lower()
    if (
        not number.isascii()
        or not number.isdecimal()
        or len(number) > 5
        or not 1 <= int(number) <= 65535
        or (sep and protocol not in ("tcp", "udp"))
    ):
        raise argparse.ArgumentTypeError(
            "use a port from 1 to 65535, optionally followed by /tcp or /udp"
        )
    return int(number), protocol or None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="portsweep",
        description="Find the services you forgot were running.",
        epilog="Observe local bindings and the processes behind them.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('portsweep')}"
    )
    parser.add_argument(
        "--no-color", action="store_true", help="disable terminal colors"
    )
    commands = parser.add_subparsers(dest="command")
    scan = commands.add_parser("scan", help="list local TCP listeners and UDP bindings")
    inspect = commands.add_parser(
        "inspect", help="show all visible owners and details for a port"
    )
    doctor = commands.add_parser(
        "doctor", help="check platform capabilities and limitations"
    )
    for command in (scan, inspect, doctor):
        command.add_argument(
            "--no-color",
            action="store_true",
            default=argparse.SUPPRESS,
            help="disable terminal colors",
        )
    protocols = scan.add_mutually_exclusive_group()
    protocols.add_argument(
        "--tcp",
        dest="protocol",
        action="store_const",
        const="tcp",
        help="show TCP listeners only",
    )
    protocols.add_argument(
        "--udp",
        dest="protocol",
        action="store_const",
        const="udp",
        help="show UDP bindings only",
    )
    scan.add_argument(
        "--non-loopback",
        action="store_true",
        help="show wildcard and specific-interface bindings",
    )
    scan.add_argument(
        "--sort",
        choices=("port", "memory", "uptime"),
        default="port",
        help="sort by port, or highest memory or longest uptime first",
    )
    inspect.add_argument("endpoint", type=_port, metavar="PORT[/tcp|/udp]")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0

    def console(**kwargs) -> Console:
        colorless = args.no_color or "NO_COLOR" in os.environ
        output = Console(
            no_color=colorless,
            color_system=None if colorless else "auto",
            markup=False,
            highlight=False,
            **kwargs,
        )
        if output.is_dumb_terminal:
            output.size = get_terminal_size()
        return output

    stdout = console()
    if args.command == "doctor":
        diagnostics.show(stdout, version("portsweep"))
        return 0
    if args.command == "inspect":
        port, protocol = args.endpoint
        inventory = collect(protocol=protocol, port=port)
    else:
        inventory = collect(protocol=args.protocol)
    if not inventory.usable:
        console(stderr=True).print(
            "Socket inventory unavailable. Run portsweep doctor for details."
        )
        return 1

    if args.command == "scan":
        endpoints = inventory.endpoints
        if args.non_loopback:
            endpoints = tuple(
                row
                for row in endpoints
                if row.scope in (Scope.WILDCARD, Scope.SPECIFIC)
            )
        output.scan(stdout, sort_endpoints(endpoints, args.sort), inventory, args.sort)
    else:
        output.inspect(stdout, port, protocol, inventory)
    return 0
