# Changelog

## 0.3.0 — release candidate 0.3.0rc2

- **Dashboard visual refinement.** Give host utilization and diagnostic warnings priority on Overview. Show responsive utilization bars and recent measured CPU and memory trends. Keep key hints visible as the terminal resizes, and align numerical table columns.

- **Developer process intelligence.** Classify listening development services with bounded runtime, project, and framework evidence. Report ambiguous and unavailable observations.
- **System resource intelligence.** Report CPU, physical memory, filesystem capacity, and opt-in process measurements and groupings.
- **Docker intelligence.** Add read-only lifecycle, storage, finite statistics, and preview-overlap views for supported local Docker transport.
- **Unified diagnostics.** Add quick and deep investigative reports with stable rule identifiers, evidence, coverage, and suggested manual follow-ups.
- **Interactive dashboard.** Open `top` on Overview with eight keyboard-accessible views, separate source freshness labels, and cancellable diagnostic collection.
- **Performance.** Reuse a single Windows parent snapshot per request, overlap independent diagnostics, and reuse dashboard labels within one inventory.
- **Security hardening.** Guard local history ancestry and Docker query routes, recheck the Linux executable, and recover from dashboard worker failures without applying late observations.
- **Compatibility.** Keep existing command and JSON contracts, the optional Textual extra, and history schema 3. Preserve the Windows and guarded Linux management paths. macOS capacity and management and unverified native Linux or Windows-container Docker capabilities remain outside verified coverage.

## 0.2.0

- Refine the dashboard with single-line search, cached selection details, responsive inventory columns, and a collapsible section for individual unresolved observations. Sort by known RSS by default and label action candidates as requiring review.
- Identify recognized Hyper-V, WSL, and Docker Desktop infrastructure in the shared protection rules, alongside the existing native Windows checks.

- Cancel in-flight dashboard impact previews on Escape or when starting a search. Recheck an updated inventory even when the wall clock moved backward.
- Reject duplicate Docker identities and excessive metadata, report malformed saved snapshot metadata, and index large management requests without changing the authorization path.

- Add `portsweep top` with the optional `tui` extra. Search and filter grouped processes, open project and Docker context on demand, compare named snapshots, and preview one verified process's impact through the existing management path.

- Capture, list, inspect, and explicitly delete named local snapshots in the existing SQLite database. New saves upgrade legacy storage while preserving recorded watch history.
- Compare saved snapshots with current or saved inventories. Highlight exact binding observations, verified ownership changes, and supported binding transitions with coverage limits and redacted JSON.

- Group listeners by bounded, identity-checked working-directory evidence. Add redacted JSON and opt-in project context to inspection.
- Add optional, local-only Docker mappings to viewing and conflict workflows. Keep Docker-reported mappings separate from verified host socket ownership.
- Extend shared-infrastructure protection to Docker helper names and recognized installation paths, independent of Docker availability.

- Add passive multi-port `check` with address-aware assessments, stable exit codes, and redacted JSON.
- Add guided `free` with read-only inspection, bounded candidate ports, and the existing pinned preview and authorization workflow.
- Add compact and process-grouped scan views with PID and creation-time identity, bounded endpoint previews, service hints, and deduplicated RSS totals.
- Filter observed bindings by process name, PID, port, minimum RSS, and development runtime evidence. Add name, PID, and grouped endpoint-count sorting.
- Show the total observed endpoint count alongside filtered counts and preserve coverage and unresolved ownership in every layout.
- Preserve recorded activity when snapshot writes migrate storage to schema 3. Back up the closed schema 2 database before upgrading if you may return to v0.1.0.

## 0.1.0 — released

- Require exact flags for process and storage authorization, bind pruning to the previewed database, and reject unsafe history and Windows export paths.
- Preserve mapped IPv6 evidence across Python patch versions and keep redirected watch output free of cursor controls.
- Raise the build-system dependency floor, add clean-wheel CI smoke checks, and document platform validation and publication gates.
- Add `kill` with impact previews, dry run, explicit authorization, pinned process identity, and post-action socket verification.
- Add interactive `cleanup` with explicit PID selection and individual verified outcomes. Redirected cleanup remains preview-only.
- Validate native Windows process handling against disposable loopback listeners, including declined and stale authorizations.
- Add conservative `idle` findings with configurable evidence thresholds and an explanation for every classification.
- Add versioned JSON and spreadsheet-safe CSV reports for inventory, history, and review. Report files use exclusive creation and default redaction.
- Reduce repeat SQLite identity lookups and batch observation inserts while retaining the per-sample transaction.
- Add foreground `watch` with optional recording, conservative TCP matches, and coverage and change indicators.
- Add SQLite-backed `history` plus `storage status` and explicit, previewed `storage prune`.
- Verify real Windows TCP activity, UDP limitations, restart identity separation, and history across invocations.
- Add local IPv4 and IPv6 TCP listener and UDP binding inventory.
- Add `scan`, `inspect`, and `doctor` with permission diagnostics and responsive terminal output.
- Add verified process-instance metadata, deduplicated RSS totals, and evidence-based service hints.
- Verify Windows loopback discovery and build the wheel and source distribution.

## Phase 0 scaffold

- Document Phase 0 research, the MVP design and public release gates.
- Add package metadata, CLI help and version output, and a CI workflow.
