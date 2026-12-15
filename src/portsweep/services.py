"""Conservative service hints based on verified process metadata."""

import re
from dataclasses import dataclass
from pathlib import PureWindowsPath

from portsweep.inventory import Endpoint

SERVICES = {
    "postgres": ("PostgreSQL", {5432}),
    "postmaster": ("PostgreSQL", {5432}),
    "mysqld": ("MySQL-compatible server", {3306, 33060}),
    "mariadbd": ("MariaDB", {3306}),
    "redis-server": ("Redis", {6379}),
    "mongod": ("MongoDB", {27017}),
    "mongos": ("MongoDB router", {27017}),
    "node": ("Node.js application", {3000, 5173, 8080}),
    "nodejs": ("Node.js application", {3000, 5173, 8080}),
    "dockerd": ("Docker daemon", {2375, 2376}),
    "docker-proxy": ("Docker port proxy", set()),
    "com.docker.backend": ("Docker Desktop backend", set()),
    "java": ("Java application", {8080, 8443}),
    "javaw": ("Java application", {8080, 8443}),
    "nginx": ("Nginx", {80, 443}),
    "httpd": ("Apache HTTP Server", {80, 443}),
    "apache2": ("Apache HTTP Server", {80, 443}),
    "sshd": ("SSH server", {22}),
    "elasticsearch": ("Elasticsearch", {9200, 9300}),
    "elasticsearch-service-x64": ("Elasticsearch", {9200, 9300}),
}

PYTHON_PORTS = {5000, 8000, 8080, 8888}
PYTHON_NAME = re.compile(r"python(?:[0-9]+(?:\.[0-9]+)*)?w?$")
DEVELOPMENT_RUNTIMES = {"node", "nodejs", "java", "javaw"}
DOCKER_INFRASTRUCTURE = frozenset(
    {
        "dockerd",
        "docker-proxy",
        "com.docker.backend",
        "com.docker.proxy",
        "com.docker.service",
        "com.docker.vpnkit",
        "vpnkit",
        "vpnkit-bridge",
        "containerd",
        "containerd-shim",
        "containerd-shim-runc-v1",
        "containerd-shim-runc-v2",
        "rootlesskit",
        "rootlesskit-docker-proxy",
    }
)

BROWSERS = frozenset(
    {
        "arc",
        "brave",
        "chrome",
        "chromium",
        "firefox",
        "msedge",
        "opera",
        "safari",
        "vivaldi",
    }
)
SYSTEM_SERVICES = frozenset(
    {
        "csrss",
        "init",
        "kthreadd",
        "launchd",
        "lsass",
        "services",
        "smss",
        "svchost",
        "system",
        "systemd",
        "wininit",
        "winlogon",
    }
)
VIRTUALIZATION = frozenset(
    {
        "hyper-v",
        "vmcompute",
        "vmmem",
        "vmmemwsl",
        "vmms",
        "vmwp",
        "wsl",
        "wslhost",
        "wslrelay",
        "wslservice",
    }
)
SHARED_SERVICES = frozenset({"apache2", "caddy", "httpd", "nginx", "sshd", "traefik"})


def basename(value: str | None) -> str:
    return PureWindowsPath(value).name.casefold().removesuffix(".exe") if value else ""


def excludes_project(name: str | None, executable: str | None) -> bool:
    names = {basename(name), basename(executable)}
    return is_docker_infrastructure(name, executable) or bool(
        names & (BROWSERS | SYSTEM_SERVICES | VIRTUALIZATION | SHARED_SERVICES)
    )


def is_docker_infrastructure(name: str | None, executable: str | None) -> bool:
    names = {
        PureWindowsPath(value).name.casefold().removesuffix(".exe")
        for value in (name, executable)
        if value
    }
    if names & DOCKER_INFRASTRUCTURE:
        return True
    if not executable:
        return False
    path = PureWindowsPath(executable)
    parts = tuple(part.casefold() for part in path.parts[1:])
    if path.drive and path.is_absolute():
        return parts[:3] in (
            ("program files", "docker", "docker"),
            ("program files (x86)", "docker", "docker"),
        )
    return path.root == "\\" and parts[:3] in (
        ("usr", "lib", "docker"),
        ("usr", "libexec", "docker"),
        ("usr", "lib", "docker-desktop"),
        ("opt", "docker-desktop", "bin"),
    )


@dataclass(frozen=True, slots=True)
class ServiceHint:
    label: str
    evidence: str
    development_candidate: bool = False


def identify_service(endpoint: Endpoint) -> ServiceHint | None:
    process = endpoint.process
    if process is None:
        return None
    sources = [(process.executable, "Executable"), (process.name, "Process name")]
    for raw, field in sources:
        if not raw:
            continue
        basename = PureWindowsPath(raw).name
        executable = basename.casefold().removesuffix(".exe")
        is_python = bool(PYTHON_NAME.fullmatch(executable))
        if is_python:
            conventional = endpoint.protocol == "tcp" and endpoint.port in PYTHON_PORTS
            label = (
                "Possible Python development server"
                if conventional
                else "Python application"
            )
            service = (label, PYTHON_PORTS)
        else:
            service = SERVICES.get(executable)
        if service:
            label, ports = service
            evidence = f"{field} {basename}"
            conventional = endpoint.protocol == "tcp" and endpoint.port in ports
            if conventional:
                evidence += f" and conventional TCP port {endpoint.port}"
            development = conventional and (
                is_python or executable in DEVELOPMENT_RUNTIMES
            )
            return ServiceHint(label, evidence, development)
    return None
