"""Install a wheel outside the checkout and exercise the portable CLI surface."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

PIP_VERSION = "26.3"


def smoke(wheel: Path, wheelhouse: Path | None, *, tui=False) -> None:
    with tempfile.TemporaryDirectory(prefix="portsweep-smoke-") as directory:
        root = Path(directory).resolve()
        environment = root / "venv"
        home = root / "home"
        home.mkdir()
        venv.EnvBuilder(with_pip=True).create(environment)
        scripts = environment / ("Scripts" if os.name == "nt" else "bin")
        launcher = scripts / ("portsweep.exe" if os.name == "nt" else "portsweep")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        options = (
            ["--no-index", "--find-links", str(wheelhouse)]
            if wheelhouse
            else [
                "--index-url",
                "https://pypi.org/simple",
            ]
        )
        env = dict(
            os.environ,
            HOME=str(home),
            XDG_STATE_HOME=str(root / "state"),
            LOCALAPPDATA=str(root / "profile"),
            NO_COLOR="1",
            COLUMNS="110",
        )
        package = f"{wheel}[tui]" if tui else str(wheel)
        for item in (f"pip=={PIP_VERSION}", package):
            subprocess.run(
                [
                    python,
                    "-m",
                    "pip",
                    "--isolated",
                    "--disable-pip-version-check",
                    "install",
                    *options,
                    item,
                ],
                cwd=root,
                env=env,
                check=True,
            )
        subprocess.run([python, "-m", "pip", "check"], cwd=root, env=env, check=True)

        def run(*args, expected=0):
            result = subprocess.run(
                args,
                cwd=root,
                env=env,
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            codes = (expected,) if isinstance(expected, int) else expected
            if result.returncode not in codes:
                raise RuntimeError(
                    f"{args[1:]} returned {result.returncode}: {result.stderr.strip()}"
                )
            return result.stdout

        for command in (
            "scan",
            "check",
            "free",
            "inspect",
            "projects",
            "docker",
            "top",
            "doctor",
            "watch",
            "history",
            "storage",
            "snapshot",
            "diff",
            "idle",
            "report",
            "kill",
            "cleanup",
        ):
            run(launcher, command, "--help")
        assert run(launcher, "--version") == run(
            python, "-I", "-m", "portsweep", "--version"
        )
        run(launcher, "top", "--no-color", expected=1)
        if tui:
            run(
                python,
                "-I",
                "-c",
                """
import asyncio
from portsweep.dashboard import Dashboard

async def smoke():
    app = Dashboard('smoke', interval=120, monochrome=True)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.press('question_mark', 'escape', 'q')

asyncio.run(smoke())
""",
            )
        else:
            run(
                python,
                "-I",
                "-c",
                "import importlib.util; assert importlib.util.find_spec('textual') is None",
            )
        run(
            python,
            "-I",
            "-c",
            "import sys,portsweep; from pathlib import Path; assert Path(portsweep.__file__).is_relative_to(Path(sys.prefix))",
        )
        diagnosis = run(launcher, "doctor")
        denied = sys.platform == "darwin" and "Socket collection: Denied" in diagnosis
        named_supported = sys.platform in ("win32", "linux")
        if not named_supported:
            run(launcher, "snapshot", "save", "unsupported-smoke", expected=1)
            run(launcher, "snapshot", "list", expected=1)
        if denied:
            payload = json.loads(run(launcher, "report", "scan", expected=1))
            assert payload["coverage"]["status"] == "denied"
            run(launcher, "kill", "5432", "--dry-run", expected=1)
            run(launcher, "watch", "--duration", "0.1", "--record", expected=1)
            assert "1 samples / 0 observations" in run(launcher, "storage", "status")
            print(
                "Installed macOS smoke verified the unprivileged socket denial and history diagnostics."
            )
        else:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen()
                port = str(listener.getsockname()[1])
                check = json.loads(
                    run(
                        launcher,
                        "check",
                        port,
                        "--json",
                        "--address",
                        "127.0.0.1",
                        expected=1,
                    )
                )
                assert (
                    check["schema_version"] == 1
                    and check["status"] == "observed_binding"
                )
                assert check["assessments"][0]["bindings"][0]["pid"] is None
                assert "Local inventory" in run(launcher, "scan", "--tcp")
                grouped = run(
                    launcher,
                    "scan",
                    "--group",
                    "process",
                    "--compact",
                    "--pid",
                    str(os.getpid()),
                    "--port",
                    port,
                    "--tcp",
                )
                assert (
                    f"PID {os.getpid()}" in grouped
                    and "Matching endpoints: 1" in grouped
                )
                assert "Loopback" in run(launcher, "inspect", port)
                project_root = root / "project"
                project_root.mkdir()
                (project_root / "pyproject.toml").touch()
                previous = Path.cwd()
                try:
                    # The listener belongs to this smoke-test Python process.
                    os.chdir(project_root)
                    projects = json.loads(
                        run(
                            launcher,
                            "projects",
                            "--port",
                            port,
                            "--path",
                            str(project_root),
                            "--json",
                        )
                    )
                finally:
                    os.chdir(previous)
                assert projects["schema_version"] == 1
                if sys.platform != "darwin":
                    assert any(group["attributed"] for group in projects["groups"])
                if named_supported:
                    run(launcher, "snapshot", "save", "wheel-smoke")
                    snapshot = json.loads(
                        run(launcher, "snapshot", "inspect", "wheel-smoke", "--json")
                    )
                    assert (
                        snapshot["schema_version"] == 1
                        and not snapshot["local_identifiers_included"]
                    )
                    assert any(row["port"] == int(port) for row in snapshot["bindings"])
                    comparison = json.loads(
                        run(
                            launcher,
                            "diff",
                            "wheel-smoke",
                            "wheel-smoke",
                            "--json",
                            expected=(0, 5),
                        )
                    )
                    assert comparison["compatible"] and not comparison["changes"]
                assert "Recording on" in run(
                    launcher,
                    "watch",
                    "--port",
                    port,
                    "--tcp",
                    "--duration",
                    "0.1",
                    "--record",
                )
                assert port in run(launcher, "history", "--port", port)
                status = run(launcher, "storage", "status")
                expected_count = 1 if named_supported else 0
                assert (
                    "schema 3" in status
                    and f"Named snapshots: {expected_count}" in status
                )
                assert "Samples: 0" in run(
                    launcher, "storage", "prune", "--days", "30", "--dry-run"
                )
                assert "coverage" in run(launcher, "idle", "--port", port).lower() or (
                    "Recent TCP activity" in run(launcher, "idle", "--port", port)
                )
                payload = json.loads(run(launcher, "report", "scan", "--port", port))
                assert payload["records"] and all(
                    row["pid"] is None for row in payload["records"]
                )
                run(launcher, "cleanup", "--dry-run")
                if named_supported:
                    run(launcher, "snapshot", "delete", "wheel-smoke", "--yes")
                assert listener.fileno() >= 0
            print(
                "Installed CLI smoke passed with an owned loopback listener and disposable history."
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument(
        "--tui",
        action="store_true",
        help="install and smoke-test the optional dashboard extra",
    )
    args = parser.parse_args()
    wheels = (
        [args.wheel] if args.wheel else sorted(Path("dist").glob("portsweep-*.whl"))
    )
    if len(wheels) != 1:
        parser.error("Build one wheel in dist or pass --wheel explicitly.")
    smoke(
        wheels[0].resolve(),
        args.wheelhouse.resolve() if args.wheelhouse else None,
        tui=args.tui,
    )
