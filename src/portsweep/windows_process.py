"""Process-handle termination and defensive Win32 checks."""

import ctypes as ct
import math
from contextlib import contextmanager
from ctypes import wintypes as w
from pathlib import Path

import psutil

from portsweep.management import ActionError, AlreadyExited

PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
TOKEN_QUERY = 0x0008
TOKEN_USER = 1
TOKEN_GROUPS = 2
TOKEN_SESSION_ID = 12
SERVICE_SID = 12
INTERACTIVE_SID = 11
PROCESS_PROTECTION_LEVEL_INFO = 7
PROTECTION_LEVEL_NONE = 0xFFFFFFFE
ERROR_INSUFFICIENT_BUFFER = 122
ERROR_MORE_DATA = 234
ERROR_INVALID_PARAMETER = 87
WAIT_TIMEOUT = 258
WAIT_OBJECT_0 = 0
TH32CS_SNAPPROCESS = 0x00000002
ERROR_NO_MORE_FILES = 18


class ProcessEntry(ct.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("usage", w.DWORD),
        ("pid", w.DWORD),
        ("heap", ct.c_size_t),
        ("module", w.DWORD),
        ("threads", w.DWORD),
        ("parent", w.DWORD),
        ("priority", w.LONG),
        ("flags", w.DWORD),
        ("name", w.WCHAR * 260),
    ]


class SidAndAttributes(ct.Structure):
    _fields_ = [("sid", ct.c_void_p), ("attributes", w.DWORD)]


class TokenGroups(ct.Structure):
    _fields_ = [("count", w.DWORD), ("groups", SidAndAttributes * 1)]


class ServiceStatus(ct.Structure):
    _fields_ = [
        (key, w.DWORD)
        for key in (
            "service_type",
            "state",
            "controls",
            "win32_exit",
            "service_exit",
            "checkpoint",
            "wait_hint",
            "pid",
            "flags",
        )
    ]


class ServiceEntry(ct.Structure):
    _fields_ = [
        ("name", w.LPWSTR),
        ("display_name", w.LPWSTR),
        ("status", ServiceStatus),
    ]


def _api(dll, name, restype, *args):
    function = getattr(dll, name)
    function.restype = restype
    function.argtypes = args
    return function


def _check(result):
    if not result:
        raise ct.WinError(ct.get_last_error())
    return result


def parent_pids(pids, active):
    """Read parent PID hints for one read-only inventory sample."""
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    create = _api(kernel, "CreateToolhelp32Snapshot", w.HANDLE, w.DWORD, w.DWORD)
    close = _api(kernel, "CloseHandle", w.BOOL, w.HANDLE)
    entry_ptr = ct.POINTER(ProcessEntry)
    first = _api(kernel, "Process32FirstW", w.BOOL, w.HANDLE, entry_ptr)
    advance = _api(kernel, "Process32NextW", w.BOOL, w.HANDLE, entry_ptr)
    handle = create(TH32CS_SNAPPROCESS, 0)
    if handle == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        result = {}
        entry = ProcessEntry()
        entry.size = ct.sizeof(entry)
        step = first
        while active():
            if not step(handle, ct.byref(entry)):
                error = ct.get_last_error()
                if error != ERROR_NO_MORE_FILES:
                    raise ct.WinError(error)
                break
            if entry.pid in pids:
                result[entry.pid] = entry.parent
            if len(result) == len(pids):
                break
            step = advance
        return result
    finally:
        close(handle)


class WindowsAPI:
    def __init__(self):
        kernel = ct.WinDLL("kernel32", use_last_error=True)
        advapi = ct.WinDLL("advapi32", use_last_error=True)
        dword_ptr = ct.POINTER(w.DWORD)
        self.open = _api(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
        self.current = _api(kernel, "GetCurrentProcess", w.HANDLE)
        self.close = _api(kernel, "CloseHandle", w.BOOL, w.HANDLE)
        self.wait = _api(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
        self.terminate = _api(kernel, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
        self.critical = _api(
            kernel, "IsProcessCritical", w.BOOL, w.HANDLE, ct.POINTER(w.BOOL)
        )
        self.protection = _api(
            kernel,
            "GetProcessInformation",
            w.BOOL,
            w.HANDLE,
            ct.c_int,
            ct.c_void_p,
            w.DWORD,
        )
        self.windows_dir = _api(
            kernel, "GetSystemWindowsDirectoryW", w.UINT, w.LPWSTR, w.UINT
        )
        self.open_token = _api(
            advapi, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, ct.POINTER(w.HANDLE)
        )
        self.token_info = _api(
            advapi,
            "GetTokenInformation",
            w.BOOL,
            w.HANDLE,
            ct.c_int,
            ct.c_void_p,
            w.DWORD,
            dword_ptr,
        )
        self.equal_sid = _api(advapi, "EqualSid", w.BOOL, ct.c_void_p, ct.c_void_p)
        self.well_known_sid = _api(
            advapi, "IsWellKnownSid", w.BOOL, ct.c_void_p, ct.c_int
        )
        self.scm_open = _api(
            advapi, "OpenSCManagerW", w.HANDLE, w.LPCWSTR, w.LPCWSTR, w.DWORD
        )
        self.scm_close = _api(advapi, "CloseServiceHandle", w.BOOL, w.HANDLE)
        self.scm_enum = _api(
            advapi,
            "EnumServicesStatusExW",
            w.BOOL,
            w.HANDLE,
            ct.c_int,
            w.DWORD,
            w.DWORD,
            ct.c_void_p,
            w.DWORD,
            dword_ptr,
            dword_ptr,
            dword_ptr,
            w.LPCWSTR,
        )

    @contextmanager
    def token(self, process):
        handle = w.HANDLE()
        _check(self.open_token(process, TOKEN_QUERY, ct.byref(handle)))
        try:
            yield handle
        finally:
            self.close(handle)

    def token_buffer(self, token, field):
        size = w.DWORD()
        if not self.token_info(token, field, None, 0, ct.byref(size)):
            if ct.get_last_error() != ERROR_INSUFFICIENT_BUFFER:
                _check(False)
        if not size.value:
            raise ActionError("Windows process token metadata is unavailable.")
        buffer = ct.create_string_buffer(size.value)
        _check(self.token_info(token, field, buffer, len(buffer), ct.byref(size)))
        return buffer

    def verify_owner(self, process):
        with self.token(process) as target, self.token(self.current()) as caller:
            target_user = self.token_buffer(target, TOKEN_USER)
            caller_user = self.token_buffer(caller, TOKEN_USER)
            if not self.equal_sid(
                SidAndAttributes.from_buffer(target_user).sid,
                SidAndAttributes.from_buffer(caller_user).sid,
            ):
                raise ActionError(
                    "Windows process ownership differs from the calling user."
                )
            target_session = w.DWORD.from_buffer(
                self.token_buffer(target, TOKEN_SESSION_ID)
            ).value
            caller_session = w.DWORD.from_buffer(
                self.token_buffer(caller, TOKEN_SESSION_ID)
            ).value
            if not target_session or target_session != caller_session:
                raise ActionError(
                    "The process is outside the caller's interactive Windows session."
                )
            groups = self.token_buffer(target, TOKEN_GROUPS)
            count = w.DWORD.from_buffer(groups).value
            interactive = False
            for group in (SidAndAttributes * count).from_buffer(
                groups, TokenGroups.groups.offset
            ):
                if self.well_known_sid(group.sid, SERVICE_SID):
                    raise ActionError("The process has a Windows service logon token.")
                interactive |= bool(self.well_known_sid(group.sid, INTERACTIVE_SID))
            if not interactive:
                raise ActionError(
                    "The process does not have an interactive Windows logon token."
                )

    def service_pid(self, pid):
        manager = _check(
            self.scm_open(None, None, 0x0004)
        )  # SC_MANAGER_ENUMERATE_SERVICE
        try:
            buffer = ct.create_string_buffer(256 * 1024)
            needed, count, resume = w.DWORD(), w.DWORD(), w.DWORD()
            while True:
                previous = resume.value
                # SC_ENUM_PROCESS_INFO, SERVICE_WIN32, SERVICE_ACTIVE
                finished = self.scm_enum(
                    manager,
                    0,
                    0x30,
                    1,
                    buffer,
                    len(buffer),
                    ct.byref(needed),
                    ct.byref(count),
                    ct.byref(resume),
                    None,
                )
                if not finished and ct.get_last_error() != ERROR_MORE_DATA:
                    _check(False)
                if any(
                    entry.status.pid == pid
                    for entry in (ServiceEntry * count.value).from_buffer(buffer)
                ):
                    return True
                if finished:
                    return False
                if previous == resume.value:
                    raise ActionError(
                        "Windows service ownership enumeration did not complete."
                    )
        finally:
            self.scm_close(manager)


class WindowsProcess:
    def __init__(self, api, handle, target):
        self.api = api
        self.handle = handle
        self.target = target

    def wait(self, seconds):
        status = self.api.wait(self.handle, math.ceil(seconds * 1000))
        if status == WAIT_OBJECT_0:
            return True
        if status == WAIT_TIMEOUT:
            return False
        _check(False)

    def _require_alive(self):
        if self.wait(0):
            raise AlreadyExited("The selected process already exited. No action taken.")

    def verify(self):
        self._require_alive()
        if psutil.Process(self.target.pid).create_time() != self.target.created:
            raise ActionError("Process identity changed. No action taken.")
        critical, protection = w.BOOL(), w.DWORD()
        _check(self.api.critical(self.handle, ct.byref(critical)))
        _check(
            self.api.protection(
                self.handle,
                PROCESS_PROTECTION_LEVEL_INFO,
                ct.byref(protection),
                ct.sizeof(protection),
            )
        )
        if critical.value or protection.value != PROTECTION_LEVEL_NONE:
            raise ActionError("Windows marks the process as critical or protected.")
        windows = ct.create_unicode_buffer(32768)
        size = _check(self.api.windows_dir(windows, len(windows)))
        if size >= len(windows):
            raise ActionError("The Windows system directory could not be verified.")
        executable = Path(self.target.executable).resolve(strict=True)
        if executable.is_relative_to(Path(windows.value).resolve(strict=True)):
            raise ActionError("The executable is in the Windows system directory.")
        self.api.verify_owner(self.handle)
        if self.api.service_pid(self.target.pid):
            raise ActionError("The process hosts an active Windows service.")
        self._require_alive()

    def terminate(self, force):
        # Windows uses TerminateProcess in both modes. Keep the same handle.
        self._require_alive()
        if not self.api.terminate(self.handle, 1):
            error = ct.get_last_error()
            self._require_alive()
            raise ct.WinError(error)


@contextmanager
def open_process(target):
    api = WindowsAPI()
    handle = api.open(
        PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE | SYNCHRONIZE,
        False,
        target.pid,
    )
    if not handle and ct.get_last_error() == ERROR_INVALID_PARAMETER:
        raise ProcessLookupError(target.pid)
    _check(handle)
    try:
        yield WindowsProcess(api, handle, target)
    finally:
        api.close(handle)
