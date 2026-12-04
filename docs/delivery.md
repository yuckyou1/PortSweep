# Roadmap and release

## Implementation sequence

1. **Phase 1 — Windows inventory.** Delivered local socket discovery, PID-reuse-aware metadata, bind classification, tentative service hints, and the `scan`, `inspect`, and `doctor` commands. Verified standard-user Windows collection using owned sockets. Linux and macOS remain best effort.
2. **Phase 2 — Evidence and reporting.** Add foreground `watch`, explicit opt-in recording, SQLite migrations and retention, `history`, assessment rules, and JSON/CSV reporting. Validate thresholds against developer sessions and measure data volume before fixing the row cap.
3. **Phase 3 — Release validation.** Recheck the public package name, close platform evidence gaps or document unsupported modes, confirm privacy and usability with developer trials, and prepare release artifacts.

## Testing strategy

- Phase 1 tests cover both address families, wildcard and scoped IPv6, shared endpoints, PID reuse, disappearing processes, inaccessible fields, permission failures, process totals, service hints, command behavior, and hostile terminal text.
- Live tests create loopback TCP listeners and UDP bindings on ephemeral IPv4 and IPv6 ports. The wildcard check briefly binds an IPv4 UDP socket and sends or receives no traffic. Tests assert owned fixtures and treat unrelated host rows as variable. Compare Linux and macOS results against native tooling before claiming broader coverage.
- Phase 2 tests should use a fake clock and deterministic observations for short-lived TCP, unattributed activity, gaps, interrupted writes, insufficient coverage and UDP exclusion. Test SQLite migrations, rollback, lock contention and retention, and verify spreadsheet formula neutralization.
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

## MVP acceptance criteria

- A standard Windows user can discover owned IPv4 and IPv6 TCP listeners and UDP bindings and inspect their associated process details. Missing metadata, disappearing PIDs and duplicate-looking rows produce usable, correctly qualified results.
- Loopback, wildcard and specific-address IPv4/IPv6 cases render correctly. Non-loopback filtering reports bind scope and makes no external reachability or vulnerability claims. Process memory totals count each verified instance once.
- A foreground watch with recording disabled leaves no history files. Recorded watches survive reopening with committed observations, coverage and gaps intact. Candidate output shows the evidence and is suppressed when the coverage policy fails.
- JSON and CSV schemas, empty-result metadata and redaction pass fixtures. Inspection and recorded outputs exclude command lines, environment values, credentials, payloads and peer endpoints. Repeatable local tests confirm the CLI creates no probe connections or host changes.
- `doctor` and documentation agree with observed permissions and platform support. Public platform claims match tested standard-user capabilities.

## GitHub and PyPI release strategy

Phase 1 remains local. Before a public release, repeat the exact-name PyPI check and use the official repository URL to distinguish unrelated namesakes. Enable private vulnerability reporting and make CI checks required on the default branch when repository settings permit.

Build a wheel and sdist from a reviewed release commit. Run strict metadata validation and install the resulting artifacts in clean environments to smoke-test both CLI entry points. Review artifact contents for unintended files and record checksums. Rehearse the publish-and-install path with TestPyPI on explicit approval. Use GitHub Releases with a matching version tag and changelog. For production PyPI, use a dedicated GitHub environment with review and PyPI Trusted Publishing via OIDC. Give identity-token permission only to that job and publish the same verified artifacts. Start public development releases only after the MVP acceptance gates are met. [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/)
