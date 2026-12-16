"""Preview and ask for interactive authorization on one disposable TCP listener."""

import subprocess
import sys

LISTENER = """import socket, sys
with socket.socket() as listener:
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    print(listener.getsockname()[1], flush=True)
    sys.stdin.readline()
"""


def main():
    if sys.platform != "win32" or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit(
            "Run this acceptance example in an interactive Windows terminal."
        )
    with subprocess.Popen(
        [sys._base_executable, "-I", "-u", "-c", LISTENER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            port = str(int(child.stdout.readline()))
            command = [
                sys.executable,
                "-I",
                "-m",
                "portsweep",
                "kill",
                port,
                "--tcp",
                "--pid",
                str(child.pid),
            ]
            print(
                f"Disposable listener on 127.0.0.1:{port}, PID {child.pid}", flush=True
            )
            subprocess.run([*command, "--dry-run"], check=True, timeout=30)
            print(
                "The next prompt targets this disposable listener. Enter cancels. Type yes to test the action.",
                flush=True,
            )
            subprocess.run(command, check=True)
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
