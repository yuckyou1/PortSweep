from types import SimpleNamespace

import pytest

from portsweep import paths


@pytest.mark.parametrize(
    ("platform", "variable", "name"),
    [("win32", "LOCALAPPDATA", "PortSweep"), ("linux", "XDG_STATE_HOME", "portsweep")],
)
def test_absolute_state_override_does_not_require_a_home(
    platform, variable, name, tmp_path, monkeypatch
):
    def unavailable_home():
        raise RuntimeError("Could not determine home directory")

    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(paths.Path, "home", unavailable_home)
    monkeypatch.setenv(variable, str(tmp_path))

    assert paths.history_path() == tmp_path / name / "history.sqlite3"


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        ("win32", "AppData/Local/PortSweep"),
        ("linux", ".local/state/portsweep"),
        ("darwin", "Library/Application Support/PortSweep"),
    ],
)
def test_relative_and_empty_state_overrides_use_platform_home(
    platform, expected, tmp_path, monkeypatch
):
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(paths.Path, "home", lambda: tmp_path)
    for value in ("relative/state", ""):
        monkeypatch.setenv("LOCALAPPDATA", value)
        monkeypatch.setenv("XDG_STATE_HOME", value)

        assert paths.state_directory() == tmp_path / expected
