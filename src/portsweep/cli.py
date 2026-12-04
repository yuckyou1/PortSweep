"""Command-line entry point for the Phase 0 scaffold."""

import argparse
from importlib.metadata import version


def main(argv: list[str] | None = None) -> int:
    """Show help or the installed version."""
    parser = argparse.ArgumentParser(
        prog="portsweep",
        description="Find the services you forgot were running.",
        epilog="Phase 0 scaffold. See the project documentation for planned commands.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('portsweep')}"
    )
    parser.parse_args(argv)
    parser.print_help()
    return 0
