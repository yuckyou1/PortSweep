"""Reproduce the workstation's missed listeners and mistaken project root."""

import os
import socket
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from test_projects import listener

from portsweep import cli, project_cli, projects
from portsweep.inventory import (
    Endpoint,
    Inventory,
    Owner,
    OwnerStatus,
    ProcessInfo,
    Scope,
)

pytestmark = pytest.mark.skipif(
    sys.platform not in ("win32", "linux"),
    reason="project filesystem verification requires Windows or Linux",
)


def frame(process, *ports):
    return Inventory(
        tuple(
            Endpoint(
                "tcp",
                socket.AF_INET,
                "127.0.0.1",
                port,
                process.pid,
                Scope.LOOPBACK,
                Owner(OwnerStatus.VERIFIED, process),
            )
            for port in ports
        ),
        200,
        "Available",
    )


@pytest.mark.parametrize(
    "group", [[], ["--group", "process"]], ids=["endpoint", "grouped"]
)
def test_scan_finds_nonstandard_node_development_listeners(
    tmp_path, monkeypatch, capsys, group
):
    (tmp_path / "package.json").write_text(
        '{"devDependencies":{"vite":"1"}}', encoding="utf-8"
    )
    process = ProcessInfo(4242, 100, "node", str(tmp_path / "node.exe"), None, 4096)
    monkeypatch.setattr(projects, "_working_directory", lambda _: tmp_path)
    monkeypatch.setattr(cli, "collect", lambda **_: frame(process, 3166, 45219, 45220))
    monkeypatch.setenv("COLUMNS", "150")

    assert cli.main(["scan", "--dev", *group, "--no-color"]) == 0
    rendered = capsys.readouterr().out
    assert all(str(port) in rendered for port in (3166, 45219, 45220))


def test_projects_never_assigns_docker_backend_to_incidental_home(
    tmp_path, monkeypatch, capsys
):
    home = tmp_path / "Acer"
    cwd = home / "service"
    cwd.mkdir(parents=True)
    (home / "package.json").write_text('{"name":"incidental"}', encoding="utf-8")
    backend = ProcessInfo(4242, 100, "com.docker.backend.exe", None, None, 4096)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(projects, "_working_directory", lambda _: cwd)
    monkeypatch.setattr(project_cli, "collect", lambda **_: frame(backend, 45219))
    monkeypatch.setenv("COLUMNS", "150")

    assert cli.main(["projects", "--no-color"]) == 0
    output = capsys.readouterr().out
    assert "Inferred project: Acer" not in output
    assert "Unknown project" in output


def test_live_disposable_python_listener_and_inspect(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname="disposable"\nversion="1"\ndependencies=["fastapi"]\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("COLUMNS", "150")
    with listener(tmp_path) as (pid, port):
        assert cli.main(["scan", "--dev", "--pid", str(pid), "--port", str(port)]) == 0
        assert str(port) in capsys.readouterr().out
        assert cli.main(["inspect", str(port), "--project"]) == 0
        text = " ".join(capsys.readouterr().out.split())
        assert (
            "Development application (inferred)" in text
            and "Declared dependencies: FastAPI" in text
        )


def test_nested_declared_workspace_and_ambiguous_unrelated_project(
    tmp_path, monkeypatch
):
    child = tmp_path / "apps" / "front"
    child.mkdir(parents=True)
    (child / "package.json").write_text("{}", encoding="utf-8")
    outer = tmp_path / "package.json"
    outer.write_text('{"workspaces":["apps/*"]}', encoding="utf-8")
    process = ProcessInfo(4242, 100, "node", str(child / "node.exe"), None, 4096)
    monkeypatch.setattr(projects, "_working_directory", lambda _: child)
    assert projects.Attributor(tmp_path).attribute(process).root == child
    outer.write_text('{"workspaces":["unrelated/*"]}', encoding="utf-8")
    assert projects.Attributor(tmp_path).attribute(process).method == "ambiguous"


@pytest.mark.parametrize("bad", [b"{", b" " * (64 * 1024 + 1), b"[\xff]"])
def test_invalid_manifest_does_not_corroborate_nonstandard_port(
    tmp_path, monkeypatch, bad
):
    from portsweep.development import Category, Classifier

    (tmp_path / "package.json").write_bytes(bad)
    process = ProcessInfo(4242, 100, "node", str(tmp_path / "node.exe"), None, 4096)
    monkeypatch.setattr(projects, "_working_directory", lambda _: tmp_path)
    inventory = frame(process, 45220)
    assert (
        Classifier(inventory).classify(inventory.endpoints[0]).category
        == Category.UNKNOWN
    )


def test_identity_change_during_marker_read_discards_project(tmp_path, monkeypatch):
    (tmp_path / "package.json").touch()
    seen = iter((tmp_path, None))
    monkeypatch.setattr(projects, "_working_directory", lambda _: next(seen))
    process = ProcessInfo(4242, 100, "node", str(tmp_path / "node.exe"), None, 4096)
    assert projects.Attributor(tmp_path).attribute(process).method == "identity_changed"


def test_home_boundary_and_infrastructure_executable_precedence(tmp_path, monkeypatch):
    home = tmp_path / "profile"
    cwd = home / "leaf"
    cwd.mkdir(parents=True)
    (home / "package.json").touch()
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(projects, "_working_directory", lambda _: cwd)
    process = ProcessInfo(4242, 100, "node", str(cwd / "node.exe"), None, 4096)
    assert projects.Attributor().attribute(process).root is None
    (cwd / "package.json").touch()
    impersonator = replace(process, executable=str(cwd / "chrome.exe"))
    assert projects.Attributor().attribute(impersonator).root is None
    assert projects.Attributor().attribute(process).root == cwd


def test_linked_manifest_is_not_read(tmp_path):
    from portsweep.local_fs import LocalFilesystem

    source = tmp_path / "external.txt"
    source.write_text("sentinel", encoding="utf-8")
    link = tmp_path / "package.json"
    try:
        link.symlink_to(source)
    except OSError:
        pytest.skip("environment does not permit test symlinks")
    with pytest.raises(OSError):
        LocalFilesystem().read_regular(link, 64 * 1024)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows leaf reparse guard")
def test_windows_manifest_leaf_reparse_handle_is_rejected(tmp_path, monkeypatch):
    import ctypes
    import stat
    from types import SimpleNamespace

    from portsweep.local_fs import UnsafePath, _read_windows_file

    def create_file(*args):
        assert args[5] & 0x00200000
        return 123

    def file_attributes(_handle, _field, pointer, _size):
        pointer._obj.attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
        return True

    closed = []

    def close(handle):
        closed.append(handle)
        return True

    kernel = SimpleNamespace(
        CreateFileW=create_file,
        GetFileInformationByHandleEx=file_attributes,
        CloseHandle=close,
    )
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: kernel)
    with pytest.raises(UnsafePath, match="linked"):
        _read_windows_file(tmp_path / "package.json", 1024)
    assert closed == [123]


def test_control_character_path_is_refused(tmp_path):
    from portsweep.local_fs import LocalFilesystem, UnsafePath

    with pytest.raises(UnsafePath, match="bounded"):
        LocalFilesystem().verify(tmp_path / "forged\nproject" / "package.json")


def test_hard_linked_manifest_is_not_read(tmp_path):
    from portsweep.local_fs import LocalFilesystem, UnsafePath

    source = tmp_path / "outside.txt"
    source.write_text("synthetic sentinel", encoding="utf-8")
    alias = tmp_path / "package.json"
    try:
        os.link(source, alias)
    except OSError:
        pytest.skip("environment does not permit test hard links")
    with pytest.raises(UnsafePath):
        LocalFilesystem().read_regular(alias, 1024)
