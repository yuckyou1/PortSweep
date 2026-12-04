"""Normalize timestamps and ownership in a locally built PortSweep source archive."""

import argparse
import gzip
import os
import subprocess
import tarfile
import tempfile
import tomllib
from pathlib import Path, PurePosixPath


def normalize(archive: Path, epoch: int) -> None:
    root = archive.name.removesuffix(".tar.gz")
    if (
        not archive.name.startswith("portsweep-")
        or not archive.name.endswith(".tar.gz")
        or archive.is_symlink()
        or not archive.is_file()
    ):
        raise ValueError("choose a locally built PortSweep source archive")
    with tempfile.TemporaryDirectory(dir=archive.parent) as temp:
        staged = Path(temp) / archive.name
        with (
            tarfile.open(archive, "r:gz") as source,
            staged.open("wb") as raw,
            gzip.GzipFile(
                filename="", fileobj=raw, mode="wb", mtime=epoch
            ) as compressed,
            tarfile.open(mode="w", fileobj=compressed) as destination,
        ):
            members = source.getmembers()
            if len({member.name for member in members}) != len(members):
                raise ValueError("duplicate source archive members")
            for member in sorted(members, key=lambda entry: entry.name):
                parts = PurePosixPath(member.name).parts
                if (
                    not parts
                    or parts[0] != root
                    or ".." in parts
                    or "\\" in member.name
                    or not (member.isdir() or member.isfile())
                ):
                    raise ValueError("unexpected source archive member")
                clean = tarfile.TarInfo(member.name)
                clean.type = tarfile.DIRTYPE if member.isdir() else tarfile.REGTYPE
                clean.mode = 0o755 if member.isdir() else 0o644
                clean.size = member.size
                clean.mtime = epoch
                if member.isfile():
                    with source.extractfile(member) as content:
                        destination.addfile(clean, content)
                else:
                    destination.addfile(clean)
        os.replace(staged, archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path)
    parser.add_argument("--epoch", type=int)
    args = parser.parse_args()
    epoch = args.epoch
    if epoch is None:
        value = os.environ.get("SOURCE_DATE_EPOCH")
        epoch = (
            int(value)
            if value is not None
            else int(
                subprocess.check_output(
                    ["git", "show", "-s", "--format=%ct", "HEAD"], text=True
                )
            )
        )
    archive = args.archive
    if archive is None:
        with Path("pyproject.toml").open("rb") as metadata:
            version = tomllib.load(metadata)["project"]["version"]
        archive = Path("dist") / f"portsweep-{version}.tar.gz"
    normalize(archive, epoch)
