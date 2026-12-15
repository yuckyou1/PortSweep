import json
import os
import socket
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import psutil
import pytest

from portsweep import cli, local_fs, project_cli, projects
from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    Scope,
    collect,
)

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" and not sys.platform.startswith("linux"),
    reason="project filesystem verification requires Windows or Linux",
)
PROCESS = ProcessInfo(4204, 100, "python.exe", None, None, 2**22)


def test_separate_projects_cache_by_identity_and_directory(tmp_path, monkeypatch):
    first, second = tmp_path / "front", tmp_path / "api"
    for directory in (first, second):
        directory.mkdir()
        (directory / "package.json").touch()
    calls = []

    def cwd(process):
        calls.append(process.created)
        return first if process.created == 100 else second

    monkeypatch.setattr(projects, "_working_directory", cwd)
    attributor = projects.Attributor(tmp_path)
    start = attributor.attribute(PROCESS)
    assert (start.name, start.method, start.markers) == (
        "front",
        "cwd_marker",
        ("package.json",),
    )
    assert attributor.attribute(PROCESS) is start
    reused_pid = replace(PROCESS, created=101)
    assert attributor.attribute(reused_pid).name == "api"
    assert calls == [100, 100, 101, 101]
    assert set(attributor._directories) == {first, second, tmp_path}


def test_shared_hard_link_is_excluded_from_project_markers(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    shared_file = tmp_path / "shared"
    shared_file.write_text("{}", encoding="utf-8")
    try:
        os.link(shared_file, project / "package.json")
    except OSError:
        pytest.skip("environment does not permit hard links")
    monkeypatch.setattr(projects, "_working_directory", lambda _: project)
    result = projects.Attributor(tmp_path).attribute(PROCESS)
    assert result.root is None and result.method == "no_markers"


def test_marker_contents_are_never_read_and_nested_roots_are_ambiguous(
    tmp_path, monkeypatch
):
    app = tmp_path / "app"
    child = app / "child"
    child.mkdir(parents=True)
    (app / "pyproject.toml").write_bytes(b"%" * 8192)
    (app / ".git").mkdir()
    monkeypatch.setattr(projects, "_working_directory", lambda _: child)
    first = projects.Attributor(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail("project marker content was opened")

    (child / "package.json").touch()
    second = projects.Attributor(tmp_path)
    monkeypatch.setattr(Path, "open", forbidden)
    assert first.attribute(PROCESS).method == "ambiguous"
    (child / "package.json").unlink()
    evidence = second.attribute(PROCESS)
    assert evidence.method == "ancestor_marker" and evidence.name == "app"
    assert "pyproject.toml" in evidence.markers


def test_unavailable_identity_and_limits(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "_working_directory", lambda _: tmp_path)
    assert projects.Attributor(tmp_path).attribute(PROCESS).method == "no_markers"
    monkeypatch.setattr(projects, "MAX_DIRECTORIES", 0)
    assert projects.Attributor(tmp_path).attribute(PROCESS).method == "limit"
    monkeypatch.setattr(projects, "_working_directory", lambda _: None)
    assert projects.Attributor(tmp_path).attribute(PROCESS).method == "identity_changed"

    def denied(_):
        raise psutil.AccessDenied(PROCESS.pid)

    monkeypatch.setattr(projects, "_working_directory", denied)
    assert projects.Attributor(tmp_path).attribute(PROCESS).method == "unavailable"


def test_cwd_lookup_refuses_reused_pid(monkeypatch, tmp_path):
    handles = iter(
        [
            SimpleNamespace(create_time=lambda: 100, cwd=lambda: str(tmp_path)),
            SimpleNamespace(create_time=lambda: 101),
        ]
    )
    monkeypatch.setattr(projects.psutil, "Process", lambda _: next(handles))
    assert projects._working_directory(PROCESS) is None


def test_bounds_and_explicit_root(tmp_path, monkeypatch):
    child = tmp_path / "leaf"
    child.mkdir()
    (tmp_path / "go.mod").touch()
    monkeypatch.setattr(projects, "_working_directory", lambda _: child)
    monkeypatch.setattr(projects, "MAX_ANCESTORS", 1)
    assert projects.Attributor(tmp_path).attribute(PROCESS).method == "no_markers"
    assert projects.Attributor(child).attribute(PROCESS).method == "no_markers"
    monkeypatch.setattr(projects, "_working_directory", lambda _: tmp_path)
    assert projects.Attributor(child).attribute(PROCESS).method == "outside_root"


def test_linked_project_and_marker_are_rejected(tmp_path, monkeypatch):
    original = tmp_path / "original"
    original.mkdir()
    (original / "go.mod").touch()
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(original, target_is_directory=True)
        (tmp_path / "package.json").symlink_to(original / "go.mod")
    except OSError:
        pytest.skip("environment does not permit test symlinks")
    monkeypatch.setattr(projects, "_working_directory", lambda _: alias)
    assert projects.Attributor(tmp_path).attribute(PROCESS).method == "unavailable"
    monkeypatch.setattr(projects, "_working_directory", lambda _: tmp_path)
    assert projects.Attributor(tmp_path).attribute(PROCESS).method == "no_markers"


def test_windows_network_path_fails_before_drive_lookup(monkeypatch):
    fs = local_fs.LocalFilesystem()
    monkeypatch.setattr(local_fs, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(
        local_fs,
        "_windows_fixed_drive",
        lambda _: pytest.fail("queried a network drive"),
    )
    with pytest.raises(local_fs.UnsafePath):
        fs.verify(PureWindowsPath(r"\\server\private\project"))


@pytest.mark.skipif(
    sys.platform != "win32", reason="Windows directory handle attributes"
)
def test_windows_directory_blocks_junction_at_handle(monkeypatch, tmp_path):
    import ctypes
    import stat

    closed = []

    def open_directory(*_):
        return 123

    def info(_handle, _kind, pointer, _size):
        pointer._obj.attributes = (
            stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
        return True

    def close(handle):
        closed.append(handle)
        return True

    api = SimpleNamespace(
        CreateFileW=open_directory, GetFileInformationByHandleEx=info, CloseHandle=close
    )
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **kw: api)
    with pytest.raises(local_fs.UnsafePath, match="linked"):
        with local_fs._windows_directory(tmp_path):
            pytest.fail("junction was opened for traversal")
    assert closed == [123]


@pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="Linux mount table policy"
)
def test_network_mount_is_excluded_before_filesystem_walk():
    fs = local_fs.LocalFilesystem()
    fs.mounts = {Path("/"): b"ext4", Path("/mnt/remote"): b"nfs4"}
    with pytest.raises(local_fs.UnsafePath, match="local filesystem"):
        fs.verify(Path("/mnt/remote/project"))


def test_projects_cli_groups_rss_and_redacts_paths_and_identifiers(
    tmp_path, monkeypatch, capsys
):
    root = tmp_path / "private-workspace-name"
    root.mkdir()
    (root / "pyproject.toml").touch()
    monkeypatch.setattr(projects, "_working_directory", lambda _: root)
    owner = Owner(OwnerStatus.VERIFIED, PROCESS)
    rows = (
        Endpoint(
            "tcp", socket.AF_INET, "127.0.0.1", 3000, PROCESS.pid, Scope.LOOPBACK, owner
        ),
        Endpoint(
            "udp", socket.AF_INET, "127.0.0.1", 3001, PROCESS.pid, Scope.LOOPBACK, owner
        ),
        Endpoint(
            "tcp",
            socket.AF_INET,
            "127.0.0.1",
            3002,
            None,
            Scope.LOOPBACK,
            Owner(OwnerStatus.MISSING_PID),
        ),
    )
    inv = Inventory(rows, 200, "Available")
    monkeypatch.setattr(project_cli, "collect", lambda **kwargs: inv)
    assert cli.main(["projects", "--json", "--sort", "memory"]) == 0
    raw = capsys.readouterr().out
    assert all(
        value not in raw
        for value in ("private-workspace-name", "4204", "python.exe", "127.0.0.1")
    )
    doc = json.loads(raw)
    assert [group["attributed"] for group in doc["groups"]] == [True, False]
    assert doc["groups"][0]["summary"]["known_process_rss_bytes"] == PROCESS.rss
    assert len(doc["groups"][0]["associations"]) == 1
    monkeypatch.setenv("COLUMNS", "33")
    assert (
        cli.main(["projects", "--compact", "--process", "Python", "--show-paths"]) == 0
    )
    raw = capsys.readouterr().out
    assert "private-workspace-name" in raw and "4204" in raw
    assert not any(len(line) > 33 for line in raw.splitlines())
    assert raw.count("PID 4204") == 1


def test_live_own_working_directory_inference(tmp_path, monkeypatch):
    (tmp_path / "Cargo.toml").touch()
    monkeypatch.chdir(tmp_path)
    native = psutil.Process(os.getpid())
    process = replace(PROCESS, pid=native.pid, created=native.create_time())
    assert projects.Attributor(tmp_path).attribute(process).method == "cwd_marker"


@contextmanager
def listener(directory):
    source = """
import socket, sys
with socket.socket() as server:
    server.bind(("127.0.0.1", 0))
    server.listen()
    print(server.getsockname()[1], flush=True)
    sys.stdin.readline()
"""
    with subprocess.Popen(
        [sys._base_executable, "-I", "-c", source],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=directory,
        text=True,
    ) as process:
        try:
            yield process.pid, int(process.stdout.readline())
        finally:
            if process.poll() is None:
                try:
                    process.communicate(input="\n", timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate(timeout=5)


def test_live_same_runtime_separate_project_listeners(tmp_path, monkeypatch, capsys):
    with ExitStack() as stack:
        fixtures = {}
        for name in ("synthetic-api", "synthetic-web"):
            directory = tmp_path / name
            directory.mkdir()
            (directory / "pyproject.toml").touch()
            pid, port = stack.enter_context(listener(directory))
            fixtures[port] = (pid, name)
        inventory = collect(protocol="tcp", ports=frozenset(fixtures), details=False)
        assert {
            row.port: row.pid for row in inventory.endpoints if row.port in fixtures
        } == {port: fixture[0] for port, fixture in fixtures.items()}
        monkeypatch.setattr(project_cli, "collect", lambda **kwargs: inventory)
        monkeypatch.setenv("COLUMNS", "110")
        assert cli.main(["projects", "--compact", "--path", str(tmp_path)]) == 0
        result = capsys.readouterr().out
        for port, (pid, name) in fixtures.items():
            assert f"Inferred project: {name}" in result
            assert f"PID {pid}" in result and f"{port}/tcp" in result
