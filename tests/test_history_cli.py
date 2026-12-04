import time

import pytest
from test_monitor import FakeClock, endpoint, snapshot
from test_storage import record

from portsweep import cli, history_cli, storage
from portsweep.monitor import Sampler


@pytest.fixture
def history_file(tmp_path, monkeypatch):
    path = tmp_path / "state" / "history.sqlite3"
    monkeypatch.setattr(history_cli, "history_path", lambda: path)
    return path


def fake_watch(monkeypatch, responses):
    data = iter(responses)

    def collect(**kwargs):
        assert kwargs["observe_activity"]
        response = next(data)
        if isinstance(response, BaseException):
            raise response
        return response

    monkeypatch.setattr(history_cli, "collect", collect)
    monkeypatch.setattr(
        history_cli,
        "Sampler",
        lambda read, interval, duration: Sampler(
            read, interval, duration, clock=FakeClock()
        ),
    )


@pytest.mark.parametrize(
    "args",
    [
        ["watch", "--interval", "0.2"],
        ["watch", "--interval", "nan"],
        ["watch", "--interval", "99999"],
        ["watch", "--duration", "inf"],
        ["watch", "--port", "0"],
        ["watch", "--port", "443/tcp"],
        ["watch", "--tcp", "--udp"],
        ["history", "--days", "-1"],
        ["history", "--port", "65536"],
        ["storage"],
        ["storage", "prune"],
        ["storage", "prune", "--days", "30", "--yes", "--dry-run"],
    ],
)
def test_phase_two_validation(args):
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2


def test_unrecorded_watch_and_read_only_empty_commands_do_not_create_state(
    history_file,
    monkeypatch,
    capsys,
):
    udp = endpoint(protocol="udp")
    fake_watch(monkeypatch, [snapshot(udp)])
    monkeypatch.setenv("COLUMNS", "42")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert cli.main(["watch", "--udp", "--duration", "0.1", "--no-color"]) == 0
    out = capsys.readouterr().out
    assert "Recording off" in " ".join(out.split())
    assert "UDP not measured" in " ".join(out.split())
    assert "\x1b" not in out and max(map(len, out.splitlines())) <= 42
    assert cli.main(["history", "--port", "5432", "--days", "30"]) == 0
    assert cli.main(["storage", "status"]) == 0
    assert cli.main(["storage", "prune", "--days", "30", "--dry-run"]) == 0
    assert not history_file.parent.exists()


def test_interrupt_finalizes_recorded_watch_after_failure(
    history_file, monkeypatch, capsys
):
    fake_watch(
        monkeypatch,
        [snapshot(endpoint()), snapshot(coverage="Failed"), KeyboardInterrupt()],
    )
    assert cli.main(["watch", "--interval", "1", "--record"]) == 130
    out = capsys.readouterr().out
    assert "Watch interrupted" in out and "1 failed" in out
    assert "Endpoint changes are indeterminate" in out
    with storage.open_history(history_file) as db:
        status = db.execute("SELECT status, ended FROM session").fetchone()
        assert status["status"] == "interrupted" and status["ended"] is not None
        assert storage.database_status(db)["observations"] == 1
        assert storage.coverage_summary(db, 0)["failed"] == 1


def test_history_activity_states():
    row = dict(protocol="tcp", hits=0, eligible=3, slots=3)
    assert (
        history_cli._evidence(row)
        == "No TCP activity observed during available samples"
    )
    assert history_cli._evidence(row | {"hits": 1}) == "TCP activity observed"
    assert (
        history_cli._evidence(row | {"slots": 4}) == "Insufficient observation coverage"
    )
    assert history_cli._evidence(row | {"eligible": 0}) == "Unknown TCP activity"
    assert (
        history_cli._evidence(row | {"protocol": "udp"}) == "UDP activity not measured"
    )


def test_prune_confirmation_and_preview(history_file, monkeypatch, capsys):
    with storage.open_history(history_file, write=True, create=True) as db:
        record(db, time.time() - 40 * history_cli.DAY, endpoint())
        record(db, time.time(), endpoint(port=7531))
    args = ["storage", "prune", "--days", "30"]
    monkeypatch.setattr(history_cli, "interactive_terminal", lambda _: False)
    assert cli.main([*args, "--dry-run"]) == 0
    assert "Samples: 1 / Endpoint observations: 1 / Finished sessions: 1" in " ".join(
        capsys.readouterr().out.split()
    )
    assert cli.main(args) == 1
    assert "requires explicit confirmation" in capsys.readouterr().out
    monkeypatch.setattr(history_cli, "interactive_terminal", lambda _: True)
    monkeypatch.setattr("builtins.input", lambda message: "no")
    assert cli.main(args) == 0
    assert "Prune cancelled" in capsys.readouterr().out
    with storage.open_history(history_file) as db:
        assert storage.database_status(db)["observations"] == 2
    assert cli.main([*args, "--yes"]) == 0
    assert "Selected records pruned" in capsys.readouterr().out
    assert cli.main(["history", "--port", "7531", "--days", "7"]) == 0
    out = capsys.readouterr().out
    assert "7531" in out and "Insufficient observation coverage" in out
    assert "5432" not in out


def test_history_escapes_control_characters_in_imported_text_fields(
    history_file, capsys
):
    with storage.open_history(history_file, write=True, create=True) as db, db:
        record(db, time.time(), endpoint())
        db.execute("UPDATE endpoint SET pid=?", ("sample\x07value",))
    assert cli.main(["history", "--no-color"]) == 0
    output = capsys.readouterr().out
    assert "sample\\x07value" in output and "\x07" not in output
