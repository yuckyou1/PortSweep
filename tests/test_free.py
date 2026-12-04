from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_conflicts import binding, inventory
from test_management import Handle

from portsweep import cli, conflict_cli, management, management_cli
from portsweep.inventory import Owner, OwnerStatus


@pytest.fixture
def terminal(monkeypatch):
    monkeypatch.setattr(conflict_cli, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(management_cli, "_interactive", lambda _: True)

    def answers(*items):
        response = iter(items)
        monkeypatch.setattr(management_cli, "_read", lambda _: next(response))

    return answers


@pytest.fixture
def pinned(monkeypatch):
    plans = []
    handle = Handle()

    @contextmanager
    def pin(plan):
        plans.append(plan)
        yield handle

    monkeypatch.setattr(management, "pin", pin)
    return plans, handle


def test_free_with_no_bind_has_no_menu(monkeypatch, terminal, capsys):
    terminal()
    monkeypatch.setattr(management, "snapshot", lambda: inventory())
    assert cli.main(["free", "3000"]) == 0
    assert "No matching binding observed" in capsys.readouterr().out


def test_inspect_and_candidates_remain_read_only(monkeypatch, terminal, pinned, capsys):
    terminal("invalid", "i", "a")
    first = binding()
    monkeypatch.setattr(management, "snapshot", lambda: inventory(first))
    monkeypatch.setattr(
        conflict_cli, "collect", lambda **kwargs: inventory(first, binding(port=3001))
    )
    assert cli.main(["free", "3000"]) == 0
    out = capsys.readouterr().out
    assert "Choose one of the listed actions" in out
    assert "Process association: Verified" in out
    assert "Candidate ports (TCP): 3002, 3003, 3004" in out
    assert pinned[0] == [] and pinned[1].signals == []


def test_unresolved_owner_offers_only_read_only_actions(
    monkeypatch, terminal, pinned, capsys
):
    terminal("p", "")
    row = replace(binding(), owner=Owner(OwnerStatus.DENIED))
    monkeypatch.setattr(management, "snapshot", lambda: inventory(row))
    assert cli.main(["free", "3000"]) == 0
    out = capsys.readouterr().out
    assert "Termination is blocked" in out
    assert "[p] Preview termination" not in out and pinned[0] == []


@pytest.mark.parametrize("arguments", [("--dry-run",), ()])
def test_dry_run_and_redirected_free_never_signal(
    arguments, monkeypatch, terminal, pinned, capsys
):
    terminal()
    monkeypatch.setattr(management_cli, "_interactive", lambda _: bool(arguments))
    first, extra = binding(), binding(port=5353, protocol="udp")
    monkeypatch.setattr(management, "snapshot", lambda: inventory(first, extra))
    assert cli.main(["free", "3000", *arguments]) == 0
    out = capsys.readouterr().out
    assert "Visible affected endpoints" in out
    assert "TCP 127.0.0.1:3000" in out and "UDP 127.0.0.1:5353" in out
    assert "No termination attempted" in out
    assert len(pinned[0]) == 1 and pinned[1].signals == []


def test_shared_owners_require_selection_and_accept_decline(
    monkeypatch, terminal, pinned, capsys
):
    terminal("p", "no-pid", "p", "42", "")
    first, second = binding(), binding(pid=42)
    monkeypatch.setattr(management, "snapshot", lambda: inventory(first, second))
    assert cli.main(["free", "3000"]) == 0
    out = capsys.readouterr().out
    assert "Select a listed PID" in out and "Cancelled" in out
    assert pinned[0][0].target.pid == second.pid and pinned[1].signals == []


def test_protected_docker_is_read_only_and_dry_run_is_refused(
    monkeypatch, terminal, capsys
):
    terminal("")
    row = binding(name="com.docker.backend")
    monkeypatch.setattr(management, "snapshot", lambda: inventory(row))
    assert cli.main(["free", "3000"]) == 0
    out = capsys.readouterr().out
    assert "Container attribution is planned for Phase C." in out
    assert "[p] Preview termination" not in out
    assert cli.main(["free", "3000", "--dry-run"]) == 1
    assert "protected or shared infrastructure" in capsys.readouterr().err


@pytest.mark.parametrize("reused_pid", [True, False])
def test_stale_selection_rejected_after_confirmation(
    monkeypatch, terminal, pinned, capsys, reused_pid
):
    terminal("p", "yes")
    first = binding()
    if reused_pid:
        changed = replace(
            first, owner=Owner(OwnerStatus.VERIFIED, replace(first.process, created=11))
        )
        after = inventory(changed)
    else:
        after = inventory(first, binding(pid=42))
    snapshots = iter((inventory(first), after))
    monkeypatch.setattr(management, "snapshot", lambda: next(snapshots))
    assert cli.main(["free", "3000"]) == 1
    result = capsys.readouterr()
    assert (
        "identity changed" if reused_pid else "ownership or impact changed"
    ) in result.err
    assert "Termination requested" not in result.out
    assert pinned[1].signals == []


def test_free_reports_rebind_after_original_process_exits(
    monkeypatch, terminal, pinned, capsys
):
    terminal("p", "yes")
    monkeypatch.setenv("COLUMNS", "110")
    first, replacement = binding(), binding(pid=42)
    monkeypatch.setattr(management, "snapshot", lambda: inventory(first))
    monkeypatch.setattr(management, "collect", lambda **kwargs: inventory(replacement))
    monkeypatch.setattr(management, "_check_local_protections", lambda _: None)
    assert cli.main(["free", "3000"]) == 1
    out = capsys.readouterr().out
    assert "Original process exited, but a requested binding remains visible." in out
    assert "PID 42 (different process instance)" in out
    assert pinned[1].signals == [False]


def test_free_check_narrow_output_escapes_untrusted_process_names(
    monkeypatch, terminal, capsys
):
    terminal("")
    row = binding(name="[bold]node\x1b[2J\u202e")
    monkeypatch.setenv("COLUMNS", "34")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(management, "snapshot", lambda: inventory(row))
    assert cli.main(["free", "3000"]) == 0
    out = capsys.readouterr().out
    assert "[bold]node" in out and "\x1b" not in out and "\u202e" not in out
    assert max(map(len, out.splitlines())) <= 34
