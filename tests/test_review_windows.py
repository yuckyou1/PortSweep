import csv
import io
import json
import socket
import sys

import pytest
from test_watch_windows import child_listener, run_cli
from test_watch_windows import state as state

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows integration")
THRESHOLDS = ("--min-samples", "2", "--min-span", "1", "--max-age", "30")


def test_live_review_and_reports(state):
    env, path = state
    with (
        socket.socket() as server,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp,
    ):
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = str(server.getsockname()[1])
        udp.bind(("127.0.0.1", 0))
        idle = ("idle", "--port", port, *THRESHOLDS)
        assert "Insufficient observation coverage" in run_cli(env, *idle)
        assert not path.exists()
        run_cli(
            env,
            "watch",
            "--port",
            port,
            "--tcp",
            "--record",
            "--interval",
            "1",
            "--duration",
            "2.3",
        )
        output = run_cli(env, *idle, "--explain")
        assert (
            "Review candidate / TCP" in output
            and "This service may still be necessary" in output
        )
        result = json.loads(run_cli(env, "report", *idle, "--format", "json"))
        (item,) = result["records"]
        assert item["classification"] == "review_candidate" and item["pid"] is None
        assert item["local_address"] is None and item["process_name"] is None
        csv_rows = list(
            csv.DictReader(
                io.StringIO(run_cli(env, "report", *idle, "--format", "csv"))
            )
        )
        assert (
            csv_rows[0]["record_type"] == "metadata"
            and csv_rows[1]["classification"] == "review_candidate"
        )
        assert "UDP activity not measured" in run_cli(
            env, "idle", "--port", str(udp.getsockname()[1])
        )
        with socket.socket() as client:
            client.connect(server.getsockname())
            accepted, _ = server.accept()
            with accepted:
                active = run_cli(env, *idle)
                assert (
                    "Recent TCP activity observed" in active
                    and "Review candidate / TCP" not in active
                )
        assert server.fileno() >= 0 and udp.fileno() >= 0


def test_live_restart_has_no_eligible_history(state):
    env, _ = state
    with child_listener(0) as (old_pid, port):
        run_cli(
            env,
            "watch",
            "--port",
            port,
            "--tcp",
            "--record",
            "--interval",
            "1",
            "--duration",
            "2.3",
        )
        assert "Review candidate / TCP" in run_cli(
            env, "idle", "--port", port, *THRESHOLDS
        )
    with child_listener(port) as (new_pid, _):
        assert new_pid != old_pid
        report = json.loads(
            run_cli(
                env,
                "report",
                "idle",
                "--port",
                port,
                *THRESHOLDS,
                "--include-local-identifiers",
            )
        )
        current = next(row for row in report["records"] if row["current"])
        previous = next(row for row in report["records"] if not row["current"])
        assert current["pid"] == new_pid and current["first_observed_at"] is None
        assert current["classification"] == "insufficient_coverage"
        assert (
            previous["pid"] == old_pid
            and previous["classification"] == "historical_process_absent"
        )
