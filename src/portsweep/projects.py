"""Infer project context from verified process working directories."""

import os
import stat
from dataclasses import dataclass
from pathlib import Path

import psutil

from portsweep import project_metadata
from portsweep.inventory import ProcessInfo
from portsweep.local_fs import LocalFilesystem, UnsafePath, ordinary_entry
from portsweep.services import excludes_project

MARKERS = (
    "package.json",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    ".git",
    "compose.yaml",
    "compose.yml",
    "docker-compose.yml",
    "docker-compose.yaml",
)
MAX_ANCESTORS = 5
MAX_DIRECTORIES = 128
MAX_PROCESSES = 256

EVIDENCE = {
    "cwd_marker": "Recognized marker in the verified process working directory",
    "ancestor_marker": "Recognized marker in a bounded ancestor of the working directory",
    "ambiguous": "Multiple plausible project roots",
    "unavailable": "Working directory or marker metadata unavailable",
    "identity_changed": "Process identity could not be reverified",
    "no_markers": "No recognized markers in the inspected directories",
    "outside_root": "Working directory is outside the selected root",
    "limit": "Project inspection budget reached",
    "unverified": "Socket owner identity unavailable",
}


@dataclass(frozen=True, slots=True)
class Attribution:
    method: str
    root: Path | None = None
    markers: tuple[str, ...] = ()
    detail: str | None = None

    @property
    def name(self) -> str | None:
        return self.root.name if self.root is not None else None

    @property
    def evidence(self) -> str:
        return self.detail or EVIDENCE[self.method]


def _working_directory(process: ProcessInfo) -> Path | None:
    """Use fresh creation-time reads on both sides of the CWD lookup."""
    current = psutil.Process(process.pid)
    if current.create_time() != process.created:
        return None
    cwd = Path(current.cwd())
    if psutil.Process(process.pid).create_time() != process.created:
        return None
    return cwd


class Attributor:
    """Cache identity and marker evidence for one command invocation."""

    def __init__(self, root: Path | None = None):
        self.root = root.absolute() if root is not None else None
        self._identities: dict[tuple[int, float], Attribution] = {}
        self._directories: dict[Path, tuple[str, ...] | None] = {}
        self._metadata: dict[Path, project_metadata.Metadata] = {}
        try:
            self._fs = LocalFilesystem()
        except OSError:
            self._fs = None
        if self.root is not None:
            if self._fs is None:
                raise UnsafePath("local filesystem unavailable")
            with self._fs.directory(self.root):
                pass

    def attribute(self, process: ProcessInfo | None) -> Attribution:
        if process is None:
            return Attribution("unverified")
        if excludes_project(process.name, process.executable):
            return Attribution(
                "outside_root" if self.root is not None else "no_markers",
                detail="Infrastructure and browser identities are excluded from project inference",
            )
        key = (process.pid, process.created)
        if key not in self._identities:
            if len(self._identities) >= MAX_PROCESSES:
                return Attribution("limit")
            self._identities[key] = self._infer(process)
        return self._identities[key]

    def _markers(self, directory: Path) -> tuple[str, ...]:
        if directory not in self._directories:
            try:
                with self._fs.directory(directory) as descriptor:
                    found = []
                    for marker in MARKERS:
                        path = directory / marker
                        self._fs.verify(path)
                        try:
                            info = os.stat(
                                str(path) if descriptor is None else marker,
                                dir_fd=descriptor,
                                follow_symlinks=False,
                            )
                        except FileNotFoundError:
                            continue
                        if ordinary_entry(info) and (
                            (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                            or (marker == ".git" and stat.S_ISDIR(info.st_mode))
                        ):
                            found.append(marker)
                self._directories[directory] = tuple(found)
            except OSError:
                self._directories[directory] = None
        cached = self._directories[directory]
        if cached is None:
            raise UnsafePath("project markers unavailable")
        return cached

    def _manifest(self, root, markers):
        if root not in self._metadata:
            self._metadata[root] = project_metadata.read(self._fs, root, markers)
        return self._metadata[root]

    def metadata(self, process: ProcessInfo, attribution: Attribution):
        """Return declared project hints only while the original instance is visible."""
        if attribution.root is None:
            return project_metadata.Metadata()
        data = self._manifest(attribution.root, attribution.markers)
        try:
            cwd = _working_directory(process)
        except (psutil.Error, OSError, NotImplementedError, RuntimeError, ValueError):
            return None
        return (
            data if cwd is not None and cwd.is_relative_to(attribution.root) else None
        )

    def _nearest_project(self, candidates):
        nearest, markers = candidates[0]
        if len(candidates) == 1:
            return nearest, markers
        if "package.json" in markers and all(
            "package.json" in parent_markers
            and self._manifest(parent, parent_markers).includes_workspace(
                nearest.relative_to(parent)
            )
            for parent, parent_markers in candidates[1:]
        ):
            return nearest, markers
        return None

    def _infer(self, process: ProcessInfo) -> Attribution:
        if self._fs is None:
            return Attribution("unavailable")
        try:
            cwd = _working_directory(process)
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            return Attribution("identity_changed")
        except (psutil.Error, OSError, NotImplementedError, RuntimeError, ValueError):
            return Attribution("unavailable")
        if cwd is None:
            return Attribution("identity_changed")
        if self.root is not None and not cwd.is_relative_to(self.root):
            return Attribution("outside_root")
        try:
            home = Path.home()
        except (OSError, RuntimeError):
            return Attribution("unavailable")
        boundaries = {
            home,
            home / "AppData",
            home / "AppData/Local",
            home / "AppData/Local/Temp",
            home / "AppData/LocalLow",
            home / "AppData/Roaming",
            home / ".cache",
            home / ".config",
            home / ".local",
            home / ".local/share",
        }
        if cwd in boundaries:
            return Attribution(
                "no_markers",
                detail="Generic application directories do not establish a project",
            )
        candidates = []
        try:
            for directory in (cwd, *cwd.parents)[:MAX_ANCESTORS]:
                if directory in boundaries or directory == directory.parent:
                    break
                if (
                    directory not in self._directories
                    and len(self._directories) >= MAX_DIRECTORIES
                ):
                    return Attribution("limit")
                markers = self._markers(directory)
                if markers and (markers != (".git",) or not candidates):
                    candidates.append((directory, markers))
                if ".git" in markers or directory == self.root:
                    break
            chosen = self._nearest_project(candidates) if candidates else None
            if candidates and _working_directory(process) != cwd:
                return Attribution("identity_changed")
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            return Attribution("identity_changed")
        except (psutil.Error, OSError, NotImplementedError, RuntimeError, ValueError):
            return Attribution("unavailable")
        if not candidates:
            return Attribution("no_markers")
        if chosen is None:
            return Attribution("ambiguous")
        root, markers = chosen
        method = "cwd_marker" if root == cwd else "ancestor_marker"
        return Attribution(method, root, markers)
