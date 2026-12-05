"""Exercise an offline published-wheel upgrade against disposable history."""

import argparse
import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import tempfile
import venv
from contextlib import closing
from pathlib import Path

STABLE_SHA256 = "2177c594363f40a0038ef4fa50a5e654028225131fdb97a0e5b9a456917ccb5a"


def verify(stable, candidate, wheelhouse):
    if hashlib.sha256(stable.read_bytes()).hexdigest() != STABLE_SHA256:
        raise ValueError(
            "The published v0.1.0 wheel does not match the approved digest."
        )
    candidate_name = candidate.name.split("-")
    if (
        len(candidate_name) < 5
        or candidate_name[0] != "portsweep"
        or candidate.suffix != ".whl"
    ):
        raise ValueError("Select a locally built PortSweep candidate wheel.")
    candidate_version = candidate_name[1]

    with (
        tempfile.TemporaryDirectory(prefix="portsweep-upgrade-") as directory,
        socket.socket() as server,
    ):
        root = Path(directory)
        python = (
            root
            / "python"
            / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        )
        venv.EnvBuilder(with_pip=True).create(root / "python")
        state_root = root / "state"
        env = dict(
            os.environ,
            LOCALAPPDATA=str(state_root),
            XDG_STATE_HOME=str(state_root),
            NO_COLOR="1",
            COLUMNS="100",
        )
        database = (
            state_root
            / ("PortSweep" if os.name == "nt" else "portsweep")
            / "history.sqlite3"
        )

        def install(package):
            subprocess.run(
                [
                    python,
                    "-I",
                    "-m",
                    "pip",
                    "--disable-pip-version-check",
                    "install",
                    "--no-index",
                    "--find-links",
                    wheelhouse,
                    "--force-reinstall",
                    package,
                ],
                cwd=root,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
                timeout=150,
            )

        def run(*args, code=(0,)):
            result = subprocess.run(
                [python, "-I", "-m", "portsweep", *args],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode not in code:
                raise RuntimeError(
                    f"{args[0]} returned {result.returncode}: {result.stderr}"
                )
            return result.stdout, result.stderr

        def stored():
            with closing(
                sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
            ) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                counts = [
                    db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                    for table in ("session", "sample", "observation")
                ]
                assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                return version, counts

        server.bind(("127.0.0.1", 0))
        server.listen()
        port = str(server.getsockname()[1])
        install(stable)
        assert "0.1.0" in run("--version")[0]
        run("watch", "--duration", "0.15", "--record", "--tcp", "--port", port)
        initial_schema, original_counts = stored()
        assert initial_schema == 2 and all(original_counts)
        assert port in run("history", "--port", port)[0]
        baseline = json.loads(run("report", "scan", "--port", port)[0])
        assert baseline["records"]

        install(candidate)
        assert run("--version")[0].strip() == f"portsweep {candidate_version}"
        assert port in run("inspect", port)[0]
        assert port in run("history", "--port", port)[0] and stored() == (
            2,
            original_counts,
        )
        upgraded = json.loads(run("report", "scan", "--port", port)[0])
        assert upgraded["schema_version"] == baseline["schema_version"]
        assert set(baseline["records"][0]) == set(upgraded["records"][0])
        assert upgraded["records"][0]["pid"] is None
        assert "[tui]" in run("top", code=(1,))[1]
        run("snapshot", "save", "migration-fixture")
        assert stored() == (3, original_counts)
        assert "migration-fixture" in run("snapshot", "list")[0]

        install(stable)
        assert "schema" in run("history", "--port", port, code=(1,))[1].lower()
        assert stored() == (3, original_counts)

        install(f"{candidate}[tui]")
        result = run("top", "--no-color", code=(1,))[1]
        assert "interactive terminal" in result
        assert "migration-fixture" in run("snapshot", "list")[0]
        assert port in run("history", "--port", port)[0]
        print(
            "Verified v0.1.0 wheel, schema 2 read, upgrade to schema 3, preserved history and report schema, downgrade refusal, and optional dashboard installation."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stable", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--wheelhouse", type=Path, required=True)
    opts = parser.parse_args()
    verify(
        opts.stable.resolve(strict=True),
        opts.candidate.resolve(strict=True),
        opts.wheelhouse.resolve(strict=True),
    )
