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
def _windows_handle(path, *, directory, metadata_only=False):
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
    # Open the object itself without sharing deletion or replacement.
    access = 0x80 if directory or metadata_only else 0x80000000
    flags = 0x02200000 if directory else 0x00200000
    handle = kernel.CreateFileW(str(path), access, 1, None, 3, flags, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = TagInfo()
        if not kernel.GetFileInformationByHandleEx(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if (
            bool(info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY) != directory
            or info.attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise UnsafePath("linked or unexpected path component")
        yield kernel, handle
    finally:
        kernel.CloseHandle(handle)


@contextmanager
def _windows_directory(path):
    with _windows_handle(path, directory=True):
        yield


def _read_windows_file(path, limit):
    from ctypes import wintypes as win

    class StandardInfo(ctypes.Structure):
        _fields_ = [
            ("allocated", ctypes.c_longlong),
            ("size", ctypes.c_longlong),
            ("links", win.DWORD),
            ("delete_pending", ctypes.c_ubyte),
            ("directory", ctypes.c_ubyte),
        ]

    with _windows_handle(path, directory=False) as (kernel, handle):
        kernel.GetFileType.argtypes = [win.HANDLE]
        kernel.GetFileType.restype = win.DWORD
        if kernel.GetFileType(handle) != 1:
            raise UnsafePath("not a local disk file")
        info = StandardInfo()
        if not kernel.GetFileInformationByHandleEx(
            handle, 1, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if info.links != 1 or info.delete_pending or not 0 <= info.size <= limit:
            raise UnsafePath("linked, unstable, or oversized file")
        kernel.ReadFile.argtypes = [
            win.HANDLE,
            ctypes.c_void_p,
            win.DWORD,
            ctypes.POINTER(win.DWORD),
            ctypes.c_void_p,
        ]
        kernel.ReadFile.restype = win.BOOL
        buffer = ctypes.create_string_buffer(limit + 1)
        read = win.DWORD()
        if not kernel.ReadFile(handle, buffer, limit + 1, ctypes.byref(read), None):
            raise ctypes.WinError(ctypes.get_last_error())
        if read.value != info.size:
            raise UnsafePath("file changed during the read")
        return buffer.raw[: read.value]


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

    def read_regular(self, path: Path, limit: int) -> bytes:
        """Read at most the supplied byte limit from a pinned ordinary file."""
        with self.directory(path.parent) as directory:
            self.verify(path)
            if directory is None:
                return _read_windows_file(path, limit)
            before = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if (
                not stat.S_ISREG(before.st_mode)
                or before.st_nlink != 1
                or before.st_size > limit
            ):
                raise UnsafePath("file type or size exceeds the read policy")
            fd = os.open(
                path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory
            )
            with os.fdopen(fd, "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(opened.st_mode)
                    or opened.st_nlink != 1
                    or not os.path.samestat(before, opened)
                ):
                    raise UnsafePath("file changed before opening")
                data = stream.read(limit + 1)
                after = os.fstat(stream.fileno())
            if (
                len(data) > limit
                or len(data) != opened.st_size
                or after.st_nlink != 1
                or (opened.st_mtime_ns, opened.st_ctime_ns)
                != (after.st_mtime_ns, after.st_ctime_ns)
            ):
                raise UnsafePath("file changed or exceeded the read budget")
            return data
