"""Read-only traversal of ordinary, verified local directories."""

import ctypes
import os
import re
import stat
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path

from portsweep.paths import ordinary_windows_path

LOCAL_LINUX_TYPES = {
    b"overlay",
    b"tmpfs",
    b"ramfs",
    b"ext2",
    b"ext3",
    b"ext4",
    b"btrfs",
    b"xfs",
    b"zfs",
    b"f2fs",
    b"vfat",
    b"exfat",
    b"ntfs3",
}
MOUNT_LIMIT = 512 * 1024
PATH_COMPONENT_LIMIT = 48


class UnsafePath(OSError):
    """Local path safety could not be established."""


def _linux_mounts():
    with Path("/proc/self/mountinfo").open("rb") as source:
        raw = source.read(MOUNT_LIMIT + 1)
    if len(raw) > MOUNT_LIMIT:
        raise UnsafePath("mount table exceeds the safety limit")
    mounts = {}
    for line in raw.splitlines():
        left, split, right = line.partition(b" - ")
        if not split or len(left.split()) < 5 or not right.split():
            raise UnsafePath("malformed mount table")
        point = re.sub(
            rb"\\([0-7]{3})", lambda match: bytes([int(match[1], 8)]), left.split()[4]
        )
        path = Path(os.fsdecode(point))
        kind = right.split()[0]
        if path in mounts and mounts[path] != kind:
            kind = b"ambiguous"
        mounts[path] = kind
    return mounts


def _windows_fixed_drive(anchor):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    kernel.GetDriveTypeW.restype = ctypes.c_uint
    kernel.QueryDosDeviceW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_uint,
    ]
    kernel.QueryDosDeviceW.restype = ctypes.c_uint
    target = ctypes.create_unicode_buffer(512)
    return (
        kernel.GetDriveTypeW(anchor) == 3
        and kernel.QueryDosDeviceW(anchor[:2], target, len(target))
        and re.fullmatch(r"\\Device\\HarddiskVolume\d+", target.value, re.I) is not None
    )


@contextmanager
def _windows_directory(path):
    from ctypes import wintypes as win

    class TagInfo(ctypes.Structure):
        _fields_ = [("attributes", win.DWORD), ("tag", win.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [
        win.LPCWSTR,
        win.DWORD,
        win.DWORD,
        ctypes.c_void_p,
        win.DWORD,
        win.DWORD,
        win.HANDLE,
    ]
    kernel.CreateFileW.restype = win.HANDLE
    kernel.GetFileInformationByHandleEx.argtypes = [
        win.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        win.DWORD,
    ]
    kernel.GetFileInformationByHandleEx.restype = win.BOOL
    kernel.CloseHandle.argtypes = [win.HANDLE]
    kernel.CloseHandle.restype = win.BOOL
    # Open the directory itself and keep it from being replaced during the walk.
    handle = kernel.CreateFileW(str(path), 0x80, 1, None, 3, 0x02200000, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = TagInfo()
        if not kernel.GetFileInformationByHandleEx(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if (
            not info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY
            or info.attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise UnsafePath("linked or non-directory component")
        yield
    finally:
        kernel.CloseHandle(handle)


def ordinary_entry(info: os.stat_result) -> bool:
    return not stat.S_ISLNK(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


class LocalFilesystem:
    def __init__(self):
        self.mounts = _linux_mounts() if sys.platform.startswith("linux") else {}
        self.drives: dict[str, bool] = {}

    def verify(self, path: Path):
        if (
            not path.is_absolute()
            or ".." in path.parts
            or len(path.parts) > PATH_COMPONENT_LIMIT
            or any(ord(character) < 32 for character in str(path))
        ):
            raise UnsafePath("not a bounded, absolute local path")
        if sys.platform == "win32":
            if not ordinary_windows_path(path) or not re.fullmatch(
                r"[A-Za-z]:\\", path.anchor
            ):
                raise UnsafePath("network or device path")
            if path.anchor not in self.drives:
                self.drives[path.anchor] = bool(_windows_fixed_drive(path.anchor))
            if self.drives[path.anchor]:
                return
        elif sys.platform.startswith("linux") and path.anchor == "/":
            for parent in (path, *path.parents):
                if parent in self.mounts:
                    if self.mounts[parent] in LOCAL_LINUX_TYPES:
                        return
                    break
        raise UnsafePath("local filesystem could not be verified")

    @contextmanager
    def directory(self, path: Path):
        """Pin each component without following links. Yield a POSIX dir fd or None."""
        self.verify(path)
        chain = (*reversed(path.parents), path)
        # Validate all mount boundaries before touching any of the directories.
        for item in chain:
            self.verify(item)
        with ExitStack() as stack:
            descriptor = None
            for item in chain:
                if sys.platform == "win32":
                    stack.enter_context(_windows_directory(item))
                else:
                    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                    descriptor = os.open(
                        str(item) if descriptor is None else item.name,
                        flags,
                        dir_fd=descriptor,
                    )
                    stack.callback(os.close, descriptor)
            yield descriptor

    def entry(self, path: Path) -> os.stat_result:
        with self.directory(path.parent) as descriptor:
            self.verify(path)
            return os.stat(
                str(path) if descriptor is None else path.name,
                dir_fd=descriptor,
                follow_symlinks=False,
            )
