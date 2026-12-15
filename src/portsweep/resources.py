"""Bounded read-only host, filesystem and process observations."""

import math
import os
import sys
from collections import Counter
from dataclasses import dataclass, replace
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic, time

import psutil

from portsweep.inventory import ProcessInfo, _native_field
from portsweep.local_fs import LocalFilesystem, UnsafePath

CPU_INTERVAL = 0.2
PROCESS_SECONDS = 6.0
MAX_PROCESSES = 512
MAX_PRIVATE = 24
READ_ERRORS = (psutil.Error, OSError, RuntimeError, NotImplementedError, ValueError)


@dataclass(frozen=True, slots=True)
class Section:
    status: str
    data: dict
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Budget:
    deadline: float
    stop: Event

    def active(self):
        return not self.stop.is_set() and monotonic() < self.deadline

    def wait(self, duration):
        available = self.deadline - monotonic()
        return available > duration and not self.stop.wait(duration) and self.active()


def bounded(call, seconds):
    """Limit caller wait even if a read-only platform call blocks in a worker."""
    budget = Budget(monotonic() + seconds, Event())
    result = SimpleQueue()

    def worker():
        try:
            result.put((call(budget), None))
        except Exception as error:
            result.put((None, error))

    Thread(target=worker, name="portsweep-resource", daemon=True).start()
    try:
        value, error = result.get(timeout=seconds + 0.1)
        if error is not None:
            raise error
        return value
    except Empty:
        return None
    finally:
        budget.stop.set()


def byte_count(value):
    return value if type(value) is int and 0 <= value < 2**64 else None


def _seconds(value):
    if type(value) in (int, float) and 0 <= value < 10**15:
        return float(value)
    return None


def _safe(read):
    try:
        return read()
    except READ_ERRORS:
        return None


def _capacity(total, available):
    total, available = byte_count(total), byte_count(available)
    if total is None or available is None or available > total:
        return {
            "total_bytes": total,
            "available_bytes": None,
            "used_bytes": None,
            "used_percent": None,
        }
    used = total - available
    return {
        "total_bytes": total,
        "available_bytes": available,
        "used_bytes": used,
        "used_percent": round(100 * used / total, 2) if total else None,
    }


def host_memory(_budget):
    memory = _safe(psutil.virtual_memory)
    swap = _safe(psutil.swap_memory)
    physical = _capacity(
        getattr(memory, "total", None), getattr(memory, "available", None)
    )
    paging = _capacity(getattr(swap, "total", None), getattr(swap, "free", None))
    paging["kind"] = "page_file_estimate" if sys.platform == "win32" else "swap"
    notes = (
        () if physical["used_bytes"] is not None else ("physical_memory_unavailable",)
    )
    if paging["used_bytes"] is None:
        notes += ("swap_or_page_file_unavailable",)
    status = (
        "available"
        if not notes
        else "partial"
        if any(item["used_bytes"] is not None for item in (physical, paging))
        else "unavailable"
    )
    return Section(status, {"physical": physical, "paging": paging}, notes)


def host_cpu_percent(first, last, platform_name):
    if first is None or last is None or first._fields != last._fields:
        return None
    excluded = (
        {"interrupt", "dpc"} if platform_name == "win32" else {"guest", "guest_nice"}
    )
    deltas = {}
    for key in first._fields:
        if key in excluded:
            continue
        before = _seconds(getattr(first, key))
        after = _seconds(getattr(last, key))
        if before is None or after is None or after < before:
            return None
        deltas[key] = after - before
    total = sum(deltas.values())
    if not total or "idle" not in deltas:
        return None
    return round(100 * (total - deltas["idle"] - deltas.get("iowait", 0)) / total, 2)


def host_cpu(budget):
    logical = byte_count(_safe(lambda: psutil.cpu_count(logical=True))) or None
    physical = byte_count(_safe(lambda: psutil.cpu_count(logical=False))) or None
    first = _safe(psutil.cpu_times)
    started = monotonic()
    sampled = first is not None and budget.wait(CPU_INTERVAL)
    last = _safe(psutil.cpu_times) if sampled else None
    elapsed = monotonic() - started if last is not None else None
    usage = host_cpu_percent(first, last, sys.platform)
    notes = () if usage is not None else ("host_cpu_sample_unavailable_or_reset",)
    if physical is None:
        notes += ("physical_cpu_count_unavailable",)
    if logical is None:
        notes += ("logical_cpu_count_unavailable",)
    status = (
        "available"
        if not notes
        else "partial"
        if any(item is not None for item in (usage, logical, physical))
        else "unavailable"
    )
    return Section(
        status,
        {
            "logical_count": logical,
            "physical_count": physical,
            "used_percent": usage,
            "sample_seconds": round(elapsed, 4) if elapsed is not None else None,
        },
        notes,
    )


def _windows_volume_id(path):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetVolumeNameForVolumeMountPointW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
    )
    kernel.GetVolumeNameForVolumeMountPointW.restype = wintypes.BOOL
    volume = ctypes.create_unicode_buffer(128)
    if not kernel.GetVolumeNameForVolumeMountPointW(path.anchor, volume, len(volume)):
        raise OSError("Volume identity unavailable")
    return volume.value.casefold()


def _windows_capacity(path):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    size = ctypes.c_ulonglong
    kernel.GetDiskFreeSpaceExW.argtypes = (
        wintypes.LPCWSTR,
        ctypes.POINTER(size),
        ctypes.POINTER(size),
        ctypes.POINTER(size),
    )
    kernel.GetDiskFreeSpaceExW.restype = wintypes.BOOL
    available, capacity = size(), size()
    if not kernel.GetDiskFreeSpaceExW(
        str(path), ctypes.byref(available), ctypes.byref(capacity), None
    ):
        raise OSError("Volume capacity unavailable")
    return _capacity(capacity.value, available.value)


def _posix_capacity(descriptor):
    capacity = os.fstatvfs(descriptor)
    unit = capacity.f_frsize or capacity.f_bsize
    total = byte_count(capacity.f_blocks * unit)
    free = byte_count(capacity.f_bfree * unit)
    available = byte_count(capacity.f_bavail * unit)
    if None in (total, free, available) or not 0 <= available <= free <= total:
        raise OSError("Invalid filesystem counters")
    used = total - free
    usable = used + available
    return {
        "total_bytes": total,
        "available_bytes": available,
        "used_bytes": used,
        "used_percent": round(100 * used / usable, 2) if usable else None,
    }


@dataclass(frozen=True, slots=True)
class Volume:
    identity: str
    label: str
    data: dict


def filesystem_metrics(paths, budget):
    if sys.platform not in ("win32", "linux"):
        return Section(
            "unsupported",
            {"volumes": [], "unavailable": []},
            ("local_filesystem_verifier_unavailable",),
        )
    fs = _safe(LocalFilesystem)
    if fs is None:
        return Section(
            "unavailable",
            {"volumes": [], "unavailable": []},
            ("mount_policy_unavailable",),
        )
    results, unavailable, seen = [], [], set()
    for number, supplied in enumerate(paths, 1):
        if not budget.active():
            unavailable.append(
                {"request": number, "reason": "filesystem_budget_exhausted"}
            )
            continue
        try:
            path = supplied.absolute()
            with fs.directory(path) as descriptor:
                if descriptor is None:
                    identity = _windows_volume_id(path)
                    if identity in seen:
                        continue
                    metrics = _windows_capacity(path)
                else:
                    identity = os.fstat(descriptor).st_dev
                    if identity in seen:
                        continue
                    metrics = _posix_capacity(descriptor)
            if metrics["used_bytes"] is None:
                raise OSError("Invalid filesystem counters")
        except UnsafePath:
            unavailable.append({"request": number, "reason": "path_not_verified_local"})
            continue
        except READ_ERRORS:
            unavailable.append({"request": number, "reason": "capacity_unavailable"})
            continue
        seen.add(identity)
        results.append(
            Volume(
                f"volume-{number}",
                path.anchor if descriptor is None else str(path),
                metrics,
            )
        )
    status = "unavailable" if not results else "partial" if unavailable else "available"
    return Section(status, {"volumes": results, "unavailable": unavailable})


@dataclass(frozen=True, slots=True)
class ProcessSample:
    info: ProcessInfo
    parent: int | None
    first_cpu: float | None
    first_at: float | None
    private: int | None = None
    unique: int | None = None
    cpu_percent: float | None = None
    cpu_seconds: float | None = None
    cpu_interval: float | None = None
    cpu_status: str | None = None

    @property
    def identity(self):
        return self.info.pid, self.info.created


@dataclass(frozen=True, slots=True)
class ProcessCapture:
    rows: tuple[ProcessSample, ...]
    counts: dict


def _cpu_total(proc):
    values = _safe(proc.cpu_times)
    user = _seconds(getattr(values, "user", None))
    kernel = _seconds(getattr(values, "system", None))
    return user + kernel if user is not None and kernel is not None else None


def _first_process(
    pid,
    observed,
    *,
    memory,
    cpu,
    ancestry,
    parent_snapshot,
    executable,
    private,
    needle,
    counts,
):
    proc = psutil.Process(pid)
    with proc.oneshot():
        created = _seconds(proc.create_time())
        if created is None or not 0 < created <= observed:
            return None, "identity_changed"
        name = _native_field(proc, "name")
        if needle is not None and not (name and needle in name.casefold()):
            return None, "filtered" if name else "unreadable"
        path = _native_field(proc, "exe") if executable else None
        parent = None
        if ancestry:
            parent = byte_count(
                _safe(proc.ppid)
                if parent_snapshot is None
                else parent_snapshot.get(pid)
            )
        memory_info = _safe(proc.memory_info) if memory else None
        footprint = None
        if private:
            counts["private_attempted"] += 1
            footprint = _safe(proc.memory_full_info)
        initial_cpu = _cpu_total(proc) if cpu else None
        sampled = monotonic() if cpu else None
    if psutil.Process(pid).create_time() != created:
        return None, "identity_changed"
    info = ProcessInfo(
        pid,
        created,
        name,
        path,
        None,
        byte_count(getattr(memory_info, "rss", None)),
    )
    return ProcessSample(
        info,
        parent,
        initial_cpu,
        sampled,
        byte_count(getattr(memory_info, "private", None)) if private else None,
        byte_count(getattr(footprint, "uss", None)),
        cpu_status="pending" if cpu else None,
    ), "verified"


def _next_process(sample):
    pid, created = sample.identity
    try:
        proc = psutil.Process(pid)
        if proc.create_time() != created:
            return replace(sample, cpu_status="identity_changed")
        total = _cpu_total(proc)
        ended = monotonic()
        if psutil.Process(pid).create_time() != created:
            return replace(sample, cpu_status="identity_changed")
    except psutil.NoSuchProcess:
        return replace(sample, cpu_status="exited")
    except READ_ERRORS:
        return replace(sample, cpu_status="unavailable")
    elapsed = ended - sample.first_at
    if total is None or sample.first_cpu is None or elapsed <= 0:
        return replace(sample, cpu_seconds=total, cpu_status="unavailable")
    if total < sample.first_cpu:
        return replace(sample, cpu_status="counter_reset")
    percentage = 100 * (total - sample.first_cpu) / elapsed
    if not math.isfinite(percentage):
        return replace(sample, cpu_status="unavailable")
    return replace(
        sample,
        cpu_percent=round(percentage, 2),
        cpu_seconds=round(total, 4),
        cpu_interval=round(elapsed, 4),
        cpu_status="sampled",
    )


def processes(budget, *, memory, cpu, ancestry, executable, private, needle):
    counts = Counter(
        enumerated=0,
        attempted=0,
        verified=0,
        filtered=0,
        unreadable=0,
        identity_changed=0,
        exited=0,
        omitted=0,
        private_attempted=0,
        name_unavailable=0,
        executable_unavailable=0,
    )
    began = monotonic()
    observed = time()
    incoming = _safe(psutil.pids)
    if incoming is None:
        return None
    pids = sorted({pid for pid in incoming if type(pid) is int and pid > 0})
    counts["enumerated"] = len(pids)
    cutoff = began + max(0, budget.deadline - began) * (0.55 if cpu else 1)
    candidates = pids[:MAX_PROCESSES]
    parent_snapshot = None
    if ancestry and candidates and sys.platform == "win32" and budget.active():
        from portsweep.windows_process import parent_pids

        parent_snapshot = _safe(
            lambda: parent_pids(
                set(candidates), lambda: budget.active() and monotonic() < cutoff
            )
        )
    rows = []
    for pid in candidates:
        if not budget.active() or monotonic() >= cutoff:
            break
        counts["attempted"] += 1
        use_private = private and counts["private_attempted"] < MAX_PRIVATE
        try:
            sample, status = _first_process(
                pid,
                observed,
                memory=memory,
                cpu=cpu,
                ancestry=ancestry,
                parent_snapshot=parent_snapshot,
                executable=executable,
                private=use_private,
                needle=needle,
                counts=counts,
            )
        except psutil.NoSuchProcess:
            counts["exited"] += 1
        except READ_ERRORS:
            counts["unreadable"] += 1
        else:
            counts[status] += 1
            if sample is not None:
                rows.append(sample)
                counts["name_unavailable"] += int(not sample.info.name)
                counts["executable_unavailable"] += int(
                    executable and not sample.info.executable
                )
    counts["omitted"] = len(pids) - counts["attempted"]
    if cpu and rows:
        sampled = budget.wait(CPU_INTERVAL)
        rows = [
            _next_process(row)
            if sampled and budget.active()
            else replace(row, cpu_status="budget_exhausted")
            for row in rows
        ]
    return ProcessCapture(tuple(rows), dict(counts))
