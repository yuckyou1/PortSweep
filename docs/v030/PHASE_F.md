# Phase F security, performance and production hardening

Phase F starts at `017ac48036a9393ff2664f046f405f5b13217031` on `develop/v0.3.0`. The version is `0.3.0.dev0`. The tracked baseline was clean and the existing development environment directory remains preserved. [Phase E acceptance evidence](PHASE_E.md) · [Platform capability matrix](PLATFORM_CAPABILITIES.md)

## Security findings and remediation

| ID and severity | Finding and impact | Remediation and regression evidence | Residual risk |
| --- | --- | --- | --- |
| F-01 Medium, local state | Legacy history checked the immediate state directory and database leaf but could follow a linked ancestor when using a redirected state path. This could place local observation history outside the intended directory. | Windows and Linux history now hold the verified directory chain while opening SQLite. The existing named-snapshot check uses the same guard. A temporary-directory regression verifies linked ancestor refusal before database creation. Existing hard-link, replacement, sidecar, contention and rollback tests still apply. | Windows state inherits the user's directory ACL. POSIX SQLite opens by pathname and retains a same-user namespace race. Final identity and sidecar checks remain. Native macOS retains its existing legacy history protections. |
| F-02 Low, dashboard scheduler | Starting a worker could fail after admitting the job. An unexpected collector result type could also interrupt UI delivery. | Failed launch reaches the regular unavailable-state path and releases its slot. Invalid resource responses use bounded, generic error text, preserve earlier data, and allow refresh. Synthetic tests verify the next worker starts and a later valid host capture recovers. | Native reads may unwind after cancellation. Their slots remain claimed until they return. |
| F-03 Low, dashboard observations | A first Projects resource request could stop after the prerequisite sample. Repeated key presses while a process sample was already running could also put the option and retained private-memory data out of step. | The Projects request follows the prerequisite sample on the active view. Process sampling options reject overlapping requests and suppress retained private fields once disabled. Pilot tests exercise the cold Projects route and shutdown. | Project inference and previously retained working sets remain bounded and may be incomplete. |
| F-04 Defense in depth, Docker | Read-only callers supplied fixed inventory commands to the local query helper. The helper now checks the route independently of the caller. | Only container listing, inspection, finite stats callers, and storage summary are admitted on the verified transport. The new inert test verifies an unlisted route reaches no child invocation. Existing fixtures cover malformed and oversized responses, rejected remote contexts, timeouts, identity replacement and child reap. | A trusted local endpoint can respond slowly or supply inaccurate metadata. A cancelled client cannot retract work already accepted by the daemon. |
| F-05 Validation gap, hosted CI | The optional dashboard jobs omitted the Phase E workspace tests. | The existing Python 3.11–3.14 and Windows/Ubuntu/macOS matrix now includes those tests with Textual installed. Ruff, package validation, the advisory job and redacted secret-scan job remain in the workflow. Actionlint passed locally. | Hosted workflows must run against the exact approved Phase G source. |
| F-06 Low, Linux process verification | The final Linux backend compared creation time and evaluated the approved executable path. An executable can change while the pinned process instance persists. | The pidfd backend also reads the current executable after its namespace and user-scope checks and rejects a different path. A synthetic test supplies a valid scope and contrasting task-owned image paths. | Linux does not provide atomic execution and signal checks. Native signal testing still requires a verified same-user session. |
| F-07 Low, project evidence | A multiply linked ordinary file could count as marker presence even though its contents were rejected by the manifest reader. | Marker discovery now follows the manifest single-link rule. A regression confirms a bounded temporary hard link cannot supply root evidence. | A local ordinary marker is evidence of a project layout and can still be misleading. |

### Management, data handling and resource bounds

- `kill`, `free`, `cleanup` and Network share the audited engine. Confirmation binds to PID, creation time, approved endpoint ownership and visible footprint. The engine rechecks self/ancestor and protected-process status, pins the native instance, repeats ownership checks, and verifies the outcome. The dashboard cache stores display labels for one inventory only. A filtered row still shows the complete known footprint's protection label. A fresh capture invalidates the cache. Authorization continues to use fresh observations.
- Windows protections include verified image and token, service and critical-process checks, and stable process handles. Linux remains gated on pidfd and verified local user scope. Project/diagnostic roles, memory, and process ancestry are observations and cannot authorize a signal. Native modifications in tests affect disposable task-owned processes.
- Project metadata reads use admitted local roots, bounded file size and depth, pinned directory traversal and ordinary-file checks. Unavailable metadata yields incomplete attribution. The parent snapshot is read-only and supplies hints. Per-PID creation-time checks and comparisons remain in force.
- Docker subprocesses use a fixed discovered binary, argument vectors without a shell, verified local endpoints, an isolated configuration directory and a narrow environment. Projection templates request selected fields and permit only complete hexadecimal IDs in detail/stat requests. Stdout/stderr use independent caps. Daemon-reported figures and virtual-disk metadata maintain separate scopes.
- CLI review, diagnostics, Docker resource and snapshot exports keep their existing field allowlists and capture-local references where documented. Legacy local inspection can include ordinary process/container labels and socket addresses. Explicit path and identifier flags retain their documented behavior. Terminal renderers escape controls, bidi marks and Rich markup. CSV exports protect spreadsheet formula prefixes. Existing user history is local opt-in observation data with SQLite schema and ownership checks. Exports use exclusive file creation and the destination chosen by the user.
- Synthetic screenshots and recordings were inspected through the task-owned demo; they contain invented services and disposable/synthetic process actions. Built archives are checked for private paths, report/database files, credentials patterns and unwanted artifacts. Advisory and secret scanning complement the source and behavioral review.

## Performance investigation

All paired Windows probes use the exact Phase E archive and one Python 3.12.3 environment. CLI runs alternate revision order from an unrelated directory and check route exit codes and coverage. Dashboard probes use the same dimensions and fixtures. Timings include native APIs and Docker CLI/daemon waits. Live workloads and Docker cache states vary, so short timing differences are observations.

| Paired route | Samples per revision | Phase E median | Phase F median |
| --- | ---: | ---: | ---: |
| Fresh CLI version command | 12 | 240 ms | 240 ms |
| Ordinary scan | 8 | 551 ms | 555 ms |
| System overview | 8 | 716 ms | 689 ms |
| Process memory, default application grouping | 3 | 2.19 s | 2.32 s |
| Per-process CPU | 3 | 6.44 s | 5.69 s |
| Project grouping with process collection | 3 | 6.41 s | 2.74 s |
| Docker audit | 3 | 2.60 s | 3.21 s |
| Docker storage | 3 | 13.36 s | 11.96 s |
| Quick diagnostics | 5 | 2.92 s | 2.74 s |
| Deep diagnostics | 3 | 17.38 s | 16.68 s |

With ancestry enabled, one native profile found 416 full parent-table reads taking 3.45 s. One Toolhelp snapshot replaced that fan-out. In the controlled profiles, collection with working set and ancestry fell from 5.25 s to 1.63 s, with 416 verified rows in both. The corresponding CPU sample fell from 8.02 s to 4.28 s, with 416 CPU samples in both. Attribution alone took 591 ms and 534 ms, with 21 resolved among 416 observed on both profiles. Required identity rechecks account for much of the remaining native cost. [Microsoft Toolhelp process snapshots](https://learn.microsoft.com/en-us/windows/win32/toolhelp/taking-a-snapshot-and-viewing-processes)

The direct Docker storage profiles spent 6.65 s and 5.42 s in the `df` child out of 6.81 s and 5.61 s total. These windows include command startup and engine response. Comparison runs reached 12–13 s. PortSweep retains the storage deadline and coverage. Deep enrichment now starts when its socket and process inputs settle and overlaps independent Docker work. In the profiled candidate, storage remained the longest provider at 6.66 s. The outer CLI deep run includes other work and showed a much larger end-to-end median. The two-second quick target was missed when the local Docker lifecycle source timed out under its existing short budget.

An additional Windows Docker Desktop stats request verified and sampled one running instance out of a visible 256-container listing. The CLI took 2.99 s end to end, with 1.31 s in the finite statistics request. The Docker audit median was higher in the three Phase F runs. PortSweep issues the same read projections and subprocess calls, so further matched trials on a stable daemon workload are needed before attributing that difference to the application.

At 5,000 synthetic bindings, the Network table still mounted 100 rows. Median search/repaint went from 16.5 ms to 11.8 ms and sort/repaint from 55.9 ms to 36.9 ms in the controlled profiling run. Protection label calculation was 0.76 s of the 2.11 s total across 16 profiled paints; the per-inventory display cache removed repeated work without changing management checks. Retain the remaining sort, projection and rendering costs in Phase G comparisons.

The three-run matched Network medians were 268→257 ms to first sample and 213→198 ms for refresh. Paused Network RSS was 53.7→54.2 MiB, with 2.81→1.25% of one logical CPU across five-second sampling windows. One expanded Overview trace showed host evidence at 446→464 ms and Docker settled at 1.53→1.42 s. Paused Overview used 63.25→63.89 MiB and active collection peaked at 66.58→66.29 MiB. The candidate deep capture used one scheduled job, 32 process threads at peak versus 22 before it, and four observed child processes. Its cancelled job unwound in 56 ms in this trace. Windows ConPTY independently measured 2.2–30.8 ms key-to-frame transitions during four controlled deep runs.

## Stability and release gates

Phase F includes mixed navigation, large synthetic inventory, refresh coalescing, pause/resume, storage and diagnostic work, cancellation, timeout, pool exhaustion, stale and malformed deliveries, and quitting during resource reads. The Linux installed-wheel PTY and native Windows ConPTY exercise terminal restoration independently of Textual's headless driver.

| Local environment | Result |
| --- | --- |
| Native Windows 11, Python 3.12.3 | 592 passed, 9 documented platform/capability skips. Native tests include disposable listeners and the Toolhelp parent snapshot. The ConPTY walkthrough covered all eight views and resize, with four additional startup, navigation and exit sessions. |
| Non-root Linux Docker on WSL2, Python 3.12.16, kernel 5.15.167.4 | 578 passed, 23 documented skips. The installed-wheel PTY exercised navigation, resize, diagnostic cancellation and terminal restoration. The native daemon socket was absent. Linux management refused a child without a verified user scope. |
| Native Linux host and macOS | A separate host/runtime is required. The local environment has Docker Desktop's WSL2 distribution and no native Linux or macOS target. |

The [platform matrix](PLATFORM_CAPABILITIES.md) distinguishes live, tested, partial, unsupported and pending behavior. Native Linux daemon and termination tests and fresh macOS CI evidence are separate from WSL2 tests. Dependency and archive records are produced locally under `reports/v030-phase-f/`.

The five-minute SQLite run exercised the real dashboard history loader while a separate task recorded synthetic sessions. It completed 142 cycles and closed all 286 connections. The database grew from 72 KiB to 332 KiB as intended, the view reported partial coverage at its 500-row cap, and no extra file remained in the state directory at a sample. The temporary directory was removed on exit.

| Classification | Gate |
| --- | --- |
| Explicit owner acceptance | Standalone Windows Terminal on a regular account. Review usability and the existing confirmation on a disposable listener. |
| Release blocking | Exact release-candidate CI on required platforms, reviewed final package version and artifacts, release-workflow version alignment, byte-for-byte integrity, and approved PyPI environment and tag rules. |
| Documented platform limitation | Phase F has no native Linux daemon, native Linux termination or macOS live verification. Keep the runtime guards and platform disclaimers. |
| Non-blocking improvement | Lower daemon-imposed Docker storage latency and gather more tail-latency and prolonged real-workload samples. |
| Deferred future-version work | Project lifecycle execution, background sessions, remote management and cleanup automation remain outside v0.3.0. |

### Completed mixed dashboard soak

The exact Phase E dashboard and the Phase F dashboard each completed a 30-minute headless Windows run. Each cycle resized and navigated through the workspace, repeated a Network refresh, finished an independently timed Storage sample and cancelled a requested Deep diagnostic. The fixture switches between ordinary and 5,000-binding inventories. A separately scheduled test exercises three ordinary read slots, one authorized slot and the exclusive diagnostic lane.

| Measurement | Phase E | Phase F |
| --- | ---: | ---: |
| Elapsed seconds / mixed cycles | 1801.39 / 260 | 1802.27 / 262 |
| Cycles sampled at 5,000 bindings | 86 | 87 |
| Working set, start / peak / exit | 50.93 / 60.86 / 57.06 MiB | 49.41 / 61.47 / 56.20 MiB |
| Private memory, warmed early / late median | 48.13 / 49.53 MiB | 48.52 / 50.35 MiB |
| CPU average, one logical core | 10.49% | 7.72% |
| Process threads, start / peak / exit | 10 / 28 / 21 | 10 / 27 / 21 |
| Process handles, start / peak / exit | 227 / 299 / 280 | 238 / 306 / 287 |
| Sampled active jobs / child processes | 1 / 0 | 1 / 0 |
| Retained sources / trend points | 5 / 48 | 5 / 48 |
| Database bytes, start / exit; peak task temp files | 73728 / 73728; 1 | 73728 / 73728; 1 |
| Dashboard driver shutdown | 62.00 ms | 63.00 ms |

The CPU numbers include the scripted driver. Child-process counts are for the synthetic fixture. Actual diagnostic child counts and cancellation are measured separately above. The warmed working-set and handle samples remained within the observed ranges, with a small increase in warmed private memory. These sessions establish bounded behavior for this tested workload. Continuous 60-minute and longer live-workload tests were outside this run. Task-owned data and disposable listeners were removed by their harnesses. The run used the existing Docker image, created only temporary test containers and kept the workstation's existing containers, images and volumes intact.

**Recommendation.** GO for Phase G engineering after owner approval. NO-GO for public release until standalone owner acceptance, exact-source hosted CI, and the protected publication and final-version artifact gates are satisfied.

## Supply chain and artifacts

The core requirements remain psutil and Rich. The optional dashboard uses Textual `>=8.2.8,<9`. The Python floor is 3.11, with setuptools as the build backend and Build, pytest, Ruff, and Twine in the development extra. psutil is BSD-3-Clause, Rich and Textual are MIT, and the tooling and transitive packages ship separately under their upstream notices. The wheel contains the PortSweep MIT license and imports dependencies at runtime. No third-party packages are vendored.

On December 15, 2026, pip-audit 2.10.1 queried the PyPI feed backed by the Python Packaging Advisory Database. The installed reference set contained 38 package versions without known advisories in that scan. A separate strict scan checked the declared psutil, Rich, Textual and setuptools floors and returned no known advisories. These scans cover public Python package versions. They leave OS packages, the Docker engine, CPython and bundled SQLite patch levels to their platform maintainers. Gitleaks 8.30.1 scanned reachable Git history with redaction. Source and artifact checks complement advisory matching. [PyPA advisory database](https://github.com/pypa/advisory-database)

An isolated offline core installation also passed with psutil 6.0.0 and Rich 13.0.0, including `scan`, system memory and quick host diagnostics. Local validation runs Python 3.12. Hosted jobs cover the repository's Python 3.11 through 3.14 matrix after approval.

CI uses pinned action commits, read-only default repository permissions and checkout without persisted credentials. GitHub's public API resolved all five action pins to the expected full SHA. The publish job receives OIDC only after a verifier checks the approved SHA, successful exact-head main CI, and both artifact digests. Phase F leaves the v0.2.0 workflow version in place. Phase G must review the new version and the live `pypi` tag restriction, reviewer policy and pending/registered Trusted Publisher before dispatch. Environment configuration and hosted runs are approval-gated. The public `main` and both annotated release refs matched the approved baseline. Both stable versions on PyPI returned the approved wheel and sdist hashes with unyanked status.

## Standalone Windows Terminal owner acceptance

Open Windows Terminal as your regular user and run the following from the PortSweep checkout.

```powershell
& .venv/Scripts/python.exe -m venv reports/phase-f-uat
& reports/phase-f-uat/Scripts/python.exe -m pip install --no-index --find-links reports/v020-phase-f/wheelhouse "reports/v030-phase-f/dist/portsweep-0.3.0.dev0-py3-none-any.whl[tui]"
& reports/phase-f-uat/Scripts/portsweep.exe top
```

1. Switch among `0` Overview, `1` Network, `6` Processes, `2` Projects, `3` Docker, `5` Storage, `7` Diagnostics and `4` History / Changes. Review available host measurements, unavailable metrics, and lower/side inspectors.
2. Search by process, PID and port. Sort and open details. Resize through 80×24, 100×30, 120×40, 160×50 and 200×60 while preserving focus and selection. Pause with `p`, request `r`, and resume. In Diagnostics request `d`, browse another view, return and press `x`.
3. Try `top --no-color`. Record Docker unavailability from a session that already has no Docker access, or use the controlled fixture below. Keep Docker Desktop and existing workloads in their current state.
4. Run `& reports/phase-f-uat/Scripts/python.exe examples/demo_windows.py` for the dry-run preview of its own disposable listener. Omit `--terminate` for acceptance without signaling. In a separate run of `examples/dashboard_demo.py`, use `1`, search `port:3000`, and inspect the exact impact via `k`. Type `yes` and confirm Enter in the input leaves the dialog open. Cancel with Escape. The dashboard demo disables signals.
5. Exit via `q` and Ctrl+C in separate launches, then start it again. Check that the prompt, cursor and alternate screen restore. Record the exact wheel and terminal version, layout and any remaining issue. Confirm standalone acceptance personally before release promotion.

The controlled Docker-unavailable demonstration loads only the checked-in synthetic fixture.

```powershell
& reports/phase-f-uat/Scripts/python.exe -c "import sys; sys.path.insert(0, 'examples'); from dashboard_demo import DemoDashboard, install_fixtures; install_fixtures()['docker_unavailable'] = True; DemoDashboard(None).run()"
```
