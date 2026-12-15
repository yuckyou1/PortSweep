# PortSweep v0.3.0 architecture

## Verified starting point

The local planning branch `develop/v0.3.0` starts at the published `v0.2.0` source commit `0afbf7f246c6cf6869556fd81638ff06bae068d1`. Annotated tag object `8231ecdc1a0fc42fce68b32786bbd37da4740caa` and remote `develop/v0.2.0` point to that release. Remote `main` was at `07f114a8a2310e7f9f0933bb6a9f9d85f3dd0097` with four later maintenance commits. Review them for forward integration after Phase A approval. The pre-existing untracked `.venv-rc/` was preserved. [GitHub release](https://github.com/yuckyou1/PortSweep/releases/tag/v0.2.0) · [PyPI release](https://pypi.org/project/portsweep/0.2.0/) · [Publishing run](https://github.com/yuckyou1/PortSweep/actions/runs/47475756137)

GitHub lists a completed, non-draft, non-prerelease v0.2.0 release. PyPI lists both distributions as unyanked. Registry and GitHub metadata and the previously downloaded public files agree on the wheel SHA-256 `b54ae6c690cbace79afae65e4943c679e428a6438f6b5dea86b2085cf2e0de2e` and source SHA-256 `5aa5fb593b7e2302d59b76acff7a38bbf43a062ba56cbbb35ad1efc2bd06d544`. The manually dispatched release workflow checks the exact tag, SHA, successful main CI and both artifact hashes before publishing through protected PyPI OIDC. The later maintenance tip passed all 26 hosted jobs. At the tag source, Phase 0 lint and format checks passed with 145 relevant pytest tests passed and three platform/capability skips. Application and workflow sources stay at the published baseline. [Maintenance CI](https://github.com/yuckyou1/PortSweep/actions/runs/48261944737)

## Existing components and decisions

| Area | Reuse | Constraint or debt |
| --- | --- | --- |
| CLI and output | `argparse` in `cli.py`, lazy route imports, `output.literal`, existing explicit redaction switches | Keep legacy parser shapes, exit status, stdout/stderr channels and JSON contracts. Keep Textual out of core startup. |
| Socket and identity | `inventory.collect`, fresh creation-time checks, `inventory_view` grouping by PID and creation time | Socket tables and process reads are non-atomic. Process inventory needs its own source and coverage. |
| Development and project evidence | `services`, `ScanFilters`, bounded `projects.Attributor`, platform-aware `LocalFilesystem` | Runtime hints and selected conventional ports drive existing dev recognition. Up to five directories, 128 directories per lookup and 256 process identities bound marker checks, but marker presence can support an incidental root. |
| Docker | `docker.local_query`, verified local endpoint, clean subprocess configuration and bounded reads | Legacy mappings remain active-oriented. Phase C scopes lifecycle, storage and finite statistics per invocation, with separate query and output limits. |
| Persistence | SQLite schema 3, bounded snapshots and `network_diff` | Keep watch and socket snapshot semantics. Resource observations are ephemeral by default. No Phase A migration or automatic resource history. |
| Dashboard | `dashboard_data`, Textual jobs, lazy views, grouping and paging | Keep distinct capture timestamps. A single `jobs` slot per view guards overlap but new sources need explicit shared refresh and cancellation policies. |
| Management | Existing prepare, pin, protect, revalidate, execute and verify path with Windows handles and guarded Linux pidfds | Resource evidence cannot authorize a signal. macOS management stays unsupported. Existing protected-process rules remain the authority. |
| Tests and packaging | pytest fixtures, native capability tests, Ruff, strict Twine, isolated wheel smoke, hosted Python 3.11–3.14 matrix and checksummed release pipeline | Retain platform skip reasons, optional imports and reproducible artifacts. Review dependency advisories and platform claims at release gates. |

## Proposed data flow

1. **Collect bounded evidence.** Independent socket, process, host metric and Docker adapters return typed observations with source, scope, timestamps, sample interval, coverage and machine-readable limitations. Collection budgets track elapsed time, input size and item counts. An exhausted budget yields a partial result with a known observed count.
2. **Correlate in memory.** Join socket and process evidence by verified PID and creation time within a capture. Validate a parent instance before connecting a child, bound ancestry depth, and isolate unresolved or cyclic edges. Use host and Docker scope keys independently. Use verified CWD and allowed project roots to select bounded marker and framework evidence. Keep confirmed facts separate from inferred roles, retain competing claims as ambiguous, and report unknown when evidence is missing. Existing `services.is_docker_infrastructure` supplies a reusable exclusion for attribution and remains separate from management protection.
3. **Project views and findings.** CLI and dashboard reuse the same pure grouping, evidence, lifecycle and rule functions. Findings carry stable rule IDs, referenced observations, confidence and manual next steps. JSON uses new versioned serializers with explicit redaction defaults.
4. **Schedule by source.** Start with one in-flight collection per source, monotonic deadlines, cancellation checks between items, and explicit stale/error indicators. Fetch detail after explicit requests or when a relevant view is active. Coalesce refreshes and ignore results from obsolete generations. Fast host metrics, filesystem queries, Docker inventories and Docker stats each have separate cadence and TTL.

System metrics use existing psutil and the Python standard library. RSS/working set, private bytes, USS, PSS and shared values are separate fields with provider definitions. An RSS total may include shared pages. Docker daemon and container memory stay in separate domains. Disk checks sample allowlisted local mount capacity. Optional Docker Desktop disk evidence is fixed-path metadata within documented local roots and retains logical length and allocated size as separate measures.

Keep psutil and Rich as the core dependencies and Textual as the optional `tui` extra. New thresholds and budgets begin as explicit CLI arguments or internal policy. A dependency or persistent schema change needs its own compatibility review and evidence. [psutil API](https://psutil.readthedocs.io/stable/) · [Docker Engine API](https://docs.docker.com/reference/api/engine/) · [Existing architecture](../architecture.md)

## Implemented host resource collection

`system_cli` imports only on the `system` route. `resources` collects memory, CPU and admitted local filesystems independently. Its opt-in PID pass checks creation time before and after metadata, then verifies the same identity on both sides of the next CPU read. The bounded worker stops starting work after cancellation. An in-flight OS call can outlast the caller's deadline and any result from that worker is discarded.

`resource_view` groups a single capture, caches project and classification evidence for that invocation, and optionally joins a passive socket table by PID and creation time. Parent edges point only to strictly older verified instances from the same capture. RSS, private bytes and USS stay separate, with a measured row count for each total. Results carry one collection timestamp and explicit source status. Each invocation starts fresh, with no use of prior observations after a failed read.

The JSON projection exports capture-local references and selected metrics. It leaves process and project labels to local terminal rendering and creates no resource history. `scan`, dashboard refresh and the management engine remain independent of this collector.

## Implemented Docker resource collection

`docker_resource_cli` loads on the four resource subcommands. They share the existing `docker.local_query` executable, endpoint and isolated configuration policy. A resource command uses one local transport and one query deadline. The legacy mapping command still asks only for its active listing and uses its existing schema. The dashboard and socket consumers share that cheaper mapping route.

`docker_resources` parses field-projected listing and inspection records. It checks full IDs, retains lifecycle evidence within one capture, and groups names only when explicit Compose labels supply a relationship. The duplicate pass buckets by project, service, reported image and target binding shape. It compares published port sets within each bucket without an all-pairs scan. `docker_metrics` handles rounded storage summaries and finite runtime samples in a separate path. Stats validates the container instance on both sides of the sample.

`docker_desktop` is an optional Windows-only metadata source for the documented default WSL path. Its allocation, logical file length and host filesystem values stay separate from daemon-reported logical storage. Each resource projection documents its accounting scope and uncertainty through a redacted schema. [Phase C validation](PHASE_C.md)

## Implemented diagnostic pipeline

`diagnose_collect` reuses typed socket, system and Docker observations. A bounded worker per requested source separates deadlines and failure states. Deep native enrichment reuses the collected inventory and a shared project attribution cache. Docker lifecycle and daemon storage retain independent observations, and the optional disk probe keeps host file accounting separate. The capture tracks timestamps and discards unusable or stale evidence from metric assessment.

`diagnose_rules` evaluates the capture without performing I/O. Stable rule IDs and capture-local references define finding deduplication and ordering. Each finding carries its source coverage and a fixed read-only investigative action. `diagnose_cli` filters and serializes that result. The existing scan, system, Docker and dashboard routes stay outside this pipeline. [Phase D validation and contracts](PHASE_D.md)

## Implemented dashboard workspace

`dashboard_workspace` selects independently sampled resources. `dashboard_jobs` owns bounded admission, lane single-flight, cooperative deadlines and delivery on Textual's event loop. `dashboard_resources` adapts existing evidence collectors and keeps only the latest observation per source. `dashboard_views` projects it into terminal summaries and paged lists. Temporarily blocked providers retain their physical slots after a result is cancelled or timed out. Quick diagnostics may reuse fresh host, socket and Docker observations. The isolated Network management route still enters the existing pin, confirm, revalidate and verify engine. [Phase E schedule and safety contract](PHASE_E.md)

Phase F collects one Windows Toolhelp parent map per ancestry request and retains individual process identity checks. Deep diagnostics start enrichment when the required socket and process observations settle. Independent Docker observations continue under their own deadline. The dashboard marks failed worker admission and malformed observations unavailable. It derives process management display hints from the full current capture and discards them on refresh. [Hardening and performance evidence](PHASE_F.md)
