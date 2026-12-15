# Phase E interactive dashboard

Phase E builds on `6e9a6afe012896c7515aea01a16f6509c1dcfaf7` on `develop/v0.3.0`. The checkout stays at `0.3.0.dev0`. Its tracked tree was clean at entry. The pre-existing local environment was left in place. Phase A through D evidence remains available in their validation records.

## Views and design

`portsweep top` starts on **Overview**. The numeric keys preserve the existing Network, Projects, Docker and Changes positions. A second command alias would add another entry point without improving keyboard navigation.

| Key | View | Evidence and interactions |
| --- | --- | --- |
| 0 | Overview | Host CPU, physical memory, filesystem utilization, verified versus unresolved socket ownership, development evidence when collected, Docker lifecycle counts, and the latest diagnostic findings. |
| 1 | Network | TCP and UDP, IPv4 and IPv6, scope, per-binding or verified PID/creation-time grouping, project and developer evidence, filtering, passive candidates and existing exact-instance management. |
| 6 | Processes | Application, verified ancestry, project and individual groupings, including processes without listeners. Per-core CPU, RSS/working set, measured-row counts and optional bounded private-memory reads. |
| 2 | Projects | Inferred marker evidence, listeners and verified process identities, optional native process metrics, and explicit unknown or shared infrastructure. |
| 3 | Docker | Lifecycle, health, restarts, published bindings, Compose grouping, preview-overlap hints and explicit selected-container statistics. Legacy mappings remain available. |
| 5 | Storage | Local filesystem capacity and available space, Docker logical categories and estimated reclaimable amounts, plus optional Windows virtual-disk metadata. |
| 7 | Diagnostics | Quick and deep capture, cancellation, category and severity filters, stable rule IDs and evidence details. Suggested actions are fixed read-only guidance. |
| 4 | History / Changes | Recorded endpoint observations and coverage, saved snapshots, live and saved comparisons, and process identity changes. |

The design uses neutral dark surfaces, cyan selection and metric accents, amber warnings, and red error accents. Active navigation has an underline and focus uses reverse styling. Labels, numerical values, rule IDs and badges carry the meaning independently of color. The Overview uses a compact grid, short bars and two 24-sample trend buffers that start empty. The list layout renders a page of at most 100 rows with a separate scrollable inspector. At 80 columns it abbreviates navigation and places details below the table. Wider consoles use a side inspector, and terminals narrower than 72 columns retain numeric route keys. The existing confirmation sheet uses the same focus conventions. [Keyboard and accessibility guide](../dashboard.md)

## Collection and shutdown

The event loop owns selection, rendering, freshness and result application. Phase A developer evidence, Phase B host metrics, Phase C Docker readers and Phase D diagnostic rules remain the providers. UI actions submit bounded work to named lanes. Accepting a worker result requires its original live job token. Jobs apply monotonic deadlines and use a shared stop event. Queued refreshes coalesce by name. The dispatcher admits three ordinary read jobs, one isolated management/storage-write lane, and at most 24 queued or running named requests. A diagnostic capture has exclusive admission among ordinary reads. Each diagnostic provider also has its own single-flight guard. A cancelled or timed-out uninterruptible OS call keeps its source slot until it returns. Its late result is discarded.

| Resource | Schedule and freshness |
| --- | --- |
| Network | Configured 2–120 second timer, four seconds by default. The network/overview timer uses one socket capture. Retained data ages out after two intervals. |
| Host memory, CPU and local volumes | Overview or Storage visit, with a 12-second freshness interval. CPU and memory trends only advance on successful observations. |
| Developer evidence | Network developer filter requests it. Use the labeled conventional-port fallback until the verified classification is current. |
| Process inventory and project expansion | On entry or explicit refresh, with 30-second reuse. Private memory and project expansion require explicit interaction or selection of the corresponding grouping. |
| Docker lifecycle | Overview uses a small shallow listing. Docker requests detail once on entry or when refreshing. A sufficiently recent listing can seed that enrichment. The detail pass is bounded. |
| Docker statistics, storage and VHD | Explicit requests only. Stats sample one running instance and independently verify full ID and start epoch before and after the read. Storage and VHD are independently timed. |
| Diagnostics | `r` requests quick and `d` deep. Quick can reuse host, socket and lifecycle inputs up to eight seconds old. `x` retires the visible result immediately and signals its provider. |
| History | Explicit visit or refresh. Existing observations for the last 24 hours, capped at 500 rows. No schema migration or automatic resource history. |

The interface distinguishes loading, current, refreshing, stale, partial, unavailable, unsupported, timed out and cancelled. An expired or failed refresh may retain the previously usable observation with its age and a stale marker. Diagnostics names the retained capture mode during a new request and after a failed or cancelled request. Pause disables automatic ticks and allows explicitly requested and in-flight work. Shutdown signals all workers, suppresses deliveries and limits the terminal-side join to 250 ms. Native OS calls and daemon requests can take longer to unwind. Docker transport continues to own and stop its bounded CLI child.

## Security and privacy

Network is the only view with a termination shortcut. It uses the existing pinned-handle or guarded pidfd engine and separate typed authorization. The exact verified target and visible impact appear before confirmation. The engine revalidates ownership and identity before sending a signal and reports endpoint observations independently of process exit. Process, project and diagnostic views cannot confer authority. Docker retains the verified local transport, limited projections and no mutation actions. Terminal labels and detail content pass through literal sanitization. Project paths, process environments, credentials and unrestricted command lines are outside the new views. History continues to use the protected existing store.

The regression suite covers stale selections, unsafe confirmation, protected processes, PID reuse, moved endpoints, restricted Docker contexts, missing optional dependencies and native Windows disposable targets. New tests cover all navigation sizes, input focus, monochrome, timed-out retained data, diagnostic cancellation, slot retention, late delivery, stats tied to the lifecycle generation and a 5,000-container table with terminal/markup injection. All live modification tests use dedicated disposable test processes. Synthetic screenshots and the walkthrough exercise the actual confirmation sheet with signal delivery disabled.

An existing system JSON privacy test searched for the fixture PID's digits anywhere in the response. The test now uses a capture timestamp containing the same digits and checks the serialized process fields and redactions directly.

## Verification and platform limits

| Environment | Phase E evidence |
| --- | --- |
| Native Windows 11, Python 3.12.3 | 572 passed, 8 platform/capability skips. Native ConPTY captured all eight views, handled live resize and restored the terminal on Ctrl+C. Synthetic Textual driver covered 80×24, 100×30, 120×40, 160×50 and 200×60. |
| Non-root Linux Docker on WSL2, Python 3.12.16, kernel 5.15.167.4 | 558 passed, 22 platform/capability skips. An installed-wheel Linux PTY run exercised navigation, cancellation, resize and terminal restoration. No host daemon socket or network. The existing pidfd permission refusals remain in effect. |
| macOS | No Phase E runtime or hosted run. Existing explicit capability limits apply. |
| Standalone Windows Terminal | Owner acceptance remains pending. A real ConPTY session and Textual's test driver provide independent renderer and interaction evidence. |

Ruff lint and format checks, wheel and normalized source archive reproducibility, strict Twine, archive inspection and offline core/TUI installation are recorded under the ignored local Phase E reports directory. The existing core dependencies and `[tui]` constraint are unchanged. No public artifacts, stable refs or release automation were edited.

## Performance

Paired Windows measurements used the exact Phase D source archive and the same Python 3.12.3 environment with psutil 7.2.2, Rich 15.0.0 and Textual 8.2.8. The headless driver ran at 120×40 on 123–134 visible local bindings across live samples. Three live Network runs, one expanded Overview trace, twelve fresh subprocess launches per source, and synthetic 100, 1,000 and 5,000 binding captures were performed. Network medians compare the same route. Timing an unrelated-directory `--version` process includes Python startup and warm OS caches. Neither sequential run establishes a startup improvement.

| Measurement | Phase D | Phase E |
| --- | ---: | ---: |
| Network first usable sample, median | 262 ms | 257 ms |
| Network live refresh, median | 205 ms | 205 ms |
| Network paused RSS, median | 53.6 MiB | 54.2 MiB |
| Network paused CPU, median of 5-second windows | 1.87% of one logical CPU | 2.50% of one logical CPU |
| Network shutdown, median | 4.35 ms | 5.02 ms |
| CLI subprocess startup, median | 260 ms | 226 ms |
| 5,000 bindings, first usable sample | 105 ms | 145 ms |
| 5,000 bindings, search / sort medians | 5.88 / 11.21 ms | 6.79 / 14.16 ms |
| 5,000 bindings, materialized rows | 100 | 100 |
| 5,000 bindings, RSS sampled after interactions | 65.6 MiB | 76.1 MiB |

Phase E mounted Overview in 303 ms, showed network data at 418 ms and sampled host data at 429 ms. Docker completed the initial collection at 1.48 s. Paused Overview used 63.4 MiB RSS. A live deep capture lasted 15.57 s and peaked at 66.2 MiB RSS, one active dashboard job, 27 process threads versus 18 before collection, and four observed descendant processes. The headless Pilot key wait took 1.47 s under live collection, including its message-idle wait. A separate native ConPTY run used a controlled 15-second deep collector and measured key-to-encoded-frame at 2.3–24.7 ms across six navigation steps. ConPTY cancellation rendered in 18 ms. In the live trace, the local cancellation state changed in 0.84 ms and the top-level diagnostic job retired in 349 ms. Dashboard event-loop shutdown after completed cancellation took 4.44 ms.

The residual cost at 5,000 bindings is about 40 ms and 10.5 MiB in the test process. Resource modules, Textual caches and interactions contribute to the end-of-run RSS; this is a process-level observation, not a heap attribution. The initial native layout retains a page-sized table and leaves expensive sources outside the UI loop. Phase F should repeat large-inventory runs in fresh paired processes and profile row projection and cache retention before tuning. Suggested regression budgets are roughly 1 s for useful host content, 100 ms for native input-to-frame under a synthetic blocked read, and 100 mounted rows for a large inventory. Daemon settling, p95 and standalone rendering need more measurements before release claims.

## Visual evidence index

Actual Textual SVG exports and PNG raster previews are in `reports/v030-phase-e/frames/`. The Windows ConPTY walkthrough is `reports/v030-phase-e/dashboard-walkthrough.gif`. The exports use synthetic evidence and contain no private workstation inventory.

| Evidence | Frame |
| --- | --- |
| Overview, compact, and wide | `01-overview`, `02-overview-compact`, `03-overview-wide` |
| Network and management confirmation | `04-network`, `05-management-confirmation` |
| Processes and inspector | `06-processes`, `07-process-inspection` |
| Projects and inspector | `08-projects`, `09-project-inspection` |
| Docker and Storage | `10-docker`, `11-storage` |
| Findings, inspector, and deep loading | `12-diagnostics`, `13-diagnostic-inspection`, `14-deep-diagnostics-loading` |
| Changes and recorded observations | `15-history-changes`, `16-recorded-endpoints` |
| Stale, unavailable Docker, and monochrome | `17-stale-data`, `18-docker-unavailable`, `19-monochrome` |

## Owner acceptance

Open standalone Windows Terminal as the regular workstation user, from the repository root. Create an isolated environment and install the checked local wheel and approved cached dependencies.

```powershell
py -3.12 -m venv reports/phase-e-uat
& reports/phase-e-uat/Scripts/python.exe -m pip install --no-index --find-links reports/v020-phase-f/wheelhouse "reports/v030-phase-e/dist/portsweep-0.3.0.dev0-py3-none-any.whl[tui]"
& reports/phase-e-uat/Scripts/python.exe examples/dashboard_demo.py --capture-dir reports/phase-e-owner-frames
```

1. Check all eight routes with `0` through `7`. Resize through the five tested sizes and confirm the active route, selection, search and focus are legible.
2. Use Enter to inspect a Projects, Processes and Diagnostics row. On Docker sample a running row with `m`. On Storage try `d` and `m`. Check that the labels distinguish unknown fields from zero.
3. In Diagnostics press `d`, navigate to Network while it runs, then return to Diagnostics and use `x`. Check that the dashboard remains usable and labels cancellation or a completed result.
4. In the synthetic Network view search for `port:3000`, request an impact preview with `k`, check the target and effects, and cancel with Escape. Run the demo again with `--no-color` and quit with Ctrl+C. Confirm the shell cursor is restored. F12 captures the synthetic evidence if needed.
5. Run `& reports/phase-e-uat/Scripts/portsweep.exe top` for an optional read-only check of live capability states. Use the synthetic run for screenshots and confirmation testing.

**Recommendation.** GO for scoped Phase F engineering after owner approval. Standalone Windows Terminal acceptance, fresh hosted macOS evidence and broader release-platform validation remain open.
