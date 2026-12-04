# Roadmap and release

## Implementation sequence

1. **Phase 1 — Windows inventory.** Delivered local socket discovery, PID-reuse-aware metadata, bind classification, tentative service hints, and the `scan`, `inspect`, and `doctor` commands. Verified standard-user Windows collection using owned sockets. Linux and macOS remain best effort.
2. **Phase 2 — Monitoring and history.** Add foreground `watch`, conservative TCP attribution, explicit opt-in SQLite recording, `history`, and previewed manual pruning.
3. **Phase 3 — Review and reporting.** Add verified, single-session review findings and versioned redacted JSON/CSV reports. Developer trials, cross-platform validation and naming checks remain public release gates.
4. **Phase 4 — Explicit cleanup.** Deliver current-owner impact previews, handle-bound authorization, native Windows process management, and independent post-action verification. Review suggestions alone never authorize an action.
5. **Phase 5 — Release hardening.** Validate Linux management on supported live hosts, run hosted compatibility checks, and exercise process restarts, partial visibility, and multi-target cleanup under load. Complete public naming and artifact review before release.

## Testing strategy

- Phase 1 tests cover both address families, wildcard and scoped IPv6, shared endpoints, PID reuse, disappearing processes, inaccessible fields, permission failures, process totals, service hints, command behavior, and hostile terminal text.
- Live tests create loopback TCP listeners and UDP bindings on ephemeral IPv4 and IPv6 ports. The wildcard check briefly binds an IPv4 UDP socket and sends or receives no traffic. Tests assert owned fixtures and treat unrelated host rows as variable. Compare Linux and macOS results against native tooling before claiming broader coverage.
- Phase 2 uses a fake clock for missed slots, overrun, wall-clock changes, interruptions, and failures. SQLite tests cover schema migrations, rollback, concurrent access, corruption, capacity and confirmed pruning. Live Windows tests hold temporary loopback TCP connections and UDP binds, restart a controlled listener, and query recorded history from separate CLI invocations.
- Run Ruff, pytest, CLI smoke checks, wheel and sdist builds, and strict metadata checks in CI on Windows, Ubuntu and macOS with Python 3.11 and 3.14. Use explicit capability skips for genuinely unavailable host features and retain a supported Windows standard-user integration gate.

## Phase 1 performance

Measured on Windows 11 build 26300, AMD64, 16 logical CPUs, 15.7 GiB RAM, Python 3.12.3 and psutil 7.2.2, using a standard user token. The desktop had 159–161 distinct observed rows during collector measurements. There were 12 samples per measurement. Fresh CLI timing includes a new Python process, imports, collection, rendering to a null sink and process exit.

| Measurement | Median | Observed range |
| --- | ---: | ---: |
| Collector in an already running process | 696 ms | 476–1,153 ms |
| Fresh CLI scan | 1,510 ms | 1,125–2,742 ms |
| Fresh CLI peak Windows working set | 28.4 MiB | 28.1–28.9 MiB |
| Fresh Python with psutil memory measurement only | 16.8 MiB | 16.6–16.9 MiB |

The median peak difference against that baseline was 11.6 MiB. These are observations from one workstation. Process access costs and system load affect the result.

## Phase 2 performance

The Windows 11 build 26300 workstation had 16 logical CPUs and 15.7 GiB of RAM, running Python 3.12.3 and psutil 7.2.2. A 120-second foreground watch sampled every two seconds, rendered its views to a null sink, and recorded in a disposable database. It collected 60 usable samples, with 155–165 visible endpoints per sample, zero failed reads, and zero skipped slots. These are measurements on one workstation.

| Metric | Median | Observed range |
| --- | ---: | ---: |
| Collector | 336 ms | 203–750 ms |
| SQLite sample commit | 10.52 ms | 4.38–17.79 ms |
| Start offset from scheduled slot | 0 ms | 0–15 ms |
| Sampled RSS | 28.82 MiB | 27.89–29.15 MiB |

Peak working set was 32.23 MiB, with 26.51 MiB RSS before the watch. It used 20.23 CPU-seconds, an average of 16.9% of one logical CPU. The main database grew from 56 KiB to 356 KiB for 9,422 endpoint observations. The measured increase was 300 KiB, or 5 KiB per poll on this workload. Database growth depends on the interval, endpoint count, churn, and index page use. The configured main database cap is 64 MiB.

## Phase 3 before and after

Measured with the same Windows 11 workstation and Python 3.12.3 / psutil 7.2.2 setup as Phase 2. The fixed fixture recorded 160 bindings and 40 verified processes over 50 samples, repeated three times. The live tests each ran for 26 seconds with recording and Rich output directed to a null sink. Visible endpoint counts varied with the host.

| Fixed workload | Before | After |
| --- | ---: | ---: |
| Median SQLite sample write, 150 samples | 9.03 ms | 4.14 ms |
| Median history aggregation, three runs | 21.23 ms | 12.60 ms |
| SQLite `execute` calls across three profiled steady-state sample writes | 1,683 | 603 plus 3 `executemany` calls |

The storage path now checks for existing identities inside the write transaction, then batches observation inserts. History avoids a redundant endpoint join while retaining the indexed port filter. Per-sample process verification and one socket-table read remain in place.

| Live workload | Before, 2 s | After, 2 s | Before, 5 s | After, 5 s |
| --- | ---: | ---: | ---: | ---: |
| Usable samples, zero failures or skips in all runs | 13 | 13 | 6 | 6 |
| Median visible endpoints | 154 | 158 | 152 | 160 |
| Median collection | 375 ms | 422 ms | 344 ms | 437.5 ms |
| Median SQLite write | 7.40 ms | 8.31 ms | 7.29 ms | 8.05 ms |
| Median rendering | 5.83 ms | 8.20 ms | 6.21 ms | 7.88 ms |
| Average CPU, fraction of one logical core | 19.0% | 20.4% | 9.0% | 10.2% |
| Peak working set | 29.16 MiB | 29.68 MiB | 29.23 MiB | 29.68 MiB |
| Main database growth | 76 KiB | 80 KiB | 44 KiB | 44 KiB |

The fixed workload got faster. The short live runs show no end-to-end improvement, and collection remained the largest measured cost. Five-second polling reduced CPU and database growth with fewer opportunities to observe short connections. The default remains two seconds to preserve observation frequency and existing behavior.

## Phase 4 action timing

Seven disposable children, each with one TCP loopback listener and one UDP loopback binding, were created for the Windows 11 build 26300 benchmark. The host used Python 3.12.3, 16 logical CPUs, and a standard user token. The socket tables contained 166–168 visible endpoints. The first snapshot, pre-action snapshot, and post-action snapshot were all retained. Trials alternated the equivalent Windows normal and force modes and confirmed exit and requested TCP release in all seven runs. Timings exclude user input, history lookups, and CLI startup.

| Stage | Median | Observed range |
| --- | ---: | ---: |
| Initial inventory | 398 ms | 362–715 ms |
| Inventory, plan, and initial handle protections | 623 ms | 533–947 ms |
| Re-check, termination, and verified outcome | 1,063 ms | 953–1,375 ms |
| Exit wait and post-action inventory, included above | 407 ms | 375–625 ms |
| Total measured workflow | 1,700 ms | 1,502–2,096 ms |

## Acceptance criteria

- A standard Windows user can discover owned IPv4 and IPv6 TCP listeners and UDP bindings and inspect their associated process details. Missing metadata, disappearing PIDs and duplicate-looking rows produce usable, correctly qualified results.
- Loopback, wildcard and specific-address IPv4/IPv6 cases render correctly. Non-loopback filtering reports bind scope and makes no external reachability or vulnerability claims. Process memory totals count each verified instance once.
- A foreground watch with recording disabled leaves no history files. Recorded watches survive reopening with committed observations, coverage and gaps intact. A failed sample supplies no evidence of inactivity.
- Storage reads never initialize a database. Pruning previews selected records and requires confirmation. Inspection and recorded outputs exclude command lines, environment values, credentials, payloads and peer endpoints. Recorded rows also exclude executable paths, usernames and RSS.
- Review suggestions expose their single-session evidence and are suppressed when coverage is inadequate. JSON and CSV pass schema, redaction, spreadsheet-safety, and exclusive-output tests.
- Management actions require individual authorization, reverify the exact live owner and footprint, and distinguish process exit from port release. Windows integration exercises only disposable local listeners. Protected process test fixtures are synthetic.
- `doctor` and documentation agree with observed permissions and platform support. Public platform claims match tested standard-user capabilities.

## GitHub and PyPI release strategy

Phase 4 remains local and uses the existing 0.1.0 development version. Before a public release, repeat the exact-name PyPI check and use the official repository URL to distinguish unrelated namesakes. Enable private vulnerability reporting and make CI checks required on the default branch when repository settings permit.

Build a wheel and sdist from a reviewed release commit. Run strict metadata validation and install the resulting artifacts in clean environments to smoke-test both CLI entry points. Review artifact contents for unintended files and record checksums. Rehearse the publish-and-install path with TestPyPI on explicit approval. Use GitHub Releases with a matching version tag and changelog. For production PyPI, use a dedicated GitHub environment with review and PyPI Trusted Publishing via OIDC. Give identity-token permission only to that job and publish the same verified artifacts. Start public development releases only after the MVP acceptance gates are met. [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/)
