import hashlib
import json
import os
import socket
import sys
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from portsweep import (
    cli,
    conflict_cli,
    docker,
    docker_cli,
    management,
    management_cli,
    review,
)
from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    Scope,
)
from portsweep.local_fs import LocalFilesystem


def record(**kwargs):
    defaults = dict(
        id="a" * 12,
        name="private-db",
        image="private-registry/db:fixture",
        state="running",
        ports="0.0.0.0:55432->5432/tcp, [::]:55353->53/udp, 80/tcp",
        networks="bridge",
        project="private-project",
        service="private-service",
    )
    defaults.update(kwargs)
    return json.dumps(defaults)


def test_parse_qualified_mappings_ranges_and_internal_ports():
    one, two = docker._parse(
        "\n".join(
            [
                record(
                    project="alpha",
                    ports="127.0.0.1:5500-5501->80-81/tcp, [::]:55353->53/udp, 80/tcp",
                ),
                record(id="b" * 12, project="beta", ports="", networks="host"),
            ]
        )
    )
    assert [
        (m.host_port, m.target_port, m.protocol, m.scope) for m in one.mappings
    ] == [
        (5500, 80, "tcp", Scope.LOOPBACK),
        (5501, 81, "tcp", Scope.LOOPBACK),
        (55353, 53, "udp", Scope.WILDCARD),
    ]
    assert two.host_network and not two.mappings
    assert one.service == "private-service" and one.project != two.project


@pytest.mark.parametrize(
    "raw",
    [
        "{",
        "[]",
        record(id="invalid"),
        record(state=99),
        record(ports="bogus"),
        record(ports="127.0.0.1:9999->9-10/tcp"),
        record(ports="127.0.0.1:1-65400->1-65400/tcp"),
        record(ports="127.0.0.1:1234->12/tcp, local.private:5555->80/tcp"),
        record(ports="[bad]:1234->80/tcp"),
        record() + "\n" + record(name="different-metadata"),
        record(project="p" * (docker.MAX_METADATA + 1)),
    ],
)
def test_malformed_docker_listing(raw):
    with pytest.raises(docker.DockerError, match="malformed or excessive"):
        docker._parse(raw)


@pytest.mark.parametrize(
    "host",
    [
        "tcp://127.0.0.1:2375",
        "ssh://example.invalid",
        "http://localhost",
        "https://localhost",
        "npipe:////serv/pipe/docker_engine",
        "npipe:////./pipe/not-docker",
    ],
)
def test_remote_or_unknown_windows_targets_are_refused_before_subprocess(
    monkeypatch, host
):
    monkeypatch.setattr(docker, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(
        docker, "_run", lambda *args, **kw: pytest.fail("launched Docker")
    )
    with pytest.raises(docker.DockerError, match="endpoint refused"):
        docker._effective_endpoint(
            Path("docker.exe"), None, {}, {"DOCKER_HOST": host}, Path(".")
        )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named-pipe endpoint")
def test_context_priority_and_pinning(tmp_path, monkeypatch):
    name = "local"
    key = hashlib.sha256(name.encode()).hexdigest()
    meta = tmp_path / "contexts" / "meta" / key / "meta.json"
    meta.parent.mkdir(parents=True)
    meta.write_text("{}", encoding="utf-8")
    events = []
    target = "npipe:////./pipe/dockerDesktopLinuxEngine"

    def run(executable, arguments, env, **kwargs):
        events.append((arguments, env))
        if "inspect" in arguments:
            return target + "\n"
        return record()

    monkeypatch.setattr(docker, "_run", run)
    monkeypatch.setattr(docker, "_trusted_executable", lambda fs: Path("docker.exe"))
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path))
    monkeypatch.setenv("DOCKER_CONTEXT", name)
    monkeypatch.setenv("DOCKER_HOST", "tcp://remote.invalid:2375")
    monkeypatch.setenv("DOCKER_TLS_VERIFY", "1")
    containers = docker.list_containers()
    assert containers[0].mappings
    assert [args[-1] for args, _ in events[:1]] == [name]
    assert len(events) == 2
    args, env = events[1]
    assert args[0] == "--config" and args[1] != str(tmp_path)
    assert args[2:6] == [
        "--host",
        "npipe:////./pipe/dockerDesktopLinuxEngine",
        "container",
        "ls",
    ]
    assert not any(key.startswith("DOCKER_") for key in env)
    assert ".Command" not in args[-1] and ".Labels" not in args[-1]
    monkeypatch.setenv("DOCKER_CONTEXT", "default")
    with pytest.raises(docker.DockerError, match="ambiguous"):
        docker.list_containers()
    assert len(events) == 2
    monkeypatch.setenv("DOCKER_CONTEXT", name)
    target = "ssh://remote.invalid"
    with pytest.raises(docker.DockerError, match="endpoint refused"):
        docker.list_containers()
    assert len(events) == 3 and "inspect" in events[-1][0]


def test_local_query_rejects_unapproved_route_before_launch(monkeypatch):
    # Exercise the route guard independently of native filesystem admission.
    monkeypatch.setattr(
        docker,
        "LocalFilesystem",
        lambda: SimpleNamespace(directory=lambda _: nullcontext()),
    )
    monkeypatch.setattr(docker, "_trusted_executable", lambda _: Path("docker"))
    monkeypatch.setattr(
        docker, "_effective_endpoint", lambda *_, **__: "verified-local"
    )
    monkeypatch.setattr(
        docker, "_run", lambda *_, **__: pytest.fail("unexpected subprocess")
    )
    with docker.local_query() as query:
        with pytest.raises(docker.DockerError, match="read-only inventory routes"):
            query(["container", "version"])


@pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="Linux Unix socket endpoint"
)
def test_local_owned_unix_socket_and_link(tmp_path):
    target = tmp_path / "docker.sock"
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(target))
        fs = LocalFilesystem()
        assert docker._local_endpoint(f"unix://{target}", fs) == f"unix://{target}"
        link = tmp_path / "forward.sock"
        link.symlink_to(target)
        with pytest.raises(docker.DockerError, match="endpoint refused"):
            docker._local_endpoint(f"unix://{link}", fs)


def test_missing_cli_and_daemon_error_are_actionable(monkeypatch, capsys):
    def unavailable():
        raise docker.DockerError(
            "Docker CLI was not found in an approved local installation."
        )

    monkeypatch.setattr(docker, "list_containers", unavailable)
    assert cli.main(["docker", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "unavailable"
    executable = Path(sys._base_executable)
    with pytest.raises(docker.DockerError, match="query failed"):
        docker._run(executable, ["-I", "-c", "raise SystemExit(7)"], dict(os.environ))


@pytest.mark.parametrize(
    ("script", "timeout", "message"),
    [
        ("import time; time.sleep(5)", 0.6, "timed out"),
        ("print('x' * 16000)", 20, "output exceeded"),
        ("import sys; sys.stderr.write('x' * 16000)", 20, "output exceeded"),
    ],
)
def test_subprocess_timeout_and_output_are_bounded(script, timeout, message):
    with pytest.raises(docker.DockerError, match=message):
        docker._run(
            Path(sys._base_executable),
            ["-I", "-c", script],
            dict(os.environ),
            timeout=timeout,
            limit=1024,
        )


def test_json_and_terminal_separate_docker_mapping_from_socket(monkeypatch, capsys):
    raw = record(project="private-project", name="bad\x1b[2Jname")
    view = docker_cli.DockerView(docker._parse(raw))
    bind = Endpoint(
        "tcp",
        socket.AF_INET,
        "0.0.0.0",
        55432,
        None,
        Scope.WILDCARD,
        Owner(OwnerStatus.MISSING_PID),
    )
    inv = Inventory((bind,), 100, "Partial")
    monkeypatch.setattr(docker_cli, "capture", lambda: view)
    monkeypatch.setattr(docker_cli, "collect", lambda **kwargs: inv)
    assert cli.main(["docker", "--json", "--project", "PRIVATE-PROJECT"]) == 0
    out = capsys.readouterr().out
    assert all(value not in out for value in ("private", "aaaa", "0.0.0.0", "bad"))
    mappings = json.loads(out)["containers"][0]["mappings"]
    assert [row["host_socket"] for row in mappings] == [
        "no_exact_bind_in_incomplete_view",
        "exact_bind_observed",
    ]
    monkeypatch.setenv("COLUMNS", "35")
    monkeypatch.setenv("NO_COLOR", "1")
    assert cli.main(["docker", "--compact", "--port", "55432"]) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\\x1b" in out and "55353" not in out
    assert all(len(line) <= 35 for line in out.splitlines())


def test_check_and_candidates_use_optional_docker_without_overriding_assessment(
    monkeypatch, capsys
):
    view = docker_cli.DockerView(docker._parse(record(ports="0.0.0.0:55432->5432/tcp")))
    queries = []

    def capture():
        queries.append(1)
        return view

    monkeypatch.setattr(docker_cli, "capture", capture)
    monkeypatch.setattr(
        conflict_cli, "collect", lambda **kwargs: Inventory((), 100, "Available")
    )
    assert cli.main(["check", "55432", "--json"]) == 0
    assert "docker" not in json.loads(capsys.readouterr().out) and not queries
    assert cli.main(["check", "55432", "55433", "--docker", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert len(queries) == 1 and doc["status"] == "no_matching_binding"
    assert doc["docker"]["containers"][0]["mappings"][0]["target_port"] == 5432
    assert (
        cli.main(
            [
                "free",
                "55431",
                "--docker",
                "--suggest",
                "--range",
                "55432-55434",
                "--count",
                "2",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "55433, 55434" in out and "55432" not in out
    assert len(queries) == 2


@pytest.mark.parametrize(
    ("name", "executable"),
    [
        ("backend.exe", r"C:\Program Files\Docker\Docker\resources\backend.exe"),
        ("wrapper", "/usr/libexec/docker/bridge-helper"),
        ("rootlesskit-docker-proxy", "/usr/bin/local-helper"),
        ("com.docker.backend.exe", r"C:\example\backend.exe"),
    ],
)
def test_docker_protection_without_cli_or_opt_in(
    name, executable, monkeypatch, tmp_path, capsys
):
    process = ProcessInfo(91432, 10, name, executable, None, 4096)
    endpoint = Endpoint(
        "tcp",
        socket.AF_INET,
        "127.0.0.1",
        55432,
        process.pid,
        Scope.LOOPBACK,
        Owner(OwnerStatus.VERIFIED, process),
    )
    inventory = Inventory((endpoint,), 20, "Available")
    monkeypatch.setattr(management, "snapshot", lambda: inventory)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("COLUMNS", "110")
    monkeypatch.setattr(
        docker, "list_containers", lambda: pytest.fail("consulted Docker")
    )
    for options in (
        ["kill", "55432", "--force", "--yes"],
        ["free", "55432", "--dry-run"],
    ):
        assert cli.main(options) == 1
        result = capsys.readouterr()
        assert "protected or shared infrastructure" in result.err
        assert "Termination requested" not in result.out
    plan = management.prepare(inventory, (management.Request(55432, "tcp"),))
    moved = replace(plan.target, executable=executable)
    with pytest.raises(management.ActionError, match="protected"):
        with management.pin(replace(plan, target=moved)):
            pytest.fail("protected target was pinned")


def test_cleanup_cannot_authorize_docker_infrastructure(monkeypatch, capsys):
    target = ProcessInfo(
        91432,
        10,
        "helper.exe",
        r"C:\Program Files\Docker\Docker\helper.exe",
        None,
        4096,
    )
    endpoint = Endpoint(
        "tcp",
        socket.AF_INET,
        "127.0.0.1",
        55432,
        target.pid,
        Scope.LOOPBACK,
        Owner(OwnerStatus.VERIFIED, target),
    )
    inv = Inventory((endpoint,), 20, "Available")
    finding = review.Finding(
        "tcp",
        4,
        endpoint.address,
        endpoint.port,
        endpoint.scope,
        pid=target.pid,
        created=target.created,
        current=True,
        classification=review.CANDIDATE,
        reasons=("Synthetic coverage.",),
    )
    monkeypatch.setattr(management, "snapshot", lambda: inv)
    monkeypatch.setattr(
        management_cli, "_review", lambda *args: ([finding], inv, None, False, {})
    )
    monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
    calls = iter([str(target.pid)])
    monkeypatch.setattr(management_cli, "_read", lambda prompt: next(calls))
    monkeypatch.setattr(
        management, "execute", lambda *a, **kw: pytest.fail("attempted an action")
    )
    assert cli.main(["cleanup"]) == 1
    assert "protected or shared infrastructure" in " ".join(
        capsys.readouterr().out.split()
    )
