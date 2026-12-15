"""Metadata-only observation of Docker Desktop's documented default WSL disk."""

import ctypes
import os
import stat
import sys
from pathlib import Path

from portsweep.local_fs import (
    LocalFilesystem,
    UnsafePath,
    _windows_handle,
    ordinary_entry,
)
from portsweep.resources import _windows_capacity, bounded, byte_count

DEFAULT_DISK = Path("AppData/Local/Docker/wsl/disk/docker_data.vhdx")


def _allocation(path, original):
    from ctypes import wintypes

    class StandardInfo(ctypes.Structure):
        _fields_ = [
            ("allocated", ctypes.c_longlong),
            ("size", ctypes.c_longlong),
            ("links", wintypes.DWORD),
            ("delete_pending", ctypes.c_ubyte),
            ("directory", ctypes.c_ubyte),
        ]

    with _windows_handle(path, directory=False, metadata_only=True) as (kernel, handle):
        if not os.path.samestat(original, path.stat(follow_symlinks=False)):
            raise UnsafePath("Disk identity changed")
        info = StandardInfo()
        if not kernel.GetFileInformationByHandleEx(
            handle, 1, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise OSError("Allocation information unavailable")
        if info.links != 1 or info.delete_pending or info.directory:
            raise UnsafePath("Linked or unstable disk file")
        return byte_count(info.size), byte_count(info.allocated)


def _observe(budget):
    try:
        path = Path.home() / DEFAULT_DISK
        fs = LocalFilesystem()
        with fs.directory(path.parent):
            fs.verify(path)
            original = path.stat(follow_symlinks=False)
            if (
                not ordinary_entry(original)
                or not stat.S_ISREG(original.st_mode)
                or original.st_nlink != 1
            ):
                raise UnsafePath("Linked or unsupported disk file")
            length = byte_count(original.st_size)
            allocated = None
            if budget.active():
                try:
                    length, allocated = _allocation(path, original)
                except UnsafePath:
                    raise
                except OSError:
                    pass
            if not budget.active():
                return {"status": "unavailable", "reason": "observation_timed_out"}
            try:
                capacity = _windows_capacity(path.parent)
            except OSError:
                capacity = None
            current = path.stat(follow_symlinks=False)
            if (
                not ordinary_entry(current)
                or not stat.S_ISREG(current.st_mode)
                or (original.st_dev, original.st_ino, original.st_size)
                != (current.st_dev, current.st_ino, length)
            ):
                return {
                    "status": "unavailable",
                    "reason": "disk_changed_during_observation",
                }
            return {
                "status": "available"
                if allocated is not None
                and capacity
                and capacity["used_bytes"] is not None
                else "partial",
                "source": "docker_desktop_default_wsl_path",
                "active_disk_confidence": "unknown",
                "logical_file_bytes": length,
                "reported_allocated_bytes": allocated,
                "host_filesystem": capacity,
            }
    except FileNotFoundError:
        return {"status": "unavailable", "reason": "default_disk_not_observed"}
    except (OSError, RuntimeError, ValueError):
        return {"status": "unavailable", "reason": "disk_path_or_metadata_unavailable"}


def virtual_disk(*, budget=None):
    if sys.platform != "win32":
        return {"status": "unsupported", "reason": "windows_desktop_only"}
    result = _observe(budget) if budget is not None else bounded(_observe, 2.0)
    return result or {
        "status": "unavailable",
        "reason": "observation_timed_out",
    }
