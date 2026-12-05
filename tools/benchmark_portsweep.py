"""Pair installed builds on one workstation using disposable benchmark state."""

import argparse
import json
import math
import os
import platform
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from statistics import median

import psutil


def measure(python, command, root, env, accepted=(0,)):
    began = time.perf_counter()
    peak = 0
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        with subprocess.Popen(
            [python, "-I", "-m", "portsweep", *command],
            cwd=root,
            env=env,
            stdout=output,
            stderr=errors,
        ) as process:
            inspected = psutil.Process(process.pid)
            while process.poll() is None:
                try:
                    related = [inspected, *inspected.children(recursive=True)]
                    sizes = []
                    for item in related:
                        try:
                            sizes.append(item.memory_info().rss)
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            continue
                    peak = max(peak, sum(sizes))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
                if time.perf_counter() - began > 30:
                    process.kill()
                    raise RuntimeError(f"Timed out on {command[0]}")
                time.sleep(0.02)
            if process.returncode not in accepted:
                raise RuntimeError(
                    f"Unexpected exit {process.returncode} for {command[0]}"
                )
            output.seek(0)
            return (
                (time.perf_counter() - began) * 1000,
                peak,
                process.returncode,
                output.read(),
            )


def summarize(samples):
    times = sorted(sample[0] for sample in samples)
    return {
        "samples": len(times),
        "median_ms": round(median(times), 2),
        "p95_ms": round(times[math.ceil(0.95 * len(times)) - 1], 2),
        "peak_sampled_rss_bytes": max(sample[1] for sample in samples),
        "exit_codes": sorted({sample[2] for sample in samples}),
    }


def commands(port):
    return {
        "version": (("--version",), (0,)),
        "help": (("--help",), (0,)),
        "scan": (("scan",), (0,)),
        "grouped_compact": (("scan", "--group", "process", "--compact"), (0,)),
        "inspect": (("inspect", port), (0,)),
        "batch_check": (("check", port, "3000", "5432", "--json"), (0, 1, 3)),
        "suggest": (("free", port, "--suggest"), (0, 1)),
        "projects": (("projects", "--compact"), (0,)),
        "docker": (("docker", "--json"), (0, 1)),
        "save": (("snapshot", "save"), (0,)),
        "inspect_snapshot": (("snapshot", "inspect", "before", "--json"), (0,)),
        "saved_diff": (("diff", "before", "after", "--json"), (0, 5)),
        "current_diff": (("diff", "before", "--json"), (0, 5)),
        "json_report": (("report", "scan"), (0,)),
    }


def benchmark(programs, trials):
    samples = {label: {} for label in programs}
    capture = {}
    versions = {}
    with (
        tempfile.TemporaryDirectory(prefix="portsweep-benchmark-") as directory,
        socket.socket() as tcp,
    ):
        root = Path(directory)
        tcp.bind(("127.0.0.1", 0))
        tcp.listen()
        port = str(tcp.getsockname()[1])
        environments = {}
        for label, python in programs.items():
            state = root / label
            (state / "Temp").mkdir(parents=True)
            env = dict(
                os.environ,
                LOCALAPPDATA=str(state),
                XDG_STATE_HOME=str(state),
                NO_COLOR="1",
                COLUMNS="100",
            )
            environments[label] = env
            versions[label] = json.loads(
                subprocess.check_output(
                    [
                        python,
                        "-I",
                        "-c",
                        "import json,platform; from importlib.metadata import version; print(json.dumps([platform.python_version(),*(version(name) for name in ('portsweep','psutil','rich'))]))",
                    ],
                    cwd=root,
                    env=env,
                    timeout=30,
                )
            )
            for name in ("before", "after"):
                measure(python, ("snapshot", "save", name), root, env)
            _, _, _, output = measure(
                python, ("snapshot", "inspect", "before", "--json"), root, env
            )
            metadata = json.loads(output)["snapshot"]
            capture[label] = {
                key: metadata[key] for key in ("endpoint_count", "visibility")
            }
        labels = tuple(programs)
        for name, (command, accepted) in commands(port).items():
            for trial in range(trials):
                for label in labels if trial % 2 == 0 else reversed(labels):
                    arguments = (
                        (*command, f"sample-{trial}") if name == "save" else command
                    )
                    sample = measure(
                        programs[label], arguments, root, environments[label], accepted
                    )
                    samples[label].setdefault(name, []).append(sample[:3])
    return {
        "system": platform.platform(),
        "logical_cpu_count": os.cpu_count(),
        "host_memory_bytes": psutil.virtual_memory().total,
        "versions_python_portsweep_psutil_rich": versions,
        "capture": capture,
        "fresh_cli": {
            label: {name: summarize(rows) for name, rows in values.items()}
            for label, values in samples.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline",
        type=Path,
        required=True,
        help="Python executable with baseline PortSweep installed",
    )
    parser.add_argument(
        "--candidate",
        type=Path,
        required=True,
        help="Python executable with candidate PortSweep installed",
    )
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.trials <= 20:
        parser.error("Use 1 to 20 trials per command.")
    programs = {
        "baseline": args.baseline.resolve(strict=True),
        "candidate": args.candidate.resolve(strict=True),
    }
    print(json.dumps(benchmark(programs, args.trials), indent=2))


if __name__ == "__main__":
    main()
