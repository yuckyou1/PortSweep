"""Demonstrate PortSweep on one disposable Windows loopback listener."""

import argparse
import os
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

LISTENER = """import socket, sys
with socket.socket() as server:
    server.bind(("127.0.0.1", 0))
    server.listen()
    print(server.getsockname()[1], flush=True)
    with server.accept()[0]:
        sys.stdin.readline()
"""


def demonstrate(child, state, terminate):
    port = str(int(child.stdout.readline()))
    pid = str(child.pid)
    env = dict(os.environ, LOCALAPPDATA=state, NO_COLOR="1", COLUMNS="110")

    def run(*args, evidence, lines):
        result = subprocess.run(
            [sys.executable, "-I", "-m", "portsweep", *args],
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if result.returncode or any(item not in result.stdout for item in evidence):
            raise SystemExit(f"{args[0]} did not produce the expected demo result.")
        redacted_args = [
            arg.replace(port, "<port>", 1)
            if arg in (port, f"{port}/tcp")
            else "<pid>"
            if arg == pid
            else arg
            for arg in args
        ]
        print("$ portsweep", *redacted_args)
        for line in lines:
            print(line)

    with socket.create_connection(("127.0.0.1", int(port)), timeout=5):
        run(
            "scan",
            "--tcp",
            evidence=(f" {port} ", f" {pid} "),
            lines=("TCP  127.0.0.1:<port>  PID <pid>  Loopback",),
        )
        run("inspect", f"{port}/tcp", evidence=(f"PID: {pid}",), lines=("PID: <pid>",))
        run(
            "watch",
            "--tcp",
            "--port",
            port,
            "--record",
            "--duration",
            "0.1",
            evidence=("TCP observed (1)",),
            lines=("TCP observed (1)",),
        )
        run(
            "idle",
            "--port",
            port,
            "--explain",
            evidence=("Recent TCP activity observed",),
            lines=("Recent TCP activity observed",),
        )
        kill = ("kill", port, "--tcp", "--pid", pid)
        run(
            *kill,
            "--dry-run",
            evidence=(f"127.0.0.1:{port}", "Dry run. No termination attempted."),
            lines=("Dry run. No termination attempted.",),
        )
        if terminate:
            if child.poll() is not None:
                raise SystemExit("The disposable listener exited before authorization.")
            outcome = "Original process exited. The requested bindings are no longer observed."
            run(
                *kill,
                "--yes",
                evidence=(f"Termination requested for PID {pid}.", outcome),
                lines=(
                    "Termination requested for PID <pid>. Verifying outcome.",
                    outcome,
                ),
            )
            child.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--terminate", action="store_true", help="Authorize stopping the demo child."
    )
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("run in an interactive Windows session or use examples/demo.py")

    with (
        TemporaryDirectory(prefix="portsweep-demo-") as state,
        subprocess.Popen(
            [sys._base_executable, "-I", "-c", LISTENER],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        ) as child,
    ):
        try:
            demonstrate(child, state, args.terminate)
        finally:
            if child.poll() is None:
                child.stdin.close()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)


if __name__ == "__main__":
    main()
