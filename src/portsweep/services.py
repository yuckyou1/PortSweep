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
