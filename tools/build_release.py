"""Build two identical distribution sets from the same clean Git archive."""

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

from normalize_sdist import normalize


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def unpack(archive, source):
    with zipfile.ZipFile(archive) as opened:
        for member in opened.infolist():
            path = PurePosixPath(member.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or ":" in member.filename
                or "\\" in member.filename
                or stat.S_ISLNK(member.external_attr >> 16)
            ):
                raise ValueError("Git archive contains an unsupported path or link")
        opened.extractall(source)


def build(source, output, env):
    with (source / "pyproject.toml").open("rb") as handle:
        package = tomllib.load(handle)["project"]
    if package["name"] != "portsweep":
        raise ValueError("expected PortSweep source")
    version = package["version"]
    subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--no-isolation",
            "--outdir",
            str(output),
            str(source),
        ],
        env=env,
        check=True,
    )
    wheel = f"portsweep-{version}-py3-none-any.whl"
    sdist = f"portsweep-{version}.tar.gz"
    if {path.name for path in output.iterdir()} != {wheel, sdist}:
        raise ValueError("unexpected distribution set")
    normalize(output / sdist, int(env["SOURCE_DATE_EPOCH"]))
    return {
        name: hashlib.sha256((output / name).read_bytes()).hexdigest()
        for name in (wheel, sdist)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", default="HEAD", help="reviewed source commit")
    parser.add_argument(
        "--outdir", required=True, type=Path, help="empty output directory"
    )
    args = parser.parse_args()
    destination = args.outdir.resolve()
    if destination.exists() and (
        not destination.is_dir() or any(destination.iterdir())
    ):
        parser.error("choose an empty output directory")
    commit = git(
        "rev-parse", "--verify", "--end-of-options", f"{args.commit}^{{commit}}"
    )
    env = dict(os.environ, SOURCE_DATE_EPOCH=git("show", "-s", "--format=%ct", commit))
    with tempfile.TemporaryDirectory(prefix="portsweep-release-") as directory:
        stage = Path(directory)
        archive = stage / "source.zip"
        subprocess.run(
            ["git", "archive", "--format=zip", f"--output={archive}", commit],
            check=True,
        )
        outputs = [stage / f"dist-{run}" for run in (1, 2)]
        digests = []
        for i, output in enumerate(outputs, 1):
            source = stage / f"source-{i}"
            unpack(archive, source)
            digests.append(build(source, output, env))
        if digests[0] != digests[1]:
            raise ValueError("the two independent distribution builds differ")
        files = [outputs[0] / name for name in digests[0]]
        subprocess.run(
            [sys.executable, "-m", "twine", "check", "--strict", *files], check=True
        )
        destination.mkdir(parents=True, exist_ok=True)
        for artifact in files:
            shutil.copyfile(artifact, destination / artifact.name)
        manifest = "".join(f"{digest}  {name}\n" for name, digest in digests[0].items())
        (destination / "SHA256SUMS").write_text(
            manifest, encoding="ascii", newline="\n"
        )
        print(f"Matched two clean builds from {commit}\n{manifest}", end="")


if __name__ == "__main__":
    main()
