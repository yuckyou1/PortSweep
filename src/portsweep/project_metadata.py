"""Extract only recognized project facts from bounded, local manifests."""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath
from xml.etree import ElementTree

MAX_MANIFEST_BYTES = 64 * 1024

NODE_FRAMEWORKS = {
    "next": "Next.js",
    "vite": "Vite",
    "react": "React",
    "@angular/core": "Angular",
    "express": "Express",
    "@nestjs/core": "NestJS",
}
PYTHON_FRAMEWORKS = {
    "django": "Django",
    "flask": "Flask",
    "fastapi": "FastAPI",
    "uvicorn": "Uvicorn",
}
JVM_FRAMEWORKS = {
    "spring-boot-starter-web": "Spring Boot",
    "spring-boot-starter-webflux": "Spring Boot",
    "quarkus-rest": "Quarkus",
    "quarkus-resteasy": "Quarkus",
    "ktor-server-core": "Ktor",
    "jetty-server": "Jetty",
}
PACKAGE_NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*")


@dataclass(frozen=True, slots=True)
class Metadata:
    markers: tuple[str, ...] = ()
    frameworks: tuple[str, ...] = ()
    workspaces: tuple[tuple[str, ...], ...] = ()
    unavailable: tuple[str, ...] = ()

    def for_runtime(self, runtime):
        families = {
            "Node.js": NODE_FRAMEWORKS,
            "Python": PYTHON_FRAMEWORKS,
            "Java": JVM_FRAMEWORKS,
        }
        allowed = set(families.get(runtime, {}).values())
        return tuple(hint for hint in self.frameworks if hint in allowed)

    def includes_workspace(self, relative):
        return any(
            len(pattern) == len(relative.parts)
            and all(want in ("*", part) for want, part in zip(pattern, relative.parts))
            for pattern in self.workspaces
        )


def _mapping(value):
    if not isinstance(value, dict):
        raise ValueError("expected mapping")
    return value


def _workspaces(value):
    if isinstance(value, dict):
        value = value.get("packages")
    if not isinstance(value, list) or len(value) > 64:
        return ()
    patterns = []
    for item in value:
        if not isinstance(item, str) or len(item) > 256:
            continue
        path = PurePosixPath(item)
        if (
            path.parts
            and not path.is_absolute()
            and all(
                part == "*" or re.fullmatch(r"[A-Za-z0-9_@-][A-Za-z0-9_.@-]*", part)
                for part in path.parts
            )
        ):
            patterns.append(path.parts)
    return tuple(patterns)


def _node(text):
    package = _mapping(json.loads(text))
    dependencies = set()
    for section in ("dependencies", "devDependencies", "peerDependencies"):
        dependencies.update(_mapping(package.get(section, {})))
    return {
        NODE_FRAMEWORKS[key] for key in dependencies & NODE_FRAMEWORKS.keys()
    }, _workspaces(package.get("workspaces"))


def _python(text):
    manifest = tomllib.loads(text)
    project = _mapping(manifest.get("project", {}))
    requirements = project.get("dependencies", [])
    if not isinstance(requirements, list) or any(
        not isinstance(item, str) for item in requirements
    ):
        raise ValueError("expected dependency declarations")
    poetry = _mapping(_mapping(manifest.get("tool", {})).get("poetry", {}))
    names = {name.casefold() for name in _mapping(poetry.get("dependencies", {}))}
    names.update(
        match[0].casefold()
        for item in requirements
        if (match := PACKAGE_NAME.match(item))
    )
    return {PYTHON_FRAMEWORKS[key] for key in names & PYTHON_FRAMEWORKS.keys()}, ()


def _maven(text):
    if "<!" in text and any(
        token in text.casefold() for token in ("<!doctype", "<!entity")
    ):
        raise ValueError("Maven document declarations are unsupported")
    project = ElementTree.fromstring(text)
    namespace, _, root = project.tag.rpartition("}")
    if root != "project":
        raise ValueError("expected Maven project")
    prefix = namespace + "}" if namespace else ""
    dependencies = project.findall(
        f"{prefix}dependencies/{prefix}dependency/{prefix}artifactId"
    )
    return {
        JVM_FRAMEWORKS[item.text]
        for item in dependencies
        if item.text in JVM_FRAMEWORKS
    }, ()


PARSERS = {"package.json": _node, "pyproject.toml": _python, "pom.xml": _maven}


def read(fs, root, markers):
    accepted = []
    unavailable = []
    frameworks = set()
    workspaces = ()
    for marker in markers:
        parse = PARSERS.get(marker)
        if parse is None:
            continue
        try:
            raw = fs.read_regular(root / marker, MAX_MANIFEST_BYTES)
            hints, patterns = parse(raw.decode("utf-8-sig"))
        except (OSError, ValueError, RecursionError, ElementTree.ParseError):
            unavailable.append(marker)
        else:
            accepted.append(marker)
            frameworks.update(hints)
            if marker == "package.json":
                workspaces = patterns
    return Metadata(
        tuple(accepted), tuple(sorted(frameworks)), workspaces, tuple(unavailable)
    )
