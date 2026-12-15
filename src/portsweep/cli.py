"""Command-line entry point for PortSweep."""

import argparse
import math
import os
from importlib.metadata import version
from pathlib import Path
from shutil import get_terminal_size

from rich.console import Console

from portsweep import diagnostics, output
from portsweep.inventory import collect, sort_endpoints
from portsweep.monitor import DEFAULT_INTERVAL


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


def _watch_port(value: str) -> int:
    number, protocol = _port(value)
    if protocol is not None:
        raise argparse.ArgumentTypeError(
            "use a port number and select protocol with --tcp or --udp"
        )
    return number


def _check_address(value: str):
    from portsweep.conflicts import parse_address

    try:
        return parse_address(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "use a numeric IPv4 or IPv6 address, optionally with an IPv6 zone"
        ) from exc


def _candidate_range(value: str) -> tuple[int, int]:
    from portsweep.conflicts import MAX_RANGE, MIN_CANDIDATE_PORT

    first, _, last = value.partition("-")
    start, end = _watch_port(first), _watch_port(last)
    if not MIN_CANDIDATE_PORT <= start <= end or end - start + 1 > MAX_RANGE:
        raise argparse.ArgumentTypeError(
            f"use an inclusive range of at most {MAX_RANGE} ports starting at {MIN_CANDIDATE_PORT} or higher"
        )
    return start, end


def _seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        seconds = 0
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("use a finite, positive number of seconds")
    return seconds


def _interval(value: str) -> float:
    seconds = _seconds(value)
    if not 1 <= seconds <= 86400:
        raise argparse.ArgumentTypeError("interval must be between 1 and 86400 seconds")
    return seconds


def _days(value: str) -> int:
    if (
        not value.isascii()
        or not value.isdecimal()
        or len(value) > 5
        or not 1 <= int(value) <= 36500
    ):
        raise argparse.ArgumentTypeError("use a whole number of days from 1 to 36500")
    return int(value)


def _snapshot_name(value: str) -> str:
    from portsweep.snapshots import valid_name

    if not valid_name(value):
        raise argparse.ArgumentTypeError(
            "use 1 to 48 ASCII letters, digits, underscores or hyphens, starting with a letter or digit"
        )
    return value


def _no_color(command):
    command.add_argument(
        "--no-color",
        action="store_true",
        default=argparse.SUPPRESS,
        help="disable terminal colors",
    )


def _protocol_filters(command, *, bind_scope=True):
    protocols = command.add_mutually_exclusive_group()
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
    if bind_scope:
        command.add_argument(
            "--non-loopback",
            action="store_true",
            help="show wildcard and specific-interface bindings",
        )


def _termination_timeout(value):
    timeout = _seconds(value)
    if timeout > 3600:
        raise argparse.ArgumentTypeError("timeout must be at most 3600 seconds")
    return timeout


def _process_term(value: str) -> str:
    term = value.strip()
    if not term:
        raise argparse.ArgumentTypeError("use a nonempty process name")
    return term


def _minimum_rss(value: str) -> int:
    try:
        amount = float(value) * 2**20
    except ValueError:
        amount = math.nan
    if not math.isfinite(amount) or amount < 0:
        raise argparse.ArgumentTypeError("use a finite, nonnegative number of MiB")
    return math.ceil(amount)


def _bounded(minimum, maximum):
    def parse(value):
        if (
            not value.isascii()
            or not value.isdecimal()
            or len(value) > len(str(maximum))
            or not minimum <= int(value) <= maximum
        ):
            raise argparse.ArgumentTypeError(
                f"use a whole number from {minimum} to {maximum}"
            )
        return int(value)

    return parse


def _review_options(command):
    from portsweep.review import Policy

    defaults = Policy()
    command.add_argument("--port", type=_watch_port, help="show one local port")
    command.add_argument(
        "--non-loopback",
        action="store_true",
        help="show wildcard and specific-interface binds",
    )
    command.add_argument(
        "--days", type=_days, default=7, help="UTC lookback in days (default 7)"
    )
    command.add_argument(
        "--sort", choices=("port", "memory", "uptime", "last-activity"), default="port"
    )
    for name, convert, description in (
        ("min_samples", _bounded(2, 1000000), "minimum eligible samples"),
        ("min_span", _seconds, "minimum eligible elapsed seconds in one session"),
        ("min_coverage", _bounded(1, 100), "minimum percentage of eligible slots"),
        ("max_gap", _bounded(0, 1000000), "maximum consecutive slots without evidence"),
        ("max_age", _seconds, "maximum age of the latest eligible sample, in seconds"),
        (
            "recent_minutes",
            _bounded(1, 525600),
            "recent TCP activity window, in minutes",
        ),
    ):
        command.add_argument(
            "--" + name.replace("_", "-"),
            type=convert,
            default=getattr(defaults, name),
            help=f"{description} (default {getattr(defaults, name):g})",
        )


class ExactArgumentParser(argparse.ArgumentParser):
    """Require complete option names, including destructive authorization flags."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        super().error(output.literal(message))


def _parser() -> argparse.ArgumentParser:
    parser = ExactArgumentParser(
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
    top = commands.add_parser("top", help="open the interactive workstation dashboard")
    top.add_argument(
        "--refresh",
        type=_bounded(2, 120),
        default=4,
        metavar="SECONDS",
        help="seconds between refreshes, 2 to 120 (default 4)",
    )
    scan = commands.add_parser("scan", help="list local TCP listeners and UDP bindings")
    check = commands.add_parser("check", help="passively check local development ports")
    check.add_argument("ports", nargs="+", type=_watch_port, metavar="PORT")
    check.add_argument(
        "--address", type=_check_address, help="assess a numeric local address"
    )
    check.add_argument("--json", action="store_true", help="write versioned JSON")
    check.add_argument(
        "--docker", action="store_true", help="show local Docker mappings separately"
    )
    check.add_argument(
        "--include-local-identifiers",
        action="store_true",
        help="include observed address, PID and verified name in JSON",
    )
    free = commands.add_parser(
        "free", help="inspect a conflict and preview its resolution"
    )
    free.add_argument(
        "--docker", action="store_true", help="show or exclude local Docker mappings"
    )
    free.add_argument("port", type=_watch_port, metavar="PORT")
    free.add_argument(
        "--pid", type=_bounded(1, 4294967295), help="select a verified owner"
    )
    mode = free.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="preview complete termination impact"
    )
    mode.add_argument(
        "--suggest", action="store_true", help="list unreserved candidate ports"
    )
    free.add_argument(
        "--address", type=_check_address, help="candidate address with --suggest"
    )
    free.add_argument(
        "--range",
        dest="port_range",
        type=_candidate_range,
        metavar="START-END",
        help="candidate range with --suggest",
    )
    free.add_argument(
        "--count", type=int, help="number of candidates with --suggest (default 3)"
    )
    for command in (check, free):
        _protocol_filters(command, bind_scope=False)
        command.set_defaults(protocol="tcp")
    inspect = commands.add_parser(
        "inspect", help="show all visible owners and details for a port"
    )
    inspect.add_argument(
        "--project",
        action="store_true",
        help="explain development classification and inferred project evidence",
    )
    inspect.add_argument(
        "--show-paths", action="store_true", help="show project roots with --project"
    )
    inspect.add_argument(
        "--docker", action="store_true", help="show local Docker mappings separately"
    )
    projects = commands.add_parser(
        "projects", help="group visible listeners by inferred project"
    )
    projects.add_argument(
        "--compact", action="store_true", help="shorten per-process evidence"
    )
    projects.add_argument(
        "--path", type=Path, help="confine attribution to this local directory"
    )
    projects.add_argument("--process", type=_process_term, metavar="NAME")
    projects.add_argument("--port", type=_watch_port)
    projects.add_argument("--sort", choices=("name", "memory"), default="name")
    projects.add_argument(
        "--json", action="store_true", help="write redacted versioned JSON"
    )
    projects.add_argument(
        "--show-paths",
        action="store_true",
        help="show inferred roots in terminal output",
    )
    docker = commands.add_parser(
        "docker", help="observe local Docker mappings and resources"
    )
    docker.add_argument(
        "--compact", action="store_true", help="show a denser container list"
    )
    docker.add_argument(
        "--port", type=_watch_port, help="filter by published host port"
    )
    docker.add_argument(
        "--project",
        dest="mapping_project",
        type=_process_term,
        metavar="PROJECT",
        help="filter mappings by exact Compose project name",
    )
    docker.add_argument(
        "--json",
        dest="mapping_json",
        action="store_true",
        help="write redacted versioned mapping JSON",
    )
    actions = docker.add_subparsers(dest="docker_action")
    audit = actions.add_parser("audit", help="summarize active and inactive containers")
    storage_view = actions.add_parser(
        "storage", help="show Docker-reported storage categories"
    )
    stats = actions.add_parser(
        "stats", help="sample a bounded set of running containers"
    )
    duplicates = actions.add_parser(
        "duplicates", help="compare potential redundant previews"
    )
    for resource in (audit, storage_view, stats, duplicates):
        resource.add_argument(
            "--json", action="store_true", help="write redacted resource JSON"
        )
        _no_color(resource)
    for resource in (audit, stats, duplicates):
        resource.add_argument(
            "--project", type=_process_term, help="filter by exact Compose project name"
        )
    for resource, maximum, default in (
        (audit, 100, 20),
        (stats, 16, 8),
        (duplicates, 100, 20),
    ):
        resource.add_argument(
            "--limit",
            type=_bounded(1, maximum),
            default=default,
            metavar="N",
            help=f"limit shown observations, up to {maximum} (default {default})",
        )
    for resource in (audit, duplicates):
        resource.add_argument(
            "--status",
            choices=(
                "running",
                "restarting",
                "exited",
                "created",
                "paused",
                "dead",
                "unknown",
            ),
            help="filter by observed lifecycle state",
        )
    audit.add_argument(
        "--sort", choices=("project", "name", "created", "status"), default="project"
    )
    stats.add_argument(
        "--sort",
        choices=("name", "cpu", "memory"),
        default="name",
        help="sort the sampled set",
    )
    storage_view.add_argument(
        "--virtual-disk",
        action="store_true",
        help="check metadata at the default Docker Desktop WSL disk path",
    )
    doctor = commands.add_parser(
        "doctor", help="check platform capabilities and limitations"
    )
    watch = commands.add_parser(
        "watch", help="sample local endpoints and TCP activity in the foreground"
    )
    history = commands.add_parser(
        "history", help="summarize previously recorded observations"
    )
    idle = commands.add_parser(
        "idle", help="review visible services using recorded evidence"
    )
    _review_options(idle)
    idle.add_argument(
        "--explain",
        action="store_true",
        help="show evidence and thresholds for all findings",
    )
    kill = commands.add_parser(
        "kill", help="preview and explicitly authorize local process termination"
    )
    _protocol_filters(kill, bind_scope=False)
    kill.add_argument("port", type=_watch_port, metavar="PORT")
    kill.add_argument(
        "--pid",
        type=_bounded(1, 4294967295),
        help="select a verified owner on this port",
    )
    kill.add_argument(
        "--force",
        action="store_true",
        help="use SIGKILL on Linux; same immediate action on Windows",
    )
    kill.add_argument(
        "--timeout",
        type=_termination_timeout,
        default=5.0,
        help="seconds to wait for verified exit (default 5)",
    )
    authorization = kill.add_mutually_exclusive_group()
    authorization.add_argument(
        "--dry-run", action="store_true", help="preview and check protections only"
    )
    authorization.add_argument(
        "--yes", action="store_true", help="explicitly authorize the selected target"
    )
    cleanup = commands.add_parser(
        "cleanup", help="review and interactively select local process instances"
    )
    _review_options(cleanup)
    cleanup.add_argument(
        "--dry-run",
        action="store_true",
        help="preview current candidates without selection",
    )
    report = commands.add_parser("report", help="export redacted JSON or CSV")
    exports = report.add_subparsers(dest="report_source", required=True)
    report_scan = exports.add_parser("scan", help="export the current inventory")
    report_history = exports.add_parser("history", help="export recorded summaries")
    report_idle = exports.add_parser("idle", help="export service review findings")
    _protocol_filters(report_scan)
    for command in (report_scan, report_history):
        command.add_argument("--port", type=_watch_port, help="show one local port")
    report_history.add_argument(
        "--days", type=_days, default=7, help="UTC lookback in days (default 7)"
    )
    _review_options(report_idle)
    for command in (report_scan, report_history, report_idle):
        command.add_argument("--format", choices=("json", "csv"), default="json")
        command.add_argument(
            "--output", type=Path, help="create a new file instead of writing to stdout"
        )
        command.add_argument(
            "--include-local-identifiers",
            action="store_true",
            help="include local address, PID, process name and creation time",
        )
    storage = commands.add_parser(
        "storage", help="review local storage or prune history"
    )
    actions = storage.add_subparsers(dest="storage_action", required=True)
    status = actions.add_parser(
        "status", help="show database location, size, version, and usage"
    )
    prune = actions.add_parser(
        "prune", help="preview and explicitly delete older history"
    )
    snapshot = commands.add_parser(
        "snapshot", help="save and manage named local inventories"
    )
    snapshots = snapshot.add_subparsers(dest="snapshot_action", required=True)
    snap_save = snapshots.add_parser(
        "save", help="capture and save the observed local inventory"
    )
    snap_list = snapshots.add_parser(
        "list", help="list saved snapshots and their logical sizes"
    )
    snap_inspect = snapshots.add_parser("inspect", help="show a saved snapshot")
    snap_delete = snapshots.add_parser(
        "delete", help="preview and explicitly delete a snapshot"
    )
    for entry in (snap_save, snap_inspect, snap_delete):
        entry.add_argument("name", type=_snapshot_name, metavar="NAME")
    snap_inspect.add_argument("--json", action="store_true", help="print redacted JSON")
    deletion = snap_delete.add_mutually_exclusive_group()
    deletion.add_argument(
        "--dry-run", action="store_true", help="preview without deleting"
    )
    deletion.add_argument(
        "--yes",
        action="store_true",
        help="explicitly authorize deleting this named snapshot",
    )
    diff = commands.add_parser(
        "diff", help="compare a saved snapshot with current or saved state"
    )
    diff.add_argument("baseline", type=_snapshot_name, metavar="BASELINE")
    diff.add_argument("target", nargs="?", type=_snapshot_name, metavar="TARGET")
    presentation = diff.add_mutually_exclusive_group()
    presentation.add_argument("--json", action="store_true", help="print redacted JSON")
    presentation.add_argument(
        "--compact", action="store_true", help="use one line per change"
    )
    system = commands.add_parser(
        "system", help="observe local CPU, memory and disk usage"
    )
    system.add_argument("--memory", action="store_true", help="show memory and paging")
    system.add_argument("--cpu", action="store_true", help="sample CPU utilization")
    system.add_argument(
        "--disk", action="store_true", help="show local filesystem capacity"
    )
    system.add_argument(
        "--disk-path",
        action="append",
        metavar="PATH",
        help="measure a local directory's filesystem (repeat up to 8 times)",
    )
    system.add_argument(
        "--processes", action="store_true", help="include a bounded process inventory"
    )
    system.add_argument(
        "--group",
        choices=("process", "application", "tree", "project"),
        help="group process observations (default: application)",
    )
    system.add_argument(
        "--sort",
        choices=("memory", "cpu", "name", "count"),
        help="rank process groups by a selected metric",
    )
    system.add_argument(
        "--limit",
        type=_bounded(1, 200),
        metavar="N",
        help="show at most N ranked groups (default: 20)",
    )
    system.add_argument(
        "--process",
        type=_process_term,
        metavar="NAME",
        help="filter by case-insensitive process name substring",
    )
    system.add_argument(
        "--private-memory",
        action="store_true",
        help="attempt private or unique memory for a bounded subset",
    )
    system.add_argument(
        "--network",
        action="store_true",
        help="correlate observed TCP listeners and UDP bindings",
    )
    system.add_argument(
        "--classify",
        action="store_true",
        help="apply developer-service evidence (implies --network)",
    )
    system.add_argument("--json", action="store_true", help="print redacted JSON")
    diagnose = commands.add_parser(
        "diagnose", help="review evidence across local resource sources"
    )
    diagnosis_mode = diagnose.add_mutually_exclusive_group()
    diagnosis_mode.add_argument(
        "--quick",
        action="store_const",
        const="quick",
        dest="diagnosis_mode",
        help="collect a bounded overview (default)",
    )
    diagnosis_mode.add_argument(
        "--deep",
        action="store_const",
        const="deep",
        dest="diagnosis_mode",
        help="also collect native project, Docker detail and storage evidence",
    )
    diagnose.add_argument(
        "--category",
        choices=("network", "system", "docker", "storage"),
        action="append",
        help="collect these categories (repeatable)",
    )
    diagnose.add_argument(
        "--severity",
        choices=("info", "warning"),
        help="show findings at or above this severity",
    )
    diagnose.add_argument(
        "--explain",
        metavar="RULE_ID",
        help="describe a rule without collecting observations",
    )
    diagnose.add_argument(
        "--expect-port",
        type=_port,
        action="append",
        metavar="PORT[/tcp|udp]",
        help="check an expected local bind (TCP default, repeat up to 16 times)",
    )
    diagnose.add_argument(
        "--address",
        type=_check_address,
        metavar="IP",
        help="apply one expected bind address to all requested ports",
    )
    diagnose.add_argument(
        "--disk-path",
        action="append",
        metavar="PATH",
        help="measure a verified local directory's filesystem (repeat up to 8 times)",
    )
    for name, maximum, help_text in (
        ("--disk-used-percent", 100, "filesystem utilization threshold (default 90)"),
        ("--memory-available-percent", 100, "available memory threshold (default 10)"),
        ("--cpu-used-percent", 100, "single-sample CPU threshold (default 90)"),
        (
            "--working-set-mib",
            999999,
            "application or project RSS threshold (default 2048)",
        ),
        (
            "--inactive-containers",
            5000,
            "inactive container count threshold (default 100)",
        ),
        (
            "--build-cache-gib",
            999999,
            "Docker-reported build cache threshold (default 20)",
        ),
    ):
        diagnose.add_argument(
            name, type=_bounded(1, maximum), metavar="N", help=help_text
        )
    diagnose.add_argument(
        "--json", action="store_true", help="print redacted diagnostic JSON"
    )
    for command in (
        top,
        scan,
        check,
        free,
        inspect,
        projects,
        docker,
        doctor,
        watch,
        history,
        storage,
        status,
        prune,
        idle,
        kill,
        cleanup,
        report,
        report_scan,
        report_history,
        report_idle,
        snapshot,
        snap_save,
        snap_list,
        snap_inspect,
        snap_delete,
        diff,
        system,
        diagnose,
    ):
        _no_color(command)
    for command in (scan, watch):
        _protocol_filters(command)
    scan.add_argument(
        "--group",
        choices=("endpoint", "process"),
        default="endpoint",
        help="show each binding (default) or group by verified process instance",
    )
    scan.add_argument("--compact", action="store_true", help="use a denser layout")
    scan.add_argument(
        "--process",
        type=_process_term,
        metavar="NAME",
        help="match part of a verified process name, ignoring case",
    )
    scan.add_argument(
        "--pid", type=_bounded(1, 4294967295), help="match an observed PID"
    )
    scan.add_argument("--port", type=_watch_port, help="match one local port")
    scan.add_argument(
        "--min-memory",
        type=_minimum_rss,
        metavar="MIB",
        help="require known process RSS of at least this many MiB",
    )
    scan.add_argument(
        "--dev",
        action="store_true",
        help="match verified runtime names on conventional development TCP ports",
    )
    scan.add_argument(
        "--sort",
        choices=("port", "name", "pid", "memory", "uptime", "endpoints"),
        default="port",
        help="sort by port, name, PID, descending RSS or uptime, or group size",
    )
    inspect.add_argument("endpoint", type=_port, metavar="PORT[/tcp|/udp]")
    watch.add_argument("--port", type=_watch_port, help="show a single local port")
    watch.add_argument(
        "--interval",
        type=_interval,
        default=DEFAULT_INTERVAL,
        help=f"seconds between sample starts (default {DEFAULT_INTERVAL:g})",
    )
    watch.add_argument("--duration", type=_seconds, help="stop after this many seconds")
    watch.add_argument(
        "--record",
        action="store_true",
        help="record observations in the per-user history database",
    )
    history.add_argument("--port", type=_watch_port, help="show a single local port")
    history.add_argument(
        "--days", type=_days, default=7, help="UTC lookback in days (default 7)"
    )
    prune.add_argument(
        "--days", type=_days, required=True, help="keep records from this many days"
    )
    confirmation = prune.add_mutually_exclusive_group()
    confirmation.add_argument(
        "--dry-run", action="store_true", help="only preview the deletion"
    )
    confirmation.add_argument(
        "--yes", action="store_true", help="explicitly confirm deletion after preview"
    )
    return parser


def _top(stdout, stderr, args):
    try:
        from portsweep.dashboard import Dashboard
    except ModuleNotFoundError as exc:
        if exc.name != "textual":
            raise
        stderr.print("Dashboard requires the optional TUI extra.")
        stderr.print('pip (same environment): python -m pip install "portsweep[tui]"')
        stderr.print('pipx: pipx install --force "portsweep[tui]"')
        stderr.print('Source checkout: python -m pip install ".[tui]"')
        return 1
    if not output.interactive_terminal(stdout):
        stderr.print(
            "The dashboard needs an interactive terminal. For redirected output, use portsweep scan."
        )
        return 1
    try:
        from portsweep.dashboard_views import OVERVIEW

        status = Dashboard(
            version("portsweep"),
            interval=args.refresh,
            monochrome=args.no_color or "NO_COLOR" in os.environ,
            initial_view=OVERVIEW,
        ).run()
    except KeyboardInterrupt:
        return 130
    return status or 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "scan" and args.sort == "endpoints" and args.group != "process":
        parser.error("scan --sort endpoints requires --group process")
    if args.command == "projects" and args.json and args.show_paths:
        parser.error("projects --show-paths is available with terminal output only")
    if args.command == "inspect" and args.show_paths and not args.project:
        parser.error("inspect --show-paths requires --project")
    if args.command == "check":
        from portsweep.conflicts import MAX_PORTS

        if len(args.ports) > MAX_PORTS:
            parser.error(f"check accepts at most {MAX_PORTS} requested ports")
        if args.include_local_identifiers and not args.json:
            parser.error("check --include-local-identifiers requires --json")
    if args.command == "free":
        from portsweep.conflicts import MAX_CANDIDATES

        if not args.suggest and any(
            value is not None for value in (args.address, args.port_range, args.count)
        ):
            parser.error("free --address, --range and --count require --suggest")
        if args.suggest and args.pid is not None:
            parser.error("free --pid cannot be combined with --suggest")
        if args.count is not None and not 1 <= args.count <= MAX_CANDIDATES:
            parser.error(f"free --count must be between 1 and {MAX_CANDIDATES}")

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
    if args.command == "system":
        from portsweep import system_cli

        return system_cli.run(stdout, console(stderr=True), args, parser)
    if args.command == "diagnose":
        from portsweep import diagnose_cli

        return diagnose_cli.run(stdout, console(stderr=True), args, parser)
    if args.command == "top":
        return _top(stdout, console(stderr=True), args)
    if args.command in ("snapshot", "diff"):
        from portsweep import snapshot_cli

        return snapshot_cli.run(stdout, console(stderr=True), args)
    if args.command == "projects":
        from portsweep import project_cli

        return project_cli.run(stdout, console(stderr=True), args)
    if args.command == "docker":
        if args.docker_action:
            if (
                args.compact
                or args.port is not None
                or args.mapping_project is not None
                or args.mapping_json
            ):
                parser.error(
                    "put Docker resource options after the subcommand and use --port or --compact with mappings"
                )
            from portsweep import docker_resource_cli

            return docker_resource_cli.run(stdout, console(stderr=True), args)
        from portsweep import docker_cli

        args.project = args.mapping_project
        args.json = args.mapping_json
        return docker_cli.run(stdout, args)
    if args.command == "check" or (args.command == "free" and args.suggest):
        from portsweep import conflict_cli

        try:
            if args.command == "check":
                return conflict_cli.check(stdout, console(stderr=True), args)
            return conflict_cli.suggest(stdout, args)
        except KeyboardInterrupt:
            console(stderr=True).print("Interrupted.")
            return 130
    if args.command in ("kill", "cleanup", "free"):
        from portsweep import management_cli
        from portsweep.management import ActionError
        from portsweep.storage import StorageError

        try:
            if args.command == "free":
                from portsweep import conflict_cli

                return conflict_cli.free(stdout, args)
            if args.command == "kill":
                return management_cli.kill(stdout, args)
            return management_cli.cleanup(stdout, args)
        except (ActionError, StorageError) as exc:
            console(stderr=True).print(str(exc))
            return 1
        except KeyboardInterrupt:
            console(stderr=True).print(
                "Interrupted. Any action already sent may still need verification."
            )
            return 130
    if args.command in ("idle", "report"):
        from portsweep import review_cli
        from portsweep.reports import ExportError
        from portsweep.storage import StorageError

        stderr = console(stderr=True)
        try:
            if args.command == "idle":
                return review_cli.idle(stdout, args)
            return review_cli.report(stderr, args)
        except (StorageError, ExportError) as exc:
            stderr.print(str(exc))
            return 1
    if args.command in ("watch", "history", "storage"):
        from portsweep import history_cli
        from portsweep.storage import StorageError

        try:
            if args.command == "watch":
                return history_cli.watch(stdout, args)
            if args.command == "history":
                return history_cli.history(stdout, args.days, args.port)
            return history_cli.manage(stdout, args)
        except StorageError as exc:
            console(stderr=True).print(str(exc))
            return 1
    if args.command == "doctor":
        diagnostics.show(stdout, version("portsweep"))
        return 0
    if args.command == "inspect":
        port, protocol = args.endpoint
        inventory = collect(protocol=protocol, port=port)
    else:
        # Full observed counts come from the same collection as the matched rows.
        inventory = collect(details=args.dev or args.group == "process")
    if not inventory.usable:
        console(stderr=True).print(
            "Socket inventory unavailable. Run portsweep doctor for details."
        )
        if args.command == "inspect" and args.docker:
            from portsweep import docker_cli

            docker_cli.render(
                stdout, docker_cli.capture().for_ports({port}, protocol), inventory
            )
        return 1

    if args.command == "scan":
        from portsweep.inventory_view import ScanFilters

        classifier = None
        if args.dev:
            from portsweep.development import Classifier

            classifier = Classifier(inventory)
        filters = ScanFilters(
            protocol=args.protocol,
            non_loopback=args.non_loopback,
            process=args.process,
            pid=args.pid,
            port=args.port,
            minimum_rss=args.min_memory,
            development=args.dev,
        )
        order = "port" if args.sort == "endpoints" else args.sort
        endpoints = sort_endpoints(
            filters.select(inventory, classifier=classifier), order
        )
        output.scan(
            stdout,
            endpoints,
            inventory,
            args.sort,
            compact=args.compact,
            grouped=args.group == "process",
        )
    else:
        output.inspect(stdout, port, protocol, inventory)
        view = None
        if args.docker:
            from portsweep import docker_cli

            view = docker_cli.capture().for_ports({port}, protocol)
        if args.project:
            from portsweep import project_cli

            project_cli.inspect_context(
                stdout, inventory, show_paths=args.show_paths, docker_view=view
            )
        if view is not None:
            docker_cli.render(stdout, view, inventory)
    return 0
