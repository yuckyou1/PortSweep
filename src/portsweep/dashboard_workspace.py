"""Resource views and input routing for the Textual dashboard."""

from collections import deque
from functools import partial
from time import monotonic, time

from portsweep import dashboard_resources as collect
from portsweep import dashboard_views as ui
from portsweep.diagnose_collect import SourceGate
from portsweep.diagnose_model import CATEGORIES, Observation
from portsweep.output import memory


class Workspace:
    def init_workspace(self):
        self.sources = {name: collect.Source() for name in ui.FRESHNESS}
        self.source_gate = SourceGate()
        self.samples = {name: deque(maxlen=24) for name in ("cpu", "memory")}
        self.queries = {}
        self.sort_names = set()
        self.process_mode = "application"
        self.pending_project_collection = False
        self.docker_mode = "lifecycle"
        self.network_bindings = False
        self.history_mode = False
        self.private_memory = False
        self.finding_category = None
        self.warning_filter = False
        self.diagnostic_mode = "quick"

    def network_state(self):
        if self.collection_error:
            return "Stale" if self.frame else "Unavailable"
        if self.frame is None:
            return "Loading" if "inventory" in self.jobs else "Not observed"
        age = max(0, int(time() - self.frame.observed))
        if "inventory" in self.jobs:
            state = "Refreshing"
        elif age > self.interval * 2:
            state = "Stale"
        else:
            state = "Partial" if self.frame.coverage == "Partial" else "Current"
        return f"{state} · {age}s ago"

    def observe(self, name, read, *, seconds, lane=None, force=False):
        source = self.sources[name]
        if name in self.jobs or (
            not force
            and (
                source.fresh(ui.FRESHNESS[name])
                or (
                    source.state not in ("idle", "current", "partial")
                    and monotonic() - source.attempted < 12
                )
            )
        ):
            return False

        def apply(value, error, status):
            if error:
                value = Observation(status or "unavailable", limitations=(error,))
            elif not isinstance(value, Observation):
                value = Observation(
                    "unavailable", limitations=("collector_response_invalid",)
                )
            source.finish(value)
            if name == "host" and value.usable:
                sections = value.data.sections
                cpu = (sections["cpu"].data or {}).get("used_percent")
                ram = (
                    (sections["memory"].data or {})
                    .get("physical", {})
                    .get("used_percent")
                )
                for key, amount in (("cpu", cpu), ("memory", ram)):
                    if amount is not None:
                        self.samples[key].append(amount)
            if name == "processes":
                projects_selected = (
                    self.active == ui.PROJECTS and self.pending_project_collection
                )
                self.pending_project_collection = False
                if value.usable and (
                    projects_selected
                    or (self.active == ui.PROCESSES and self.process_mode == "project")
                ):
                    self.collect_project_groups()
            if name == "diagnostics" and value.usable:
                self.selection.pop(ui.DIAGNOSTICS, None)
            if (
                name == "lifecycle"
                and value.usable
                and self.active == ui.DOCKER
                and self.docker_mode != "mappings"
                and not value.data.capture.details_requested
            ):
                self.collect_lifecycle(True)
            self.paint()

        shared = {
            "lifecycle": "docker_lifecycle",
            "docker-storage": "docker_storage",
            "virtual-disk": "virtual_disk",
            "processes": "processes",
            "process-projects": "enrichment",
            "developer": "enrichment",
        }.get(name)

        def guarded(budget):
            if shared is None:
                return read(budget)
            if not self.source_gate.claim(shared):
                return Observation(
                    "unavailable", limitations=("previous_source_call_still_unwinding",)
                )
            try:
                return read(budget)
            finally:
                self.source_gate.release(shared)

        if self.scheduler.submit(name, guarded, apply, seconds, lane or name):
            source.begin()
            self.paint_status()
            return True
        return False

    def collect_host(self, force=False):
        self.observe(
            "host",
            partial(collect.collect_host, gate=self.source_gate),
            seconds=2,
            force=force,
        )

    def collect_lifecycle(self, deep, force=False):
        source = self.sources["lifecycle"]
        old = source.observation
        upgrade = bool(deep and old and not old.data.capture.details_requested)
        reuse = (
            Observation(old.status, old.data.capture, old.observed, old.limitations)
            if (upgrade and source.fresh(8) and not force)
            else None
        )
        self.observe(
            "lifecycle",
            partial(collect.collect_lifecycle, deep=deep, previous=reuse),
            seconds=6 if deep else 2.5,
            lane="docker",
            force=force or upgrade,
        )

    def collect_process_view(self, force=False):
        self.observe(
            "processes",
            partial(collect.collect_processes, private=self.private_memory),
            seconds=6.5,
            force=force,
        )

    def collect_project_groups(self, force=False):
        source = self.sources["processes"]
        observation = source.observation
        if observation is None or not source.fresh(ui.FRESHNESS["processes"]):
            self.pending_project_collection = self.active == ui.PROJECTS
            self.collect_process_view(force=True)
            return
        current = self.sources["process-projects"].value
        changed = (
            current is not None and current.process_observed != observation.observed
        )
        self.observe(
            "process-projects",
            partial(_project_job, sample=observation),
            seconds=3.5,
            force=force or changed,
        )

    def collect_development(self, force=False):
        if self.frame is None:
            return
        source = self.sources["developer"]
        if source.value and source.value.frame is self.frame and not force:
            return
        self.observe(
            "developer",
            partial(_developer_job, frame=self.frame),
            seconds=3,
            force=force,
        )

    def collect_history(self, force=False):
        self.observe("history", collect.collect_history, seconds=4, force=force)

    def resource_context(self, force=False):
        if self.active == ui.OVERVIEW:
            self.collect_host(force=force)
            self.collect_lifecycle(False, force=force)
        elif self.active == ui.DOCKER:
            self.collect_lifecycle(True, force=force)
        elif self.active == ui.PROCESSES:
            self.collect_process_view(force=force)
            if self.process_mode == "project":
                self.collect_project_groups(force=force)
        elif self.active == ui.STORAGE:
            self.collect_host(force=force)
        elif self.active == ui.CHANGES and self.history_mode:
            self.collect_history(force=force)

    def action_group_view(self):
        if self.active == ui.NETWORK:
            self.network_bindings = not self.network_bindings
            self.selection.pop(ui.NETWORK, None)
            self.selection_lost = False
        elif self.active == ui.PROCESSES:
            modes = ui.PROCESS_MODES
            self.process_mode = modes[(modes.index(self.process_mode) + 1) % len(modes)]
            if self.process_mode == "project":
                self.collect_project_groups()
        elif self.active == ui.DOCKER:
            modes = ui.DOCKER_MODES
            self.docker_mode = modes[(modes.index(self.docker_mode) + 1) % len(modes)]
            self.load_context()
        elif self.active == ui.CHANGES:
            self.history_mode = not self.history_mode
            self.load_context()
        elif self.active == ui.DIAGNOSTICS:
            states = (None, *CATEGORIES)
            self.finding_category = states[
                (states.index(self.finding_category) + 1) % len(states)
            ]
        self.page = 0
        self.paint()

    def action_sort_view(self):
        if self.active in self.sort_names:
            self.sort_names.remove(self.active)
        else:
            self.sort_names.add(self.active)
        self.page = 0
        self.paint()

    def action_more_resource(self):
        if self.active == ui.PROCESSES:
            if "processes" in self.jobs:
                self.set_notice("Wait for process collection or cancel it with x.")
                return
            self.private_memory = not self.private_memory
            self.collect_process_view(force=True)
        elif self.active == ui.PROJECTS:
            self.collect_project_groups()
        elif self.active == ui.STORAGE:
            self.observe("virtual-disk", collect.collect_disk, seconds=2.3, force=True)
        elif self.active == ui.DOCKER:
            entry = self.current_item()
            lifecycle = self.sources["lifecycle"]
            if (
                not isinstance(entry, ui.Entry)
                or not entry.record
                or entry.record.state != "running"
                or not lifecycle.fresh(ui.FRESHNESS["lifecycle"])
            ):
                self.set_notice(
                    "Select a running container from a current lifecycle view."
                )
                return
            self.observe(
                "container-stats",
                partial(
                    _stats_job,
                    row=entry.record,
                    observed=lifecycle.observation.observed,
                ),
                seconds=10,
                lane="docker",
                force=True,
            )

    def action_deep_resource(self):
        if self.active == ui.STORAGE:
            self.observe(
                "docker-storage",
                collect.collect_storage,
                seconds=18,
                lane="docker",
                force=True,
            )
        elif self.active == ui.DIAGNOSTICS:
            self.run_diagnostics("deep")

    def action_cancel_resource(self):
        active_jobs = {
            ui.DIAGNOSTICS: ("diagnostics",),
            ui.DOCKER: ("container-stats", "lifecycle"),
            ui.STORAGE: ("docker-storage", "virtual-disk"),
            ui.PROCESSES: ("processes", "process-projects"),
            ui.PROJECTS: ("process-projects",),
        }
        for name in active_jobs.get(self.active, ()):
            self.scheduler.cancel(name)
        self.paint_status()

    def run_diagnostics(self, mode):
        if "diagnostics" in self.jobs:
            self.set_notice("A diagnostic capture is running. Use x to cancel it.")
            return
        hosts = self.sources["host"]
        docker_source = self.sources["lifecycle"]
        host = hosts.value if hosts.fresh(8) else None
        lifecycle = docker_source.observation if docker_source.fresh(8) else None
        frame = self.frame if not self.collection_error else None
        self.diagnostic_mode = mode
        if self.observe(
            "diagnostics",
            partial(
                _diagnostic_job,
                mode=mode,
                host=host,
                frame=frame,
                lifecycle=lifecycle,
                gate=self.source_gate,
            ),
            seconds=23 if mode == "deep" else 3,
            lane="diagnostics",
            force=True,
        ):
            self.set_notice(
                f"{mode.title()} capture requested. Navigation stays available; x cancels."
            )

    def resource_entries(self):
        sources = self.sources
        if self.active == ui.PROCESSES:
            developer = sources["developer"]
            rows = ui.process_rows(
                sources["processes"],
                sources["process-projects"],
                self.process_mode,
                developer.value if developer.fresh(ui.FRESHNESS["developer"]) else None,
                show_private=self.private_memory,
            )
        elif self.active == ui.DOCKER:
            rows = ui.docker_rows(
                sources["lifecycle"], sources["container-stats"], self.docker_mode
            )
        elif self.active == ui.STORAGE:
            rows = ui.storage_rows(
                sources["host"], sources["docker-storage"], sources["virtual-disk"]
            )
        elif self.active == ui.DIAGNOSTICS:
            rows = ui.finding_rows(
                sources["diagnostics"],
                self.finding_category,
                "warning" if self.warning_filter else None,
            )
        else:
            rows = ui.history_rows(sources["history"])
        query = self.queries.get(self.active, "").strip().casefold()
        if query:
            rows = [row for row in rows if query in " ".join(row.cells).casefold()]
        if self.active in self.sort_names:
            rows.sort(key=lambda row: (row.cells[0].casefold(), repr(row.key)))
        elif self.active in (ui.PROCESSES, ui.DOCKER, ui.DIAGNOSTICS):
            rows.sort(key=lambda row: (row.metric is None, -(row.metric or 0)))
        return [(row.key, row) for row in rows]

    def resource_columns(self, width):
        available = width - 4 - (34 if width >= 110 else 0)
        if self.active == ui.PROCESSES:
            title, fields = (
                self.process_mode.title(),
                (("Count", 6), ("RSS", 10), ("CPU", 9), ("Measured", 9)),
            )
        elif self.active == ui.DOCKER:
            if self.docker_mode == "compose":
                title, fields = (
                    "Compose project",
                    (
                        ("Containers", 10),
                        ("Running", 7),
                        ("Restart", 7),
                        ("Published", 9),
                    ),
                )
            else:
                title, fields = (
                    "Container",
                    (
                        ("State", 10),
                        ("Health", 10),
                        ("Compose", 15),
                        ("Ports", 5),
                        ("Restarts", 8),
                    ),
                )
        elif self.active == ui.STORAGE:
            title, fields = (
                "Source",
                (("Reported", 11), ("Available", 11), ("Used", 6), ("Reclaimable", 11)),
            )
        elif self.active == ui.DIAGNOSTICS:
            title, fields = (
                "Finding",
                (("Severity", 8), ("Confidence", 10), ("Category", 9)),
            )
        else:
            title, fields = (
                "Observed owner",
                (("Binding", 12), ("Samples", 8), ("Last UTC", 9)),
            )
        # Flexible primary field and small fixed columns fit the visible table.
        first = max(10, available - 2 - sum(size + 2 for _, size in fields))
        return ((title, min(first, 96)), *fields)

    def resource_labels(self):
        s = self.sources
        active = self.active
        if active == ui.OVERVIEW:
            return "", "r Refresh  p Pause  7 Diagnostics  ? Help  q Quit"
        if active == ui.PROCESSES:
            sample = s["processes"].describe(30)
            project = (
                f"  |  Projects {s['process-projects'].describe(30)}"
                if self.process_mode == "project"
                else ""
            )
            return (
                f"{self.process_mode.title()} grouping  |  {sample}{project}",
                "g Group  m Private memory  / Search  s Sort  Enter Inspect  r Refresh",
            )
        if active == ui.DOCKER:
            stats = s["container-stats"].describe(15)
            suffix = f"  |  Stats {stats}" if stats != "On demand" else ""
            return (
                f"{self.docker_mode.title()}  |  {s['lifecycle'].describe(30)}{suffix}",
                "g View  m Sample  x Cancel  / Search  Enter Inspect  r Refresh",
            )
        if active == ui.STORAGE:
            return (
                "Host "
                + s["host"].describe(12)
                + "  |  Docker "
                + s["docker-storage"].describe(60)
                + "  |  WSL disk "
                + s["virtual-disk"].describe(60)
            ), "d Docker storage  m WSL disk  x Cancel  Enter Inspect  r Refresh"
        if active == ui.DIAGNOSTICS:
            category = self.finding_category or "All categories"
            diagnosis = s["diagnostics"]
            mode = self.diagnostic_mode.title()
            status = diagnosis.describe(30)
            if "diagnostics" in self.scheduler.waiting:
                status = "Queued for collector capacity"
            elif (
                job := self.scheduler.running.get("diagnostics")
            ) is not None and not job.retired:
                elapsed = max(0, int(monotonic() - (job.deadline - job.seconds)))
                status = f"Collecting · {elapsed}s · x to cancel"
            if diagnosis.value and diagnosis.state not in ("current", "partial"):
                status += f" · Showing previous {diagnosis.value[0]} findings"
            return (
                f"{mode}  |  {status}  |  {category}  |  {'Warnings' if self.warning_filter else 'All severities'}",
                (
                    "r Quick  d Deep  x Cancel  f Severity  g Category  / Search  Enter Inspect"
                ),
            )
        return (
            f"Recorded endpoints · last 24h  |  {s['history'].describe(60)}",
            "g Snapshots  / Search  s Sort  Enter Inspect  r Refresh",
        )

    def resource_empty(self):
        sources = {
            ui.PROCESSES: (
                "process-projects" if self.process_mode == "project" else "processes",
                "No process observations match.",
            ),
            ui.DOCKER: ("lifecycle", "No container observations match."),
            ui.STORAGE: (
                "host",
                "Filesystem capacity unavailable. d requests Docker storage.",
            ),
            ui.DIAGNOSTICS: (
                "diagnostics",
                "r runs Quick diagnostics. d runs Deep diagnostics.",
            ),
            ui.CHANGES: ("history", "No endpoints were recorded in the last 24 hours."),
        }
        name, default = sources[self.active]
        source = self.sources[name]
        return f"{source.describe(ui.FRESHNESS[name])}\n{source.note or default}"

    def resource_detail(self, entry):
        if self.active == ui.CHANGES:
            source = self.sources["history"]
            if source.value and source.value.coverage:
                stats = source.value.coverage
                return (
                    f"{entry.detail}\nWindow coverage {stats['samples']} samples / {stats['sessions']} sessions"
                    f"\n{stats['partial']} partial · {stats['failed']} failed · {stats['skipped']} skipped"
                    + (
                        "\nMost recent window is capped at 500 endpoint summaries."
                        if source.value.truncated
                        else ""
                    )
                )
        if self.active == ui.DIAGNOSTICS:
            _, capture, _ = self.sources["diagnostics"].value
            coverage = ", ".join(
                f"{key.replace('_', ' ')} {value.status.replace('_', ' ')}"
                for key, value in capture.sources.items()
                if value.status != "skipped"
            )
            return f"{entry.detail}\nCapture coverage {coverage}"
        return entry.detail

    def project_rss(self, root):
        cached = self.sources["process-projects"]
        if cached.value and root in cached.value.by_root:
            summary = cached.value.by_root[root]
            return (
                f"Project resource sample {cached.describe(30)}\n"
                f"{len(summary.rows)} sampled processes · {memory(summary.totals['rss_bytes']['value'])} summed RSS"
            )
        return "m Samples all verified project processes and resources."


def _project_job(budget, sample):
    return collect.collect_process_projects(budget, sample)


def _developer_job(budget, frame):
    return collect.classify_network(budget, frame)


def _stats_job(budget, row, observed):
    return collect.collect_stats(budget, row, observed)


def _diagnostic_job(budget, mode, host, frame, lifecycle, gate):
    return collect.collect_diagnostics(budget, mode, host, frame, lifecycle, gate=gate)
