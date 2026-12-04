import pytest

from portsweep.cli import main


def test_help_shows_project_status(capsys):
    assert main([]) == 0
    assert "Phase 0 scaffold" in capsys.readouterr().out


def test_version_reports_installed_package(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("portsweep ")
