"""Read native identity and observation context for passive snapshots."""

import os
import sys
from functools import cache
from pathlib import Path
from uuid import UUID


@cache
def _windows_api():
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (
        ctypes.POINTER(wintypes.FILETIME),
    ) * 4
    kernel.GetProcessTimes.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    return kernel


def _windows_start(pid):
    import ctypes
    from ctypes import wintypes

    kernel = _windows_api()
    process = kernel.OpenProcess(
        0x1000, False, pid
    )  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        stamps = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(
            process, *(ctypes.byref(item) for item in stamps)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        created, exited, *_ = stamps
        if exited.dwHighDateTime or exited.dwLowDateTime:
            raise ProcessLookupError(pid)
        return (created.dwHighDateTime << 32) | created.dwLowDateTime
    finally:
        kernel.CloseHandle(process)


def process_start(pid):
    """Return native FILETIME units or Linux ticks since boot, where supported."""
    if sys.platform == "win32":
        return _windows_start(pid)
    if sys.platform.startswith("linux"):
        with Path(f"/proc/{pid}/stat").open("rb") as stream:
            # The command can contain spaces, newlines and parentheses.
            fields = stream.read(8192).rpartition(b") ")[2].split()
        if len(fields) <= 19:
            raise OSError("Process start ticks are unavailable")
        return int(fields[19])
    return None


def _windows_boot():
    import ctypes
    from ctypes import wintypes

    query = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    query.argtypes = (wintypes.ULONG, wintypes.LPVOID, wintypes.ULONG, wintypes.LPVOID)
    query.restype = wintypes.LONG
    # SystemBootEnvironmentInformation starts with a GUID. Feature-detect the
    # OS interface and leave identity continuity unknown if it is unavailable.
    data = ctypes.create_string_buffer(64)
    returned = wintypes.ULONG()
    if query(90, data, len(data), ctypes.byref(returned)) == 0 and returned.value >= 16:
        return str(UUID(bytes_le=data.raw[:16])) if any(data.raw[:16]) else None
    return None


def _linux_namespace(name):
    info = os.stat(f"/proc/self/ns/{name}")
    return f"{info.st_dev}:{info.st_ino}"


def _optional(reader, *args):
    try:
        return reader(*args)
    except (AttributeError, OSError, ValueError):
        return None


def observation_context():
    """Collect local-only boot, namespace and privilege-tier comparison signals."""
    if sys.platform == "win32":
        import ctypes

        tier = _optional(lambda: int(ctypes.windll.shell32.IsUserAnAdmin()))
        return _optional(_windows_boot), None, None, tier
    if sys.platform.startswith("linux"):
        return (
            _optional(
                lambda: str(
                    UUID(Path("/proc/sys/kernel/random/boot_id").read_text().strip())
                )
            ),
            _optional(_linux_namespace, "net"),
            _optional(_linux_namespace, "pid"),
            os.geteuid(),
        )
    return None, None, None, None
