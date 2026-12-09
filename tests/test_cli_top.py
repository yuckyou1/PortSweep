import builtins
from types import ModuleType

import pytest

from portsweep import cli


def test_top_requires_extra_with_clear_message(monkeypatch, capsys):
    importing = builtins.__import__

    def no_textual(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "portsweep.dashboard":
            raise ModuleNotFoundError(name="textual")
        return importing(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", no_textual)
    assert cli.main(["top"]) == 1
    output = capsys.readouterr()
    guidance = " ".join(output.err.split())
    assert 'python -m pip install "portsweep[tui]"' in guidance
    assert 'pipx install --force "portsweep[tui]"' in guidance
    assert 'python -m pip install ".[tui]"' in guidance
    assert not output.out and "\x1b" not in output.err


def test_redirected_top_never_starts_terminal_driver(monkeypatch, capsys):
    module = ModuleType("portsweep.dashboard")
    module.Dashboard = lambda *_args, **_kwargs: pytest.fail("started terminal driver")
    monkeypatch.setitem(__import__("sys").modules, "portsweep.dashboard", module)
    monkeypatch.setattr(cli.output, "interactive_terminal", lambda _console: False)
    assert cli.main(["top", "--no-color"]) == 1
    output = capsys.readouterr()
    assert "interactive terminal" in output.err and "\x1b" not in output.err


@pytest.mark.parametrize("seconds", ["0", "1", "999", "inf", "2.5"])
def test_top_refresh_interval_is_bounded(seconds):
    with pytest.raises(SystemExit, match="2"):
        cli.main(["top", "--refresh", seconds])
