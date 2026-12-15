import socket
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from portsweep import development, project_metadata, services
from portsweep.development import Category, Classifier, Confidence
from portsweep.docker import Container, Mapping
from portsweep.docker_cli import DockerView
from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    Scope,
)
from portsweep.projects import Attribution


def make_row(
    name="node", *, exe=None, port=45220, pid=4200, created=100, protocol="tcp"
):
    process = ProcessInfo(pid, created, name, exe, None, None)
    return Endpoint(
        protocol,
        socket.AF_INET,
        "127.0.0.1",
        port,
        pid,
        Scope.LOOPBACK,
        Owner(OwnerStatus.VERIFIED, process),
    )


def make_frame(*rows, coverage="Available"):
    return Inventory(rows, 200, coverage)


def classify(row):
    return Classifier(make_frame(row)).classify(row)


@pytest.mark.parametrize(
    ("executable", "category"),
    [
        ("postgres", Category.DATABASE_OR_CACHE),
        ("mysqld", Category.DATABASE_OR_CACHE),
        ("mariadbd", Category.DATABASE_OR_CACHE),
        ("redis-server", Category.DATABASE_OR_CACHE),
        ("com.docker.backend", Category.SHARED_INFRASTRUCTURE),
        ("wslhost", Category.SHARED_INFRASTRUCTURE),
        ("vmcompute", Category.SHARED_INFRASTRUCTURE),
        ("nginx", Category.SHARED_INFRASTRUCTURE),
        ("svchost", Category.SYSTEM_SERVICE),
        ("chrome", Category.ORDINARY_APPLICATION),
    ],
)
def test_known_roles_with_verified_executable(executable, category):
    outcome = classify(make_row(executable, exe=executable))
    assert (outcome.category, outcome.confidence) == (category, Confidence.CONFIRMED)
    assert outcome.evidence and outcome.limitations


def test_legacy_candidate_is_binding_specific_and_no_executable_masquerade():
    rows = (
        make_row(port=3000),
        make_row(port=45220),
        make_row(port=3000, protocol="udp"),
    )
    classifier = Classifier(make_frame(*rows))
    assert [classifier.matches(row) for row in rows] == [True, False, False]
    assert classifier.classify(rows[0]).confidence == Confidence.INFERRED
    assert classify(make_row(port=3000, exe="unrelated")).category == Category.UNKNOWN
    assert classify(make_row()).category == Category.UNKNOWN


def test_unresolved_socket_cannot_inherit_port_or_docker_mapping():
    sample = replace(make_row(port=3000), owner=Owner(OwnerStatus.DENIED))
    assert classify(sample).confidence == Confidence.UNKNOWN


def test_declared_ecosystems_project_roles_and_ambiguity(tmp_path):
    def result(executable, markers, accepted=()):
        row = make_row(executable, exe=str(tmp_path / executable))
        attributor = SimpleNamespace(
            attribute=lambda _: Attribution("cwd_marker", tmp_path, markers),
            metadata=lambda *_: project_metadata.Metadata(accepted),
        )
        return Classifier(make_frame(row), attributor=attributor).classify(row)

    assert (
        result("python3.12", ("pyproject.toml",), ("pyproject.toml",)).runtime
        == "Python"
    )
    assert result("java", ("build.gradle.kts",)).runtime == "Java"
    assert result("local-app", ("go.mod",)).runtime == "Go"
    assert result("local-app", ("Cargo.toml",)).runtime == "Rust"
    assert (
        result("local-app", ("go.mod", "Cargo.toml")).confidence == Confidence.AMBIGUOUS
    )
    assert (
        result("toxiproxy", (".git",)).category == Category.DEVELOPMENT_INFRASTRUCTURE
    )


def test_caches_share_context_and_separate_reused_pid(tmp_path):
    initial = make_row(exe=str(tmp_path / "node"))
    other = replace(initial, port=45221)
    newer = make_row(exe=str(tmp_path / "node"), created=101, port=45222)
    calls = []

    def attribute(process):
        calls.append(process.created)
        return Attribution("cwd_marker", tmp_path, ("package.json",))

    attributor = SimpleNamespace(
        attribute=attribute,
        metadata=lambda *_: project_metadata.Metadata(
            ("package.json",), ("Vite", "FastAPI")
        ),
    )
    classifier = Classifier(
        make_frame(initial, other, newer, coverage="Partial"), attributor=attributor
    )
    result = classifier.classify(initial)
    assert classifier.classify(other) is result
    assert classifier.classify(newer) == result
    assert calls == [100, 101]
    assert result.category == Category.DEVELOPMENT_APPLICATION
    assert "Declared dependencies: Vite" in result.evidence
    assert all("FastAPI" not in fact for fact in result.evidence)
    assert any("visibility" in text for text in result.limitations)


def test_existing_docker_mapping_adds_limit_without_claiming_owner():
    row = make_row()
    mapping = Mapping(row.address, row.family, row.scope, row.port, 8080, row.protocol)
    container = Container(
        "a" * 12, "unknown", "opaque", "running", None, None, False, (mapping,)
    )
    result = Classifier(make_frame(row), docker_view=DockerView((container,))).classify(
        row
    )
    assert result.category == Category.UNKNOWN
    assert any("host ownership is unverified" in note for note in result.limitations)


@pytest.mark.parametrize("changed", [False, True])
def test_parent_edge_rereads_identities_without_command_line(monkeypatch, changed):
    row = make_row(exe=str(Path("runtime") / "node"))
    child = SimpleNamespace(create_time=lambda: 100, ppid=lambda: 4300)
    after = SimpleNamespace(
        create_time=lambda: 101 if changed else 100, ppid=lambda: 4300
    )
    parent = SimpleNamespace(
        create_time=lambda: 99, _proc=SimpleNamespace(exe=lambda: "/tools/pnpm")
    )
    reads = iter((child, parent, after, parent))
    monkeypatch.setattr(development.psutil, "Process", lambda _: next(reads))
    assert development._verified_parent(row.process) == (None if changed else "pnpm")


def test_runtime_names_cannot_override_shared_infrastructure():
    assert services.excludes_project(
        "node", r"C:\Program Files\Docker\Docker\com.docker.backend.exe"
    )


def test_framework_projections_only_capture_declared_allowlisted_names():
    node, _ = project_metadata._node(
        '{"scripts":{"start":"secret-sentinel"},"dependencies":{"next":"private-source","express":"4"}}'
    )
    python, _ = project_metadata._python(
        '[project]\ndependencies=["Flask[async]>=3", "uvicorn @ https://invalid/private"]'
    )
    java, _ = project_metadata._maven(
        '<project xmlns="urn:example"><dependencies><dependency><artifactId>spring-boot-starter-web</artifactId></dependency></dependencies></project>'
    )
    assert node == {"Express", "Next.js"}
    assert python == {"Flask", "Uvicorn"}
    assert java == {"Spring Boot"}
    with pytest.raises(ValueError):
        project_metadata._maven(
            '<!DOCTYPE project [<!ENTITY hint "sentinel">]><project>&hint;</project>'
        )
    with pytest.raises(ValueError):
        project_metadata._python("[project\n")
