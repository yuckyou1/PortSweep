# Roadmap and release

## Implementation sequence

1. **Phase 1 — Windows inventory.** Implement the psutil collector, normalized model, PID-safe best-effort metadata, Rich tables, `scan`, `inspect`, `doctor`, and the non-loopback filter. Add dev-service hints and exercise the collector on Linux and macOS to establish coverage limits. Start with the psutil backend and prototype the macOS unprivileged fallback only after the Windows inventory works.
2. **Phase 2 — Evidence and reporting.** Add foreground `watch`, explicit opt-in recording, SQLite migrations and retention, `history`, assessment rules, and JSON/CSV reporting. Validate thresholds against developer sessions and measure data volume before fixing the row cap.
3. **Phase 3 — Release validation.** Resolve naming, close platform evidence gaps or document unsupported modes, confirm privacy and usability with developer trials, and prepare release artifacts.

## Testing strategy

- Unit-test fake collector rows across address families, wildcard and scoped IPv6, shared endpoints, PID reuse, disappearing processes, inaccessible fields, permission failures and stable process totals. Test defensive rendering and CSV spreadsheet behavior with hostile process names.
- Use loopback TCP listen/accept and UDP bind fixtures on OS-assigned ports. Run as a regular user where practical. Assert presence of owned fixtures and treat unrelated host rows as variable. Compare representative results manually against Windows netstat or TCPView, Linux ss, and macOS lsof. Confirm Linux restricted visibility and macOS unprivileged behavior explicitly.
- Drive watch tests with a fake clock and deterministic observations. Cover short-lived TCP missed between polls, unattributed activity, gaps, interrupted writes, insufficient coverage and UDP exclusion. Test SQLite migration, transactional rollback, lock contention, retention and read-only history with temporary databases.
- Run Ruff, pytest, CLI smoke checks, wheel and sdist builds, and strict metadata checks in CI on Windows, Ubuntu and macOS with Python 3.11 and 3.14. Use explicit capability skips for genuinely unavailable host features and retain a supported Windows standard-user integration gate.

## MVP acceptance criteria

- A standard Windows user can discover owned IPv4 and IPv6 TCP listeners and UDP bindings and inspect their associated process details. Missing metadata, disappearing PIDs and duplicate-looking rows produce usable, correctly qualified results.
- Loopback, wildcard and specific-address IPv4/IPv6 cases render correctly. Non-loopback filtering reports bind scope and makes no external reachability or vulnerability claims. Process memory totals count each verified instance once.
- A foreground watch with recording disabled leaves no history files. Recorded watches survive reopening with committed observations, coverage and gaps intact. Candidate output shows the evidence and is suppressed when the coverage policy fails.
- JSON and CSV schemas, empty-result metadata and redaction pass fixtures. Inspection and recorded outputs exclude command lines, environment values, credentials, payloads and peer endpoints. Repeatable local tests confirm the CLI creates no probe connections or host changes.
- `doctor` and documentation agree with observed permissions and platform support. Public platform claims match tested standard-user capabilities.

## GitHub and PyPI release strategy

Keep Phase 0 local. Before a public release, resolve the brand collision and repeat the exact-name PyPI check. Enable private vulnerability reporting and make CI checks required on the default branch when repository settings permit.

Build a wheel and sdist from a reviewed release commit. Run strict metadata validation and install the resulting artifacts in clean environments to smoke-test both CLI entry points. Review artifact contents for unintended files and record checksums. Rehearse the publish-and-install path with TestPyPI on explicit approval. Use GitHub Releases with a matching version tag and changelog. For production PyPI, use a dedicated GitHub environment with review and PyPI Trusted Publishing via OIDC. Give identity-token permission only to that job and publish the same verified artifacts. Start public development releases only after the MVP acceptance gates are met. [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/)
