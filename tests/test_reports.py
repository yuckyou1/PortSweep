import csv
import io
import json
from dataclasses import replace
from pathlib import PureWindowsPath

import pytest
from test_monitor import endpoint
from test_review import NOW, inventory, save

from portsweep import cli, reports, review_cli, storage
from portsweep.paths import ordinary_windows_path


@pytest.fixture
def report_state(monkeypatch, tmp_path):
    path = tmp_path / "state" / "history.sqlite3"
    first = endpoint()
    first = replace(
        first,
        owner=replace(
            first.owner, process=replace(first.process, name="\x1b[31m=demo")
        ),
    )
    second = replace(first, port=6789)
    snap = inventory(first, second)
    monkeypatch.setattr(review_cli, "_state_path", lambda: path)
    monkeypatch.setattr(review_cli, "collect", lambda **kwargs: snap)
    monkeypatch.setattr(review_cli.time, "time", lambda: NOW)
    with storage.open_history(path, write=True, create=True) as db:
        save(db, first, [0, 0, 0])
        save(db, second, [0, 0, 0])
    return path, snap


@pytest.mark.parametrize("source", ["scan", "history", "idle"])
def test_json_export_schema_determinism_and_redaction(report_state, capsys, source):
    command = ["report", source, "--format", "json"]
    assert cli.main(command) == 0
    output = capsys.readouterr()
    assert not output.err and "\x1b" not in output.out
    payload = json.loads(output.out)
    assert payload["schema_version"] == 1 and payload["source"] == source
    assert payload["generated_at"].endswith("Z") and payload["limitations"]
    assert [r["endpoint"] for r in payload["records"]] == [1, 2]
    for row in payload["records"]:
        assert set(row) == set(reports.FIELDS)
        assert all(
            row[key] is None
            for key in ("local_address", "pid", "process_name", "process_created_at")
        )
    assert not any(
        value in output.out
        for value in ("sensitive path", "sensitive account", "demo", "0.0.0.0")
    )
    assert cli.main(command) == 0
    assert capsys.readouterr().out == output.out


@pytest.mark.parametrize(
    "value",
    [
        "=1",
        "+1",
        "-1",
        "@SUM(1)",
        "  =1",
        "\tvalue",
        "\rvalue",
        "\u202e＝1",
        "\x00@CALL",
    ],
)
def test_csv_formula_protection(value):
    assert reports._csv_cell(value).startswith("'")
    assert all(
        c not in reports._csv_cell(value) for c in ("\r", "\n", "\t", "\x00", "\u202e")
    )


def test_explicit_local_identifiers_and_csv_metadata(report_state, capsys):
    assert (
        cli.main(["report", "scan", "--format", "csv", "--include-local-identifiers"])
        == 0
    )
    output = capsys.readouterr().out
    rows = list(csv.DictReader(io.StringIO(output)))
    assert rows[0]["record_type"] == "metadata" and rows[0]["schema_version"] == "1"
    assert (
        rows[1]["record_type"] == "endpoint" and rows[1]["local_address"] == "0.0.0.0"
    )
    assert rows[1]["process_name"].startswith("'") and "\x1b" not in output
    assert "sensitive path" not in output and "sensitive account" not in output


def test_review_explanation_deduplicates_memory(report_state, capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "42")
    opts = ["--min-samples", "3", "--min-span", "4", "--max-age", "40"]
    assert cli.main(["idle", *opts, "--explain", "--no-color"]) == 0
    screen = capsys.readouterr().out
    assert screen.count("Review candidate /") == 2 and "\x1b" not in screen
    assert "This service may still be necessary" in " ".join(screen.split())
    assert cli.main(["report", "idle", *opts]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["associated_rss_bytes"] == 12345
    assert data["summary"]["verified_processes"] == 1
    assert all(
        row["classification"] == "review_candidate" and row["reasons"]
        for row in data["records"]
    )


def test_file_creation_is_exclusive_and_stdout_unadorned(
    report_state, tmp_path, capsys
):
    target = tmp_path / "report.json"
    args = ["report", "scan", "--output", str(target)]
    assert cli.main(args) == 0 and not capsys.readouterr().out
    data = target.read_bytes()
    assert json.loads(data)["source"] == "scan"
    assert cli.main(args) == 1
    out = capsys.readouterr()
    assert not out.out and "already exists" in out.err
    assert target.read_bytes() == data


def test_export_to_missing_directory_is_actionable(report_state, tmp_path, capsys):
    directory = tmp_path / "absent"
    assert cli.main(["report", "scan", "--output", str(directory / "report.json")]) == 1
    out = capsys.readouterr()
    assert not out.out and "Choose an existing output directory" in out.err
    assert not directory.exists()


def test_export_permission_error_is_actionable(
    report_state, tmp_path, monkeypatch, capsys
):
    from portsweep import reports

    def deny(*args):
        raise PermissionError("file permissions denied")

    with monkeypatch.context() as context:
        context.setattr(reports.os, "open", deny)
        assert (
            cli.main(["report", "scan", "--output", str(tmp_path / "report.json")]) == 1
        )
    out = capsys.readouterr()
    assert not out.out and "Choose a destination you can write to" in out.err


def test_missing_history_empty_export_and_corrupt_database(
    monkeypatch, tmp_path, capsys
):
    target = tmp_path / "empty" / "history.sqlite3"
    monkeypatch.setattr(review_cli, "_state_path", lambda: target)
    assert cli.main(["report", "history", "--format", "csv"]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 1 and rows[0]["record_type"] == "metadata"
    assert json.loads(rows[0]["coverage"])["status"] == "missing_history"
    assert not target.parent.exists()
    target.parent.mkdir(mode=0o700)
    target.write_bytes(b"corrupt fake database" * 50)
    target.chmod(0o600)
    assert cli.main(["report", "history"]) == 1
    out = capsys.readouterr()
    assert not out.out and "corrupt" in out.err


def test_failed_inventory_keeps_diagnostics_off_stdout(monkeypatch, capsys):
    monkeypatch.setattr(
        review_cli, "collect", lambda **kwargs: inventory(coverage="Failed")
    )
    assert cli.main(["report", "scan"]) == 1
    out = capsys.readouterr()
    assert json.loads(out.out)["coverage"]["status"] == "failed"
    assert "Socket inventory unavailable" in out.err


@pytest.mark.parametrize(
    "value",
    [
        r"\\server\share\report.json",
        r"\\.\NUL",
        r"\\?\C:\report.json",
        r"C:report.json",
        r"C:\report.json:stream",
        r"output\NUL.json",
    ],
)
def test_windows_destinations_must_be_ordinary_local_files(value):
    assert not ordinary_windows_path(PureWindowsPath(value))
    assert ordinary_windows_path(PureWindowsPath(r"C:\reports\review.json"))
