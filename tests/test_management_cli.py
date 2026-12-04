from contextlib import contextmanager
from dataclasses import replace

import pytest
from test_management import inventory
from test_monitor import endpoint

from portsweep import cli, management, management_cli, review


@pytest.fixture
def fake(monkeypatch):
    row, udp, other = (
        endpoint(),
        endpoint(protocol="udp", port=8288),
        endpoint(pid=31, port=9913),
    )
    process = replace(row.process, name="sample[bold]\x1b[2J")
    row = replace(row, owner=replace(row.owner, process=process))
    udp = replace(udp, owner=replace(udp.owner, process=process))
    snap = inventory(row, udp, other)
    sent = []
    findings = [
        review.Finding(
            "tcp",
            4,
            selected.address,
            selected.port,
            selected.scope,
            pid=selected.pid,
            created=selected.process.created,
            current=True,
            classification=review.CANDIDATE,
            reasons=("Synthetic coverage.",),
        )
        for selected in (row, other)
    ]

    @contextmanager
    def pin(plan):
        yield None

    def execute(plan, handle, *, force, timeout, on_sent):
        sent.append((plan.target.pid, force, timeout))
        on_sent()
        return management.Outcome("released", "Original process exited.", complete=True)

    monkeypatch.setattr(management, "snapshot", lambda: snap)
    monkeypatch.setattr(management, "pin", pin)
    monkeypatch.setattr(management, "execute", execute)
    monkeypatch.setattr(management_cli, "_history", lambda *args: findings)
    monkeypatch.setattr(
        management_cli, "_review", lambda *args: (findings, snap, None, False, {})
    )
    return sent, row, other


@pytest.mark.parametrize(
    "args",
    [
        ["kill"],
        ["kill", "0"],
        ["kill", "65536"],
        ["kill", "5432/tcp"],
        ["kill", "5432", "--pid", "-1"],
        ["kill", "5432", "--pid", "4294967296"],
        ["kill", "5432", "--tcp", "--udp"],
        ["kill", "5432", "--dry-run", "--yes"],
        ["kill", "5432", "--ye"],
        ["kill", "5432", "--yes", "--for"],
        ["storage", "prune", "--days", "30", "--y"],
        ["kill", "5432", "--timeout", "NaN"],
        ["kill", "5432", "--timeout", "3601"],
        ["cleanup", "--yes"],
    ],
)
def test_management_cli_validates_args(args):
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2


@pytest.mark.parametrize("width", [24, 44])
def test_dry_run_narrow_and_no_color(fake, capsys, monkeypatch, width):
    sent, _, _ = fake
    monkeypatch.setenv("COLUMNS", str(width))
    assert cli.main(["kill", "5432", "--tcp", "--dry-run", "--no-color"]) == 0
    rendered = capsys.readouterr().out
    assert "5432" in rendered and "8288" in rendered and "[bold]" in rendered
    assert "\x1b" not in rendered and max(map(len, rendered.splitlines())) <= width
    assert "Dry run" in rendered and not sent


def test_noninteractive_requires_explicit_yes(fake, monkeypatch, capsys):
    sent, row, _ = fake
    monkeypatch.setattr(management_cli, "_interactive", lambda _: False)
    assert cli.main(["kill", "5432"]) == 1
    assert "explicit --yes" in " ".join(capsys.readouterr().err.split())
    assert not sent
    assert cli.main(["kill", "5432", "--yes", "--force", "--timeout", "10"]) == 0
    rendered = capsys.readouterr().out
    assert rendered.index("Termination requested") < rendered.index(
        "Original process exited"
    )
    assert sent == [(row.pid, True, 10)]


@pytest.mark.parametrize("answer,expected", [("", False), ("no", False), ("yes", True)])
def test_interactive_confirmation_defaults_to_no(fake, monkeypatch, answer, expected):
    sent, _, _ = fake
    monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    assert cli.main(["kill", "5432"]) == 0
    assert bool(sent) is expected


def test_cleanup_no_default_selection_and_preview_only(fake, monkeypatch, capsys):
    sent, _, _ = fake
    monkeypatch.setattr(management_cli, "_interactive", lambda _: False)
    assert cli.main(["cleanup"]) == 0
    assert "Preview only" in capsys.readouterr().out and not sent
    monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
    monkeypatch.setattr(management_cli, "_read", lambda _: "")
    assert cli.main(["cleanup"]) == 0
    assert "No targets selected" in capsys.readouterr().out and not sent


def test_cleanup_selects_only_individual_confirmed_processes(fake, monkeypatch, capsys):
    sent, row, other = fake
    monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
    inputs = iter((str(other.pid), "yes"))
    monkeypatch.setattr(management_cli, "_read", lambda _: next(inputs))
    assert cli.main(["cleanup"]) == 0
    output = capsys.readouterr().out
    assert "Selected impact preview" in output and f"PID {other.pid} outcome" in output
    assert sent == [(other.pid, False, 5)] and row.pid != other.pid


def test_cleanup_reports_partial_failure(fake, monkeypatch, capsys):
    sent, row, other = fake
    monkeypatch.setattr(management_cli, "_interactive", lambda _: True)
    inputs = iter((f"{row.pid},{other.pid}", "yes"))
    monkeypatch.setattr(management_cli, "_read", lambda _: next(inputs))
    original = management.execute

    def execute(plan, handle, **kwargs):
        if plan.target.pid == row.pid:
            raise PermissionError()
        return original(plan, handle, **kwargs)

    monkeypatch.setattr(management, "execute", execute)
    assert cli.main(["cleanup"]) == 1
    output = " ".join(capsys.readouterr().out.split())
    assert "denied access" in output and f"PID {other.pid} outcome" in output
    assert sent == [(other.pid, False, 5)]
