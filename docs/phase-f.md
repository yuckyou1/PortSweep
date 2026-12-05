# Phase F stabilization and release validation

Phase F validated development version `0.2.0.dev0` from `develop/v0.2.0`. The work addressed authorization, local metadata validation and management performance. The candidate keeps two required runtime dependencies and loads Textual only for the optional dashboard.

## Baseline and freeze

- The reviewed Phase E baseline was `aefc106558487407b8db388622237617b9354725`. The pre-change Windows run passed **408 tests**, with 4 documented skips. Phase E recorded 395 passed and 17 skipped in non-root Docker on WSL2. Its Windows headless dashboard reference was 623 ms to usable inventory and 44.8 MiB RSS.
- The local and remote stable `main` refer to `9d197dbf2a487a7036e9cdf64f45c61889d00a16`. The annotated `v0.1.0` tag object is `f2d07a722e79de641c5646eb85bae3093e8a5161` and points to `5a09cc261f8a3eaf42a1dfa51262bdfcc609658d`. PyPI v0.1.0 still lists the wheel SHA-256 `2177c594363f40a0038ef4fa50a5e654028225131fdb97a0e5b9a456917ccb5a` and source SHA-256 `954ba06375456a151d8c18b58194755750c17a5436ac2290e6b0c708f96c2831`. [Stable GitHub release](https://github.com/yuckyou1/PortSweep/releases/tag/v0.1.0) · [Stable PyPI files](https://pypi.org/project/portsweep/0.1.0/#files)
- Review gates covered CLI, architecture and management contracts, native and synthetic integration, sustained dashboard and monitoring tests, storage pressure, offline installation, upgrade from the published wheel, dependency review, package contents and the hosted workflow definition. All work stayed on the development branch.

## Architecture and defect register

The review traced CLI dispatch through inventory, verified process identity, grouped output, passive conflict assessment, independent project and Docker enrichment, monitoring and snapshot transactions, coverage-aware changes, report serialization, and dashboard refresh and action workers. CLI and dashboard share the inventory, diff and management engines. Authorization stays with management. Optional enrichment is scheduled separately and remains display evidence. `free --suggest` is the passive candidate-port interface. The full CLI and its nested commands were checked against the [CLI reference](cli.md), including their intentional differences in exit statuses, redaction, terminal behavior and platform restrictions.

| Severity | Finding | Resolution and evidence |
| --- | --- | --- |
| P2 | A delayed dashboard impact worker could present a modal after Escape or after search gained focus. A newly replaced frame could look unchanged when the wall clock supplied the same timestamp. The subsequent action still required consent and engine checks. | Invalidate the pending preview on dismissal or focus change. Discard outdated worker results and expire them before display. Compare frame replacement independently of timestamp. Delayed-worker and stale-authorization regressions cover these conditions. |
| P2 | Revalidating many requested bindings repeatedly scanned the target's footprint. The 5,000-binding fixture took over four seconds in the baseline. | Index requests and socket overlap by protocol, port and address characteristics. Preserve wildcard, shared-owner and ambiguity checks. Native confirmation and post-action behavior use the same engine. |
| P2 | Duplicate Docker IDs and oversized individual metadata could produce misleading attribution from daemon output that fit the byte cap. | Reject malformed records conservatively. Tests exercise duplicated IDs and oversized identity, project and other string fields within the subprocess limit. |
| P2 | SQLite could return malformed stored snapshot summary fields before the reader validated the snapshot payload. | Validate the summary before rendering, inspection or deletion. A shared-page-budget regression also verifies rollback and preservation of committed history and snapshots after a full-database failure. |
| P3 | The bottom keyboard legend can wrap at 80 × 24. | The selection, preview and confirm/cancel controls stayed legible in the captured terminal. Enter opens full details and `?` displays the controls. |

No P0 or P1 defects were confirmed in the exercised environments. Native Linux management, macOS runtime behavior, hosted CI for this exact development head and standalone Windows Terminal acceptance remain separate validation gates.

## Management and authorization audit

The threat model includes PID reuse, exit and replacement, endpoint reassignment, shared or unresolved ownership, stale inventory and preview, incomplete privilege, misleading application names and executable metadata, protected infrastructure, delayed workers, rapid duplicate input and shutdown. `kill`, `free`, `cleanup` and `top` route through the shared plan, protection and native pinned-process path. The action rechecks process identity, owner and visible footprint, re-applies protected-process rules, and verifies process exit and endpoint state separately. A refreshed or expired preview, including the dashboard's 35-second deadline, can invalidate a pending action. `--yes` is explicit CLI authorization for an eligible target. `--force` selects the supported signal behavior. Both remain subject to mandatory checks. `free` and `cleanup` require interactive authorization for an action. [Management safety and exit behavior](management.md)

Regression coverage includes stale or replaced targets, shared ports, incomplete visibility, refresh during confirmation, changed privileges, capture failure, repeated activation, search focus, Escape, Ctrl+C, worker completion ordering, pinned handle closure and post-action restart or remaining bindings. Windows integration exercised cancellation and confirmed actions against disposable children. An additional standard-user example verified discovery, monitoring, dry-run, authorized termination and reported release. Live destructive tests used disposable processes exclusively.

The kernel does not offer an atomic transaction that combines inventory capture with signaling. PortSweep can pin the process instance and repeat checks, while socket ownership or visibility can still change in the interval before or after execution. A listener can restart or another process can acquire the same binding after verification. The scope is an explicitly authorized local process stop, with immediate data loss possible on Windows. Local files writable by the same user and a compromised local OS or Docker daemon are outside the trust boundary. [Management safety](management.md)

## Monitoring, storage and privacy

- Standard-user Windows `watch` ran **246.19 seconds** with a disposable listener. It recorded **120 samples**, observed the listener in **60 samples**, had **zero skipped slots** and exercised **41 planned listener state toggles** and **13 concurrent reads**. SQLite `integrity_check` passed. Regression cases exercised missed intervals, controlled collector failures, restarts, clock adjustments, churn, contention and partial visibility. Missing observations remain inconclusive.
- Verified schema 1 and 2 migration and preservation of recorded history, transaction rollback, corrupted or newer schema rejection, path and permission checks, transactional deletion, interrupted writes and competing writers. Exercised the 32-name cap, 5,000-row cap, 4 MiB capture cap, 16 MiB aggregate payload cap and 64 MiB SQLite page-budget configuration. A reduced page-budget fixture reproduced combined history and snapshot pressure deterministically. An inventory of 5,001 observations failed safely without saving a truncated snapshot. History pruning preserved named snapshots. [Storage limits and operations](storage.md)
- CLI and dashboard rendering use bounded, sanitized display data. Tests verify escaped control characters, markup and invalid metadata, formula-safe CSV and the redacted JSON paths. Process inspection can show local executable details to the operator. Default exports, snapshots and monitoring records exclude private executable paths, usernames and credentials. Command-line secrets, process environment and container environment or secrets are outside routine collection. [Report schema](report-schema.md) · [Security policy](../SECURITY.md)
- Docker endpoint verification rejects TCP, SSH and HTTP(S) overrides before daemon contact. Local Windows named pipes and verified peer Unix sockets stay within the existing allowlist. Timeout and output limits, context changes, untrusted executable paths and malformed responses are covered. Windows read-only Docker Desktop validation observed 56 mappings and 56 matching host bindings across two active Compose projects. The protection review identified 18 shared or protected process groups. A local endpoint could itself be a proxy, and metadata and live bindings provide context with separate confidence.
- Project context remains opt-in, bounded and inferential. Disposable listeners from separate roots using the same runtime were distinguishable in CLI and dashboard. Coverage exercised malformed and large manifests, repeated names, inaccessible or changing paths, symlinks, junctions, and malicious labels. Project and Docker evidence cannot confer management authority.
- Ordinary collection and dashboard operation use local information. Docker communication is limited to the verified endpoint. Textual's environment-driven integrations remain restricted. Installation and explicit advisory checks use package services separately.

## Final platform validation

| Environment | Results and limits |
| --- | --- |
| Windows 11, standard user, Python 3.12.3 | **416 passed, 4 skipped** in 134.14 s. Covered PowerShell, disposable IPv4/IPv6 and TCP/UDP, management, history, inference, snapshots and dashboard. Skips covered Linux Unix sockets, Linux mounts, POSIX file modes and unavailable Windows symlink creation. Windows reparse handling was exercised separately. |
| Native Windows ConPTY | Verified keys, search, inspection, impact preview cancellation, Unicode, no-color, 80 × 24 through 160 × 50, Ctrl+C and alternate-screen restoration. The harness used `TERM=xterm-256color`. Standalone Windows Terminal owner acceptance remains open. |
| Non-root Debian container in Docker Desktop on WSL2, Python 3.12.16 | **403 passed, 17 skipped** in 31.96 s. Skips were Windows-specific integration and platform fixtures. Used kernel `5.15.167.4-microsoft-standard-WSL2`, UID 1000, a read-only and network-isolated container with dropped capabilities, and `python:3.12-slim` digest `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`. Core and TUI wheel installs and a real PTY were exercised. Kernel pidfd support was present. PortSweep refused process management outside a verified native user scope and left the disposable target alive. |
| Native Linux or general-purpose WSL2 | No suitable installed environment was available. The only WSL distribution was Docker Desktop infrastructure. Existing conservative Linux restrictions remain. |
| macOS | No local runtime. psutil may deny system-wide socket enumeration to an unprivileged user. Native project-path, local Docker, named snapshot and process-management capability guards remain. Core and applicable TUI tests are prepared in hosted CI. |

Windows and Linux initially surfaced a setup error in the new 5,001-row regression. The test fixture was corrected and both complete suites were rerun. [Detailed platform capability matrix](platforms.md)

## Dashboard soak

The stabilized dashboard completed **1,801.875 seconds (30 min 1.875 s)** and **360 cycles** on standard-user Windows 11 with Textual 8.2.8. The harness cycled 100–5,000 synthetic endpoints, created and closed disposable loopback listeners, exercised search, sorting, view changes, pause/resume and all four terminal sizes, and cancelled inspection and impact dialogs. It injected collection failures and verified recovery. It used temporary SQLite state and asserted that an action could not signal a process.

| Measurement | Result |
| --- | --- |
| Dashboard-process RSS | 47.0 MiB at start, 92.0 MiB peak, 91.0 MiB after shutdown. Median RSS was 90.6 MiB at 5–10 minutes, 91.0 at 10–20 minutes and 91.2 at 20–30 minutes. |
| CPU | 531.0 CPU seconds, **29.5%** of one logical core over the repeated stress cycles. |
| Threads and handles | Threads 9 / 24 / 21 and handles 220 / 293 / 279 at start / peak / shutdown. |
| Workers and SQLite | Up to one outstanding dashboard job at sampled cycle boundaries, zero after shutdown. All **361** SQLite connections closed. The harness recorded **1,400** collector calls. |
| Refresh to applied UI | **41.1 ms median, 154.2 ms P95, 530.4 ms max** across sizes. At 5,000 rows, **81.5 ms median, 430.4 ms P95**. |
| Multi-action interaction work | **1.797 s median, 3.828 s P95** per cycle, including deliberate automated key sequences and waits. |
| Shutdown | **94 ms** from quit request through dashboard context exit. The reported RSS and OS resources include the surviving Python harness. |

RSS and handles stabilized after warm-up within the observation window. The optional two-hour run was outside the execution budget. To reproduce the run from an environment with the optional extra installed, create a disposable directory for the JSONL and run `python tools/soak_dashboard.py --seconds 1800 --output reports/phase-f-soak.jsonl`. [Soak harness](../tools/soak_dashboard.py)

## Performance

Paired installed-wheel measurements used Windows 11 build 26300, 16 logical CPUs, 15.7 GiB RAM, Python 3.12.3, psutil 7.2.2 and Rich 15.0.0. Each of five pairs launched fresh processes with warm filesystem caches, separate temporary state and a disposable local listener. Host activity and the concurrent soak introduced timing variance. Two preprocessing captures had 152 and 143 endpoints, both with partial visibility. Timings are median / nearest-rank P95 in milliseconds, with P95 the largest of five observations. RSS is the candidate's peak sampled process-tree RSS.

| Operation | Phase E median / P95 | Phase F median / P95 | Phase F RSS (MiB) |
| --- | ---: | ---: | ---: |
| Version startup | 1061 / 1431 | 1083 / 1321 | 30.9 |
| Help | 1138 / 1292 | 980 / 1409 | 31.0 |
| Scan | 1811 / 2200 | 1827 / 2363 | 34.0 |
| Grouped compact scan | 1719 / 2588 | 1786 / 1858 | 33.4 |
| Inspect | 1057 / 1183 | 856 / 2384 | 32.7 |
| Multi-port check | 1055 / 1661 | 986 / 1276 | 31.9 |
| Passive candidates | 705 / 801 | 699 / 865 | 32.7 |
| Projects | 1597 / 2313 | 1962 / 2160 | 33.7 |
| Docker | 2374 / 3734 | 3017 / 3382 | 63.9 |
| Save snapshot | 1648 / 3823 | 2145 / 3931 | 34.4 |
| Inspect snapshot | 1005 / 1156 | 829 / 1517 | 33.5 |
| Saved-to-saved diff | 781 / 1374 | 777 / 1865 | 33.4 |
| Saved-to-current diff | 1367 / 1468 | 961 / 1954 | 34.2 |
| JSON report | 1518 / 2459 | 2140 / 2309 | 33.0 |

Ordinary CLI commands ran in the core-only wheel environment and did not load Textual. Whole-process timings varied in both directions, including higher medians for Docker, projects, snapshot save and report. A controlled five-trial management preparation benchmark isolated the indexing fix on identical same-process TCP fixtures. Median / P95 in milliseconds were **1.032 / 1.157 → 0.302 / 0.422** for 100 bindings, **20.577 / 25.067 → 1.359 / 1.630** for 500, **101.942 / 123.086 → 3.466 / 5.342** for 1,000 and **4313.827 / 4883.150 → 27.590 / 34.854** for 5,000.

Paired CLI and dashboard harnesses run the builds from each build's Python environment. The CLI harness uses disposable state and reports aggregate timings without process names or addresses. The dashboard harness uses a live initial inventory and 100, 500, 1,000 and 5,000 synthetic endpoints for interaction samples. [CLI benchmark](../tools/benchmark_portsweep.py) · [Dashboard benchmark](../tools/benchmark_dashboard.py) · [Soak harness](../tools/soak_dashboard.py)

```console
python tools/benchmark_portsweep.py --baseline BASELINE_PYTHON --candidate CANDIDATE_PYTHON --trials 5
BASELINE_PYTHON -I tools/benchmark_dashboard.py
CANDIDATE_PYTHON -I tools/benchmark_dashboard.py
```

### Dashboard benchmark

The checked-in headless harness used Textual 8.2.8. Phase E → Phase F live samples showed **988 → 488 ms** to first inventory, **50.7 → 50.6 MiB** RSS, **3.1% → 3.6%** of one logical core while paused for six seconds, **14.8% → 16.7%** over ten seconds with four-second refreshes, and **15.5 → 10.2 ms** for shutdown. Live inventories contained 163 and 157 endpoints with the dashboard's `Available` coverage label. Initial imports took 1,707 and 915 ms respectively and were measured separately from startup after import.

Each synthetic size had one run per build. Each run performed eight repeated search, sort and filter paints. The candidate measured the following in milliseconds. View includes project dispatch with an empty synthetic context. Refresh includes applying and painting the synthetic inventory.

| Endpoints | First inventory | Search median / P95 | Sort median / P95 | Filter median / P95 | View / resize / refresh | RSS (MiB) | Exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 122 | 2.3 / 3.5 | 3.4 / 4.0 | 2.3 / 2.8 | 83 / 84 / 14 | 53.5 | 8 |
| 500 | 93 | 8.6 / 34.1 | 26.1 / 35.2 | 16.9 / 20.0 | 153 / 137 / 101 | 55.6 | 24 |
| 1,000 | 214 | 18.1 / 52.1 | 26.6 / 135.9 | 17.9 / 27.5 | 173 / 159 / 63 | 57.2 | 16 |
| 5,000 | 314 | 19.4 / 47.0 | 39.2 / 59.0 | 31.6 / 72.6 | 172 / 169 / 121 | 59.7 | 30 |

The candidate mounted at most 100 table rows. Some larger synthetic timings were slower in this pair. An earlier same-workload pair gave 5,000-row initial rendering **448 → 203 ms**, while this pair gave **89 → 314 ms**. Paint-only search and sort do not invoke Phase F's management, Docker or SQLite changes. The changing direction between pairs and the small number of runs preclude assigning the large-row differences to the candidate. Longer profiling on an otherwise idle host would give a more reliable comparison. Keep the four-second default based on the measured CPU and refresh costs. Project and Docker enrichment stays independent.

## Supply chain and installation

- The Windows resolved-environment audit covered **38 distributions** on 2026-12-05 at approximately 06:49 Nepal time with `pip-audit` 2.10.1 using the PyPI advisory service. It returned **zero known advisories**. The set included runtime psutil 7.2.2 and Rich 15.0.0, optional Textual 8.2.8 and its resolved transitives, test/build tooling (pytest 9.2.0, Ruff 0.17.6, build 1.6.1, Twine 7.0.0 and setuptools 84.2.1), and pip 26.3. Minimum psutil 6.0.0 and Rich 13.0.0 passed isolated core smoke tests, and metadata for those releases and Textual 8.2.8 showed no known advisory in the queried feed. The scan covers those versions and platform resolutions using available advisory data. [pip-audit](https://pypi.org/project/pip-audit/2.10.1/)
- Reviewed five pinned GitHub Action references against the upstream commits. `actionlint` 1.7.12 passed. CI uses read-only contents permissions and disables checkout credential persistence. Release publishing uses its separate protected workflow. The core matrix covers Windows, Ubuntu and macOS across Python 3.11–3.14. The optional matrix covers Python 3.11 on all three and 3.12–3.14 on Ubuntu. Its isolated advisory job checks the resolved development and optional stack. No hosted run was triggered. [CI workflow](../.github/workflows/ci.yml)
- Windows and non-root Linux offline wheel installation passed in fresh core and TUI environments. Windows isolated `pipx` 1.19.2 verified both variants, including uninstall and redirected TUI behavior. Console and module entry points passed from outside the source directory. Python 3.9 was rejected with the declared `>=3.11` requirement. Hosted validation remains outstanding for local Python versions other than 3.12 within the matrix.
- The published v0.1.0 wheel was checksum-verified and installed in an isolated environment. An actual `watch` recording created schema 2. Upgrading preserved history and redacted report output. A subsequent explicit snapshot save migrated to schema 3, which v0.1.0 correctly refused after downgrade. Keep a closed-database backup before writing with the development version if a downgrade is planned. [Upgrade harness](../tools/verify_upgrade.py) · [Storage backup and downgrade](storage.md)

### Validated development artifacts

Built from clean Git archive `85cf50180a82a58aee9e7e83f6ad2a802edf41a4` with `SOURCE_DATE_EPOCH=1796432701`. Baseline wheel and source sizes were 108,359 and 192,198 bytes. The wheel is byte-identical to the installed candidate from `5da71a7`; the source archive also contains the checked-in dashboard benchmark. The documentation-only evidence commit follows these builds.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `portsweep-0.2.0.dev0-py3-none-any.whl` | 108,685 | `7ada72abab80c2b012802058e6b4125a75972ef539e87e185c94fa1b37ccdc84` |
| `portsweep-0.2.0.dev0.tar.gz` | 203,538 | `9366e5dadb944281fcb7db74ce67ae85aa4a44bef616844dd89fc3e6d67a8c88` |

Strict Twine validation passed. The archives contain the declared MIT license, package metadata, console entry point and optional dependency declarations. The source distribution contains intended documentation, source, developer tools and regressions. Scans found no credentials, workstation paths, SQLite files, reports, executable payloads or large media in either archive.

## Visual acceptance and owner checklist

Actual PTY captures were reviewed at 80 × 24 (processes and impact), 100 × 30 (help), 120 × 40 (projects) and 160 × 50 (Docker). Review covered selection, keyboard hints, alignment and access to full details. Synthetic interaction tests covered loading, stale and error states, recovery and empty results. Native Windows ConPTY confirmed monochrome and screen restoration. The computer-use skill disallows controlling the standalone Windows Terminal app, so manual app acceptance remains open.

1. Open Windows Terminal with a standard-user PowerShell profile. From a development checkout with the TUI extra installed, run `python examples/dashboard_demo.py` for synthetic data.
2. Resize from 80 × 24 through 100 × 30, 120 × 40 and 160 × 50. Verify selected-row readability, arrows, `/` search, `?` help, `s` sort, views `1`–`4` and `p` pause/resume.
3. Open a synthetic row with Enter. Escape out, press `k` for the impact preview and cancel. Press Ctrl+C and verify that the PowerShell prompt, cursor and scrollback work normally. For a monochrome application check, launch `portsweep top --no-color`, inspect the visual hierarchy, and exit with Ctrl+C.

## Phase G gates

**CONDITIONAL GO for Phase G release validation. Public release remains gated on owner approval, hosted results for the reviewed SHA and standalone Windows Terminal acceptance.**

Use Phase G to complete owner-operated Windows Terminal acceptance and approve the exact development SHA for hosted validation. After approval, push only the development branch and inspect its associated run:

```console
git push -u origin develop/v0.2.0
gh run list --workflow ci.yml --branch develop/v0.2.0 --event push
gh run watch RUN_ID --exit-status
```

Check the recorded head SHA and every core, optional, packaging and advisory result. Use hosted macOS results to document exact capabilities and skips. Preserve native Linux management restrictions until a real user-scope environment is validated. After review, prepare the final version and candidate artifact hashes in a separate approved release operation. Update the version-specific workflow under review, preserve protected environment approval and OIDC, and retain the existing v0.1.0 tag and artifacts. Phase F did not activate credentials or publish anything.

| Local commit | Scope |
| --- | --- |
| `0900a54` | Dashboard preview cancellation and stale result handling |
| `b5e3fcc` | Docker and SQLite metadata validation and shared capacity regression |
| `b0d8802` | Management binding index and paired CLI benchmark |
| `ad2ed4a` | CI and advisory audit coverage |
| `b562854` | Isolated long soak and published-wheel migration harnesses |
| `5da71a7` | Oversized snapshot regression fixture correction |
| `85cf501` | Reproducible paired dashboard benchmark |
