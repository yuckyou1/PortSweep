"""Conservative Linux process management using a pinned pidfd."""

import math
import os
import select
import signal
from contextlib import contextmanager
from pathlib import Path

import psutil

from portsweep.management import ActionError, AlreadyExited


class LinuxProcess:
    def __init__(self, fd, target):
        self.fd = fd
        self.target = target

    def wait(self, seconds):
        poll = select.poll()
        poll.register(self.fd, select.POLLIN)
        events = poll.poll(math.ceil(seconds * 1000))
        if any(status & (select.POLLERR | select.POLLNVAL) for _, status in events):
            raise ActionError("The Linux pidfd wait could not verify process exit.")
        return bool(events)

    def _require_alive(self):
        if self.wait(0):
            raise AlreadyExited("The selected process already exited. No action taken.")

    def verify(self):
        self._require_alive()
        pid = self.target.pid
        process = psutil.Process(pid)
        if process.create_time() != self.target.created:
            raise ActionError("Process identity changed. No action taken.")
        uid = os.getuid()
        if not uid or uid != os.geteuid() or tuple(process.uids()) != (uid, uid, uid):
            raise ActionError(
                "Linux requires a non-root same-user process with matching real, effective, and saved IDs."
            )
        executable = Path(self.target.executable).resolve(strict=True)
        if any(
            executable.is_relative_to(directory)
            for directory in (
                "/usr/lib/systemd",
                "/lib/systemd",
                "/usr/libexec/systemd",
            )
        ):
            raise ActionError("The executable is in a Linux system manager directory.")
        peer = Path(psutil.PROCFS_PATH) / str(pid)
        own = Path(psutil.PROCFS_PATH) / "self"
        if any(
            os.readlink(peer / "ns" / kind) != os.readlink(own / "ns" / kind)
            for kind in ("pid", "user", "net", "mnt")
        ):
            raise ActionError("The target uses a different Linux namespace.")
        groups = [
            (line.rsplit(":", 1)[-1]).split("/")
            for line in (peer / "cgroup").read_text().splitlines()
        ]
        user_slice = f"user-{uid}.slice"
        user_manager = f"user@{uid}.service"
        if not any(user_slice in group for group in groups) or any(
            (part.endswith(".service") and part != user_manager)
            or part.startswith(("docker-", "containerd-", "kubepods", "libpod-", "lxc"))
            for group in groups
            for part in group
        ):
            raise ActionError(
                "The target lacks a verified Linux user scope or belongs to managed infrastructure."
            )
        current_image = process.exe()
        if not current_image or Path(current_image).resolve(strict=True) != executable:
            raise ActionError("The executable changed. Review and authorize again.")
        self._require_alive()

    def terminate(self, force):
        self._require_alive()
        signal.pidfd_send_signal(self.fd, signal.SIGKILL if force else signal.SIGTERM)


@contextmanager
def open_process(target):
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        raise ActionError(
            "Stable Linux process handles are unavailable. Action blocked."
        )
    fd = os.pidfd_open(target.pid)
    try:
        yield LinuxProcess(fd, target)
    finally:
        os.close(fd)
