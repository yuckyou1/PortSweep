"""Bounded dashboard jobs with cooperative cancellation and generation checks."""

import asyncio
from collections.abc import Callable
from contextvars import copy_context
from dataclasses import dataclass, field
from threading import Event, Thread
from time import monotonic

from portsweep import docker, management, snapshot_store, snapshots, storage
from portsweep.resources import Budget

READ_LIMIT = 3
QUEUE_LIMIT = 24


class SourceBusy(RuntimeError):
    """A previous source call has not returned to its worker yet."""


@dataclass(slots=True)
class Job:
    name: str
    read: Callable
    deliver: Callable
    seconds: float
    lane: str
    stop: Event = field(default_factory=Event)
    deadline: float = 0
    retired: bool = False
    thread: Thread | None = None


class Jobs:
    def __init__(self, stopped, changed):
        self.stopped = stopped
        self.changed = changed
        self.names = set()
        self.waiting = {}
        self.running = {}

    def submit(self, name, read, deliver, seconds, lane):
        if (
            name in self.names
            or self.stopped.is_set()
            or len(self.names) >= QUEUE_LIMIT
        ):
            return False
        self.names.add(name)
        self.waiting[name] = Job(name, read, deliver, seconds, lane)
        self._pump()
        return True

    def _pump(self):
        if self.stopped.is_set():
            return
        while self.waiting:
            lanes = {job.lane for job in self.running.values()}
            read_count = sum(job.lane != "authorized" for job in self.running.values())
            exclusive_waiting = any(
                job.lane == "diagnostics" for job in self.waiting.values()
            )
            ready = next(
                (
                    job
                    for job in self.waiting.values()
                    if job.lane not in lanes
                    and (
                        job.lane == "authorized"
                        or (job.lane == "diagnostics" and read_count == 0)
                        or (
                            job.lane != "diagnostics"
                            and not exclusive_waiting
                            and "diagnostics" not in lanes
                            and read_count < READ_LIMIT
                        )
                    )
                ),
                None,
            )
            if ready is None:
                return
            self._launch(ready)

    def _launch(self, job):
        self.waiting.pop(job.name)
        self.running[job.name] = job
        job.deadline = monotonic() + job.seconds
        loop = asyncio.get_running_loop()
        delivery_context = copy_context()

        def work():
            value, error, status = None, None, None
            try:
                if not job.stop.is_set():
                    value = job.read(Budget(job.deadline, job.stop))
            except (docker.DockerTimeout, TimeoutError):
                status, error = "timed_out", "Collection timed out."
            except (
                docker.DockerError,
                management.ActionError,
                storage.StorageError,
                snapshots.CaptureError,
                snapshot_store.IncompatibleSchema,
                SourceBusy,
            ) as exc:
                status, error = "unavailable", str(exc)
            except Exception:
                status, error = "unavailable", "The local operation failed."
            if not self.stopped.is_set():
                try:
                    loop.call_soon_threadsafe(
                        self._finish,
                        job,
                        value,
                        error,
                        status,
                        monotonic(),
                        context=delivery_context,
                    )
                except RuntimeError:
                    pass  # The terminal has already closed.

        job.thread = Thread(target=work, name=f"portsweep-top-{job.name}", daemon=True)
        try:
            job.thread.start()
        except RuntimeError:
            # Delivery stays asynchronous so callers can mark the observation loading.
            loop.call_soon(
                self._finish,
                job,
                None,
                "Unable to start a local collection worker.",
                "unavailable",
                monotonic(),
            )

    def _finish(self, job, value, error, status, ended):
        if self.running.get(job.name) is not job:
            return
        del self.running[job.name]
        self.names.remove(job.name)
        if self.stopped.is_set():
            return
        if not job.retired:
            if ended > job.deadline:
                value, error, status = None, "Collection timed out.", "timed_out"
            job.deliver(value, error, status)
        self._pump()
        self.changed()

    def _retire(self, job, status, message):
        if not job.retired:
            job.retired = True
            job.stop.set()
            job.deliver(None, message, status)

    def tick(self):
        if self.stopped.is_set():
            return
        now = monotonic()
        for job in tuple(self.running.values()):
            if now >= job.deadline:
                self._retire(job, "timed_out", "Collection timed out.")

    def cancel(self, name):
        if (job := self.waiting.pop(name, None)) is not None:
            self.names.remove(name)
        elif (job := self.running.get(name)) is None:
            return False
        self._retire(job, "cancelled", "Collection cancelled.")
        self._pump()
        return True

    def close(self, *, grace=0):
        self.stopped.set()
        for job in (*self.waiting.values(), *self.running.values()):
            job.stop.set()
        self.names.difference_update(self.waiting)
        self.waiting.clear()
        end = monotonic() + grace
        if grace:
            for job in self.running.values():
                if job.thread.ident is not None:
                    job.thread.join(max(0, end - monotonic()))
