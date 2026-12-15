"""Read a strictly local Docker CLI context and a limited container listing."""

import ipaddress
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from portsweep.inventory import Scope, classify_address
from portsweep.local_fs import LocalFilesystem, ordinary_entry

TIMEOUT = 5.0
MAX_OUTPUT = 1024 * 1024
MAX_MAPPINGS = 4096
MAX_METADATA = 1024
CONTEXT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
PIPE_PREFIX = "npipe:////./pipe/"
PIPES = {"docker_engine", "dockerdesktoplinuxengine", "dockerdesktopwindowsengine"}
READ_ONLY_ROUTES = {
    ("container", "ls"),
    ("container", "inspect"),
    ("container", "stats"),
    ("system", "df"),
}
FIELDS = {
    "id": ".ID",
    "name": ".Names",
    "image": ".Image",
    "state": ".State",
    "ports": ".Ports",
    "networks": ".Networks",
    "project": '(.Label "com.docker.compose.project")',
    "service": '(.Label "com.docker.compose.service")',
}
LIST_FORMAT = (
    "{"
    + ",".join(f'"{key}":{{{{json {field}}}}}' for key, field in FIELDS.items())
    + "}"
)


class DockerError(Exception):
    """Docker evidence is unavailable or could not be trusted."""


class DockerTimeout(DockerError):
    """The query exceeded its foreground budget."""


@dataclass(frozen=True, slots=True)
class Mapping:
    address: str
    family: int
    scope: Scope
    host_port: int
    target_port: int
    protocol: str


@dataclass(frozen=True, slots=True)
class Container:
    identifier: str
    name: str
    image: str
    state: str
    project: str | None
    service: str | None
    host_network: bool
    mappings: tuple[Mapping, ...]


def _trusted_executable(fs: LocalFilesystem) -> Path:
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion",
                0,
                winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
            ) as key:
                program_files = winreg.QueryValueEx(key, "ProgramFilesDir")[0]
            choices = (Path(program_files) / "Docker/Docker/resources/bin/docker.exe",)
        except OSError:
            choices = ()
    else:
        choices = (
            Path("/usr/bin/docker"),
            Path("/usr/local/bin/docker"),
            Path("/bin/docker"),
        )
    for candidate in choices:
        try:
            info = fs.entry(candidate)
            if not stat.S_ISREG(info.st_mode) or not ordinary_entry(info):
                continue
            if sys.platform != "win32":
                if not info.st_mode & 0o111:
                    continue
                for item in (candidate, *candidate.parents):
                    if item == item.parent:
                        break
                    attrs = fs.entry(item)
                    if (
                        not ordinary_entry(attrs)
                        or attrs.st_uid != 0
                        or attrs.st_mode & 0o022
                    ):
                        break
                else:
                    continue
                if item != item.parent:
                    continue
            return candidate
        except OSError:
            continue
    raise DockerError("Docker CLI was not found in an approved local installation.")


def _run(executable, arguments, env, *, timeout=TIMEOUT, limit=MAX_OUTPUT, stop=None):
    buffers = bytearray(), bytearray()
    overflow = threading.Event()
    deadline = time.monotonic() + timeout
    if stop is not None and stop.is_set():
        raise DockerError("The Docker collection was cancelled.")
    try:
        child = subprocess.Popen(
            [str(executable), *arguments],
            cwd=executable.parent,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except OSError as exc:
        raise DockerError("Unable to start the local Docker CLI.") from exc

    def drain(pipe, target, cap):
        try:
            while chunk := pipe.read1(8192):
                if len(target) + len(chunk) > cap:
                    overflow.set()
                    return
                target.extend(chunk)
        except OSError:
            overflow.set()

    with child:
        threads = []
        try:
            threads = [
                threading.Thread(target=drain, args=(pipe, buffer, cap), daemon=True)
                for pipe, buffer, cap in zip(
                    (child.stdout, child.stderr),
                    buffers,
                    (limit, min(limit, 65536)),
                    strict=True,
                )
            ]
            for reader in threads:
                reader.start()
            while child.poll() is None:
                if stop is not None and stop.is_set():
                    raise DockerError("The Docker collection was cancelled.")
                if overflow.wait(0.02):
                    raise DockerError("Docker CLI output exceeded the safety limit.")
                if time.monotonic() >= deadline:
                    raise DockerTimeout("The local Docker CLI timed out.")
        finally:
            if child.poll() is None:
                child.kill()
            child.wait()
            for reader in threads:
                if reader.ident is not None:
                    reader.join(max(0, deadline - time.monotonic()))
        if any(reader.is_alive() for reader in threads):
            raise DockerError("Docker CLI output did not close before the deadline.")
        if overflow.is_set():
            raise DockerError("Docker CLI output exceeded the safety limit.")
        if child.returncode:
            raise DockerError(
                "Docker CLI query failed. Check local Docker availability and permissions."
            )
    try:
        return buffers[0].decode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise DockerError("Docker CLI returned invalid text.") from exc


def _local_endpoint(endpoint, fs: LocalFilesystem) -> str:
    if sys.platform == "win32":
        if (
            endpoint.isascii()
            and endpoint.casefold().startswith(PIPE_PREFIX)
            and endpoint[len(PIPE_PREFIX) :].casefold() in PIPES
        ):
            return endpoint
    elif sys.platform.startswith("linux") and endpoint.startswith("unix://"):
        path = Path(endpoint.removeprefix("unix://"))
        # /var/run is a standard compatibility alias. Trust only its well-known target.
        if path == Path("/var/run/docker.sock"):
            try:
                if os.readlink("/var/run") in ("/run", "../run"):
                    path = Path("/run/docker.sock")
            except OSError:
                pass
        try:
            info = fs.entry(path)
        except OSError as exc:
            raise DockerError(
                "The local Docker socket is unavailable or unsafe."
            ) from exc
        if (
            ordinary_entry(info)
            and stat.S_ISSOCK(info.st_mode)
            and info.st_uid in (0, os.getuid())
        ):
            return f"unix://{path}"
    raise DockerError(
        "Docker endpoint refused. Select a supported local pipe or Unix socket."
    )


def _check_file(fs, path, *, missing=False):
    try:
        info = fs.entry(path)
    except FileNotFoundError:
        if missing:
            return
        raise
    if (
        not ordinary_entry(info)
        or not stat.S_ISREG(info.st_mode)
        or info.st_size > 256 * 1024
    ):
        raise DockerError(
            "Docker context metadata is not an ordinary bounded local file."
        )


def _effective_endpoint(executable, fs, env, overrides, home, *, run=None):
    run = _run if run is None else run
    host = overrides.get("DOCKER_HOST")
    context = overrides.get("DOCKER_CONTEXT")
    if host and context == "default":
        raise DockerError(
            "Docker endpoint is ambiguous with both DOCKER_HOST and the default context."
        )
    if host and not context:
        return _local_endpoint(host, fs)
    if context and not CONTEXT_NAME.fullmatch(context):
        raise DockerError("Docker context name is invalid.")
    config = Path(overrides.get("DOCKER_CONFIG") or home / ".docker")
    try:
        fs.verify(config)
        _check_file(fs, config / "config.json", missing=True)
        if not context:
            context = run(
                executable,
                ["--config", str(config), "context", "show"],
                env,
                limit=4096,
            ).strip()
        if not CONTEXT_NAME.fullmatch(context):
            raise DockerError("Docker context could not be determined.")
        if context != "default":
            import hashlib

            key = hashlib.sha256(context.encode("utf-8")).hexdigest()
            _check_file(fs, config / "contexts" / "meta" / key / "meta.json")
        candidate = run(
            executable,
            [
                "--config",
                str(config),
                "context",
                "inspect",
                "--format",
                "{{.Endpoints.docker.Host}}",
                context,
            ],
            env,
            limit=4096,
        ).strip()
    except OSError as exc:
        raise DockerError(
            "Docker context configuration could not be verified as local."
        ) from exc
    return _local_endpoint(candidate, fs)


def _port_range(value):
    if not re.fullmatch(r"[0-9]{1,5}(?:-[0-9]{1,5})?", value):
        raise ValueError("invalid port")
    raw = [int(number) for number in value.split("-")]
    first, last = raw[0], raw[-1]
    if not 1 <= first <= last <= 65535 or last - first >= MAX_MAPPINGS:
        raise ValueError("invalid port range")
    return range(first, last + 1)


def _mappings(ports):
    result = []
    for entry in ports.split(","):
        entry = entry.strip()
        if not entry:
            continue
        if "->" not in entry:
            exposed, _, protocol = entry.partition("/")
            if protocol not in ("tcp", "udp", "sctp"):
                raise ValueError("invalid exposed port")
            _port_range(exposed)
            continue
        host, _, target = entry.partition("->")
        address, separator, host_range = host.rpartition(":")
        target_range, separator2, protocol = target.partition("/")
        if (
            not separator
            or not separator2
            or not address
            or protocol not in ("tcp", "udp", "sctp")
        ):
            raise ValueError("invalid published port")
        if address.startswith("[") and address.endswith("]"):
            address = address[1:-1]
        parsed = ipaddress.ip_address(address)
        family = socket.AF_INET6 if parsed.version == 6 else socket.AF_INET
        address, scope = classify_address(address, family)
        host_ports, targets = _port_range(host_range), _port_range(target_range)
        if (
            len(host_ports) != len(targets)
            or len(result) + len(host_ports) > MAX_MAPPINGS
        ):
            raise ValueError("published port range limit")
        result.extend(
            Mapping(address, family, scope, hp, tp, protocol)
            for hp, tp in zip(host_ports, targets, strict=True)
        )
    return tuple(
        sorted(
            set(result),
            key=lambda row: (row.host_port, row.protocol, row.address, row.target_port),
        )
    )


def _parse(raw):
    result = []
    identifiers = set()
    total = 0
    try:
        for line in raw.splitlines():
            row = json.loads(line)
            if (
                not isinstance(row, dict)
                or set(row) != set(FIELDS)
                or any(
                    not isinstance(value, str)
                    or len(value)
                    > (128 * 1024 if key in ("ports", "networks") else MAX_METADATA)
                    for key, value in row.items()
                )
                or not re.fullmatch(r"[0-9a-f]{12,64}", row["id"])
                or row["id"] in identifiers
            ):
                raise ValueError("unexpected container fields")
            identifiers.add(row["id"])
            mappings = _mappings(row["ports"])
            total += len(mappings)
            if total > MAX_MAPPINGS or len(result) >= 1024:
                raise ValueError("Docker listing limit")
            result.append(
                Container(
                    row["id"],
                    row["name"],
                    row["image"],
                    row["state"],
                    row["project"] or None,
                    row["service"] or None,
                    "host" in row["networks"].split(","),
                    mappings,
                )
            )
    except (ValueError, RecursionError) as exc:
        raise DockerError(
            "Docker returned malformed or excessive mapping data."
        ) from exc
    return tuple(
        sorted(
            result, key=lambda item: (item.project or "", item.name, item.identifier)
        )
    )


@contextmanager
def local_query(*, budget=None, stop=None):
    """Resolve one verified local target and isolate all queries for this capture."""
    deadline = None if budget is None else time.monotonic() + budget

    def run(executable, arguments, env, *, limit=MAX_OUTPUT, timeout=TIMEOUT):
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise DockerTimeout("The Docker collection deadline expired.")
            timeout = min(timeout, remaining)
        optional = {"stop": stop} if stop is not None else {}
        return _run(
            executable, arguments, env, limit=limit, timeout=timeout, **optional
        )

    try:
        if stop is not None and stop.is_set():
            raise DockerError("The Docker collection was cancelled.")
        fs = LocalFilesystem()
        executable = _trusted_executable(fs)
        env = {
            key: os.environ[key]
            for key in ("SYSTEMROOT", "WINDIR")
            if key in os.environ
        }
        home = Path.home()
        endpoint = _effective_endpoint(executable, fs, env, os.environ, home, run=run)
        temp_root = (
            Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local") / "Temp"
            if sys.platform == "win32"
            else Path("/tmp")
        )
        with (
            fs.directory(temp_root),
            tempfile.TemporaryDirectory(
                prefix="portsweep-docker-", dir=temp_root
            ) as config,
        ):
            # Pin the approved transport explicitly and isolate context, TLS, plugin and
            # credential configuration from the daemon-facing subprocess.
            def query(arguments, **limits):
                if tuple(arguments[:2]) not in READ_ONLY_ROUTES:
                    raise DockerError(
                        "Docker query is outside the read-only inventory routes."
                    )
                return run(
                    executable,
                    ["--config", config, "--host", endpoint, *arguments],
                    env,
                    **limits,
                )

            yield query
    except (OSError, RuntimeError) as exc:
        raise DockerError("Docker local filesystem checks failed.") from exc


def list_containers() -> tuple[Container, ...]:
    with local_query() as query:
        return _parse(query(["container", "ls", "--format", LIST_FORMAT]))
