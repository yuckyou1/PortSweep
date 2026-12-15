"""Correlate read-only developer evidence within a socket capture."""

from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import psutil

from portsweep.inventory import _native_field
from portsweep.inventory_view import verified_process
from portsweep.projects import Attributor
from portsweep.services import (
    BROWSERS,
    PYTHON_NAME,
    SHARED_SERVICES,
    SYSTEM_SERVICES,
    VIRTUALIZATION,
    basename,
    identify_service,
    is_docker_infrastructure,
)

DEVELOPMENT_TOOLS = {
    "npm",
    "npx",
    "pnpm",
    "yarn",
    "pytest",
    "playwright",
    "toxiproxy",
    "webpack-dev-server",
    "storybook",
}
DATABASES = {
    "mariadbd": "MariaDB",
    "mysqld": "MySQL-compatible",
    "postgres": "PostgreSQL",
    "postmaster": "PostgreSQL",
    "redis-server": "Redis",
}
ORDINARY_APPLICATIONS = BROWSERS | {
    "code",
    "excel",
    "explorer",
    "notepad",
    "spotify",
    "winword",
}
FRAMEWORK_LAUNCHERS = {
    "uvicorn": "Python",
    "gunicorn": "Python",
    "vite": "Node.js",
    "next": "Node.js",
    "spring-boot": "Java",
    "quarkus": "Java",
    "jetty": "Java",
}
MARKERS_BY_RUNTIME = {
    "Node.js": {"package.json"},
    "Python": {"pyproject.toml"},
    "Java": {"pom.xml", "build.gradle", "build.gradle.kts"},
    "Go": {"go.mod"},
    "Rust": {"Cargo.toml"},
}


class Category(StrEnum):
    DEVELOPMENT_APPLICATION = "Development application"
    DEVELOPMENT_INFRASTRUCTURE = "Development infrastructure"
    DATABASE_OR_CACHE = "Database or cache service"
    SHARED_INFRASTRUCTURE = "Shared infrastructure"
    SYSTEM_SERVICE = "System service"
    ORDINARY_APPLICATION = "Ordinary application"
    UNKNOWN = "Unknown"


class Confidence(StrEnum):
    CONFIRMED = "confirmed"
    INFERRED = "inferred"
    AMBIGUOUS = "ambiguous"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Classification:
    category: Category
    confidence: Confidence
    evidence: tuple[str, ...]
    limitations: tuple[str, ...] = ()
    runtime: str | None = None
    conventional_only: bool = False


def _runtime(executable):
    if executable in FRAMEWORK_LAUNCHERS:
        return FRAMEWORK_LAUNCHERS[executable]
    if executable in ("node", "nodejs"):
        return "Node.js"
    if PYTHON_NAME.fullmatch(executable):
        return "Python"
    if executable in ("java", "javaw"):
        return "Java"
    return None


def _verified_parent(process):
    """Inspect one parent edge, using native executable metadata without cmdline fallback."""
    try:
        child = psutil.Process(process.pid)
        if child.create_time() != process.created:
            return None
        parent_pid = child.ppid()
        if not 0 < parent_pid != process.pid:
            return None
        parent = psutil.Process(parent_pid)
        started = parent.create_time()
        if not 0 < started <= process.created:
            return None
        executable = _native_field(parent, "exe")
        child = psutil.Process(process.pid)
        if (
            child.create_time() == process.created
            and child.ppid() == parent_pid
            and psutil.Process(parent_pid).create_time() == started
        ):
            return basename(executable)
    except (psutil.Error, OSError, NotImplementedError, ValueError):
        pass
    return None


def _known_role(process, executable):
    if is_docker_infrastructure(process.name, process.executable):
        return Category.SHARED_INFRASTRUCTURE, "Docker infrastructure identity"
    name = basename(process.name)
    names = {name, executable}
    if names & SYSTEM_SERVICES:
        return Category.SYSTEM_SERVICE, "Known system service identity"
    if names & (VIRTUALIZATION | SHARED_SERVICES):
        return (
            Category.SHARED_INFRASTRUCTURE,
            "Known shared service or virtualization identity",
        )
    if names & ORDINARY_APPLICATIONS:
        return Category.ORDINARY_APPLICATION, "Known application identity"
    if executable in DATABASES:
        return (
            Category.DATABASE_OR_CACHE,
            f"{DATABASES[executable]} executable basename",
        )
    if not executable and name in DATABASES:
        return Category.DATABASE_OR_CACHE, f"{DATABASES[name]} process name"
    return None


def _binary_project_runtime(executable, project):
    if (
        project.root is None
        or not executable.is_absolute()
        or not executable.is_relative_to(project.root)
    ):
        return ()
    return tuple(
        runtime
        for runtime in ("Go", "Rust")
        if MARKERS_BY_RUNTIME[runtime].intersection(project.markers)
    )


def _project_binary(path):
    """Admit potential project-local binaries without walking installed application roots."""
    if not path.is_absolute():
        return False
    parts = tuple(part.casefold() for part in path.parts[1:])
    if path.drive:
        return not parts or parts[0] not in {
            "windows",
            "program files",
            "program files (x86)",
            "programdata",
        }
    return (
        parts[:1] not in {("bin",), ("sbin",), ("etc",)}
        and parts[:2]
        not in {("usr", "bin"), ("usr", "sbin"), ("usr", "lib"), ("opt", "bin")}
        and parts[:3] != ("usr", "local", "bin")
    )


class Classifier:
    """Compute each identity's effect once per capture, with optional existing Docker evidence."""

    def __init__(self, inventory, *, attributor=None, docker_view=None):
        self._inventory = inventory
        self._attributor = attributor
        self._results = {}
        self._rows = None
        self._mappings = {
            (row.protocol, row.family, row.address, row.host_port)
            for container in (
                docker_view.containers if docker_view and not docker_view.error else ()
            )
            for row in container.mappings
        }

    @property
    def attributor(self):
        if self._attributor is None:
            self._attributor = Attributor()
        return self._attributor

    def classify(self, row):
        process = verified_process(row)
        if process is None:
            return Classification(
                Category.UNKNOWN,
                Confidence.UNKNOWN,
                (),
                ("Socket owner is unverified",),
            )
        key = (process.pid, process.created)
        if key not in self._results:
            if self._rows is None:
                self._rows = defaultdict(list)
                for endpoint in self._inventory.endpoints:
                    if (owner := verified_process(endpoint)) is not None:
                        self._rows[owner.pid, owner.created].append(endpoint)
            rows = self._rows.get(key, (row,))
            result = self._classify(process, rows)
            limits = result.limitations
            if self._inventory.coverage != "Available":
                limits += ("Socket visibility is partial or unavailable",)
            if any(
                (item.protocol, item.family, item.address, item.port) in self._mappings
                for item in rows
            ):
                limits += (
                    "A Docker mapping reports a matching binding and host ownership is unverified",
                )
            self._results[key] = Classification(
                result.category,
                result.confidence,
                result.evidence,
                limits,
                result.runtime,
                result.conventional_only,
            )
        return self._results[key]

    def matches(self, row):
        process = verified_process(row)
        if row.protocol != "tcp" or process is None:
            return False
        if not process.executable:
            return self._legacy_hint(row)
        if (process.pid, process.created) not in self._results:
            label = basename(process.executable)
            if (
                not _runtime(label)
                and label not in DEVELOPMENT_TOOLS
                and not _project_binary(Path(process.executable))
            ):
                return False
        item = self.classify(row)
        return item.category in (
            Category.DEVELOPMENT_APPLICATION,
            Category.DEVELOPMENT_INFRASTRUCTURE,
        ) and (not item.conventional_only or self._legacy_hint(row))

    @staticmethod
    def _legacy_hint(row):
        hint = identify_service(row)
        return hint is not None and hint.development_candidate

    def _classify(self, process, rows):
        executable = basename(process.executable)
        if role := _known_role(process, executable):
            category, evidence = role
            # A conflicting executable/name pair can protect attribution but cannot confirm a role.
            stable_name = not process.name or basename(process.name) == executable
            return Classification(
                category,
                Confidence.CONFIRMED
                if executable and stable_name
                else Confidence.INFERRED,
                (evidence,),
                (
                    "The executable filename does not establish binary provenance or purpose",
                ),
            )

        runtime = _runtime(executable)
        if not any(row.protocol == "tcp" for row in rows):
            return Classification(
                Category.UNKNOWN,
                Confidence.UNKNOWN,
                (),
                ("No TCP listener was observed for this instance",),
                runtime,
            )
        executable_path = Path(process.executable) if process.executable else None
        limitations = (
            "Listener ownership and manifest declarations do not prove the running framework or purpose",
        )
        if executable_path is not None and (
            runtime
            or executable in DEVELOPMENT_TOOLS
            or _project_binary(executable_path)
        ):
            project = self.attributor.attribute(process)
            if project.method == "identity_changed":
                return Classification(
                    Category.UNKNOWN,
                    Confidence.UNKNOWN,
                    (),
                    (project.evidence,),
                    runtime,
                )
            if project.method == "ambiguous":
                return Classification(
                    Category.UNKNOWN,
                    Confidence.AMBIGUOUS,
                    (),
                    (project.evidence,),
                    runtime,
                )
            binary_runtimes = (
                _binary_project_runtime(executable_path, project) if not runtime else ()
            )
            if len(binary_runtimes) > 1:
                return Classification(
                    Category.UNKNOWN,
                    Confidence.AMBIGUOUS,
                    (),
                    ("Conflicting Go and Rust project markers",),
                )
            runtime = runtime or (binary_runtimes[0] if binary_runtimes else None)
            if project.root is not None and (
                runtime or executable in DEVELOPMENT_TOOLS
            ):
                metadata = self.attributor.metadata(process, project)
                if metadata is None:
                    return Classification(
                        Category.UNKNOWN,
                        Confidence.UNKNOWN,
                        (),
                        ("Project evidence could not be reverified",),
                        runtime,
                    )
                markers = set(project.markers) - set(metadata.unavailable)
                if metadata.unavailable:
                    limitations += (
                        "A manifest was malformed, unsafe, oversized or unavailable",
                    )
                if executable in DEVELOPMENT_TOOLS:
                    return Classification(
                        Category.DEVELOPMENT_INFRASTRUCTURE,
                        Confidence.INFERRED,
                        (
                            "Known development tool executable",
                            "Verified working-directory project marker",
                            "TCP listener observed",
                        ),
                        limitations,
                    )
                if markers & MARKERS_BY_RUNTIME[runtime]:
                    evidence = (
                        f"{runtime} executable and matching project marker",
                        "TCP listener observed",
                    )
                    frameworks = metadata.for_runtime(runtime)
                    if frameworks:
                        evidence += ("Declared dependencies: " + ", ".join(frameworks),)
                    return Classification(
                        Category.DEVELOPMENT_APPLICATION,
                        Confidence.INFERRED,
                        evidence,
                        limitations,
                        runtime,
                    )
            if (
                runtime
                and project.method != "limit"
                and _verified_parent(process) in DEVELOPMENT_TOOLS
            ):
                return Classification(
                    Category.DEVELOPMENT_APPLICATION,
                    Confidence.INFERRED,
                    (
                        f"{runtime} executable",
                        "Verified direct development-tool parent",
                        "TCP listener observed",
                    ),
                    limitations,
                    runtime,
                )
        # Keep the v0.2.0 conventional-port hint as a weaker, binding-specific fallback.
        if (not executable or runtime is not None) and any(
            self._legacy_hint(row) for row in rows
        ):
            return Classification(
                Category.DEVELOPMENT_APPLICATION,
                Confidence.INFERRED,
                ("Recognized runtime on a conventional TCP port",),
                ("Project or framework evidence is insufficient",),
                runtime or _runtime(basename(process.name)),
                True,
            )
        evidence = (f"{runtime} executable observed",) if runtime else ()
        return Classification(
            Category.UNKNOWN,
            Confidence.UNKNOWN,
            evidence,
            ("Insufficient development or service evidence",) + limitations,
            runtime,
        )
