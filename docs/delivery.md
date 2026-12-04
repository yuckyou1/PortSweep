# Roadmap and release

## Implementation sequence

1. **Phase 1 — Windows inventory.** Delivered local socket discovery, PID-reuse-aware metadata, bind classification, tentative service hints, and the `scan`, `inspect`, and `doctor` commands. Verified standard-user Windows collection using owned sockets. Linux and macOS remain best effort.
2. **Phase 2 — Monitoring and history.** Add foreground `watch`, conservative TCP attribution, explicit opt-in SQLite recording, `history`, and previewed manual pruning.
3. **Phase 3 — Review and reporting.** Use observed lifetime, endpoint visibility, positive TCP evidence, and coverage limits to produce explainable review suggestions. Validate the evidence rules in developer sessions and add redacted JSON and CSV reporting. Cross-platform validation and naming checks remain release gates.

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

## Acceptance criteria

- A standard Windows user can discover owned IPv4 and IPv6 TCP listeners and UDP bindings and inspect their associated process details. Missing metadata, disappearing PIDs and duplicate-looking rows produce usable, correctly qualified results.
- Loopback, wildcard and specific-address IPv4/IPv6 cases render correctly. Non-loopback filtering reports bind scope and makes no external reachability or vulnerability claims. Process memory totals count each verified instance once.
- A foreground watch with recording disabled leaves no history files. Recorded watches survive reopening with committed observations, coverage and gaps intact. A failed sample supplies no evidence of inactivity.
- Storage reads never initialize a database. Pruning previews selected records and requires confirmation. Inspection and recorded outputs exclude command lines, environment values, credentials, payloads and peer endpoints. Recorded rows also exclude executable paths, usernames and RSS.
- Phase 3 review suggestions must expose their evidence and be suppressed when coverage is inadequate. Phase 3 JSON and CSV export will require schema, redaction, and spreadsheet-safety tests.
- `doctor` and documentation agree with observed permissions and platform support. Public platform claims match tested standard-user capabilities.

## GitHub and PyPI release strategy

Phase 2 remains local and uses the existing 0.1.0 development version. Before a public release, repeat the exact-name PyPI check and use the official repository URL to distinguish unrelated namesakes. Enable private vulnerability reporting and make CI checks required on the default branch when repository settings permit.

Build a wheel and sdist from a reviewed release commit. Run strict metadata validation and install the resulting artifacts in clean environments to smoke-test both CLI entry points. Review artifact contents for unintended files and record checksums. Rehearse the publish-and-install path with TestPyPI on explicit approval. Use GitHub Releases with a matching version tag and changelog. For production PyPI, use a dedicated GitHub environment with review and PyPI Trusted Publishing via OIDC. Give identity-token permission only to that job and publish the same verified artifacts. Start public development releases only after the MVP acceptance gates are met. [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/)
