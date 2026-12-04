# PortSweep 0.1.0 security audit

Phase 5 reviewed the CLI authorization paths, process-handle adapters, ownership and endpoint fingerprints, timeouts, review and monitoring code, SQLite migrations and pruning, report creation, terminal and CSV output, dependencies, archives, and CI. Tests use synthetic inputs and dedicated disposable processes. This is a source and validation review for this candidate, not a guarantee that every vulnerability has been found.

| Finding | Severity | Evidence and remediation |
| --- | --- | --- |
| Build dependency floor admitted vulnerable setuptools releases | High upstream | An audit of 77.0.3 reported the three distinct advisories linked below. The build floor is now 84.2.1, and that tested version audited clean. [PYSEC-2025-49](https://osv.dev/vulnerability/PYSEC-2025-49) · [PYSEC-2026-3447](https://osv.dev/vulnerability/PYSEC-2026-3447) · [GHSA-xmj3-9gf7-h52w](https://github.com/advisories/GHSA-xmj3-9gf7-h52w) |
| Old pip bootstrap in the Windows development environment | Build-tool exposure | pip-audit reported six distinct advisory IDs for pip 24.0. Workspace environments now use pip 26.3 and the rerun reported no known vulnerabilities. CI and the clean-install harness use that tested bootstrap. |
| Long-option abbreviations could authorize a destructive action | Medium | Added parser regressions for abbreviated authorization flags on `kill` and `storage prune`. Exact long option names are required across the entire parser tree. |
| Prune authorization could be accepted on a replacement database | Medium | A disposable fixture puts an identically shaped database at the previewed path and verifies that the previous authorization is rejected. The preview now binds the subsequent write to the original file identity. |
| History opened linked sidecars and accepted nonprivate Unix directories | Medium | Disposable fixtures verify rejection of hardlinks and nonprivate Unix storage without modifying the sentinel file. The application directory, database, and SQLite sidecars are checked before access. Read connections also set SQLite query-only mode. |
| Redirected watch could emit cursor controls under forced color | Low | The Linux regression showed Rich emitting cursor actions into captured output. Live rendering now requires an actual output terminal. Management and prune prompts require terminal input and output. |
| Imported history could carry terminal controls in display fields | Low | A temporary history fixture verifies that a control character in a stored PID field is emitted as escaped text. Timestamp rendering also handles invalid values. |
| Explicit Windows network or device output paths were not uniformly rejected | Low | Pure-path tests cover network, device, reserved, stream, and drive-relative destinations without performing any network I/O. Reports still create files exclusively. |

No unresolved critical or high-severity finding was identified within this review after the build dependency fix. pip-audit 2.10.1 reported no known vulnerabilities for the tested Windows runtime, development and updated bootstrap environment, or its separate build and audit tool environment. PortSweep itself was skipped by the package database because 0.1.0 is unpublished. Its source was reviewed separately. The Linux runtime wheel dependencies are psutil, Rich, and Rich's markdown-it-py, mdurl, and Pygments closure. These audited versions are not a guarantee about future resolver choices or OS and CPython vulnerabilities.

## Residual risk

- A pinned handle prevents PID reuse from redirecting an action after pinning. Socket enumeration, policy checks, and termination are separate, so a listener may change or restart between observations. Timeout and port visibility are reported independently of authorization.
- Visible Windows service enumeration can omit protected entries. The separate token, session, kernel protection, path, and ancestry checks reduce the risk. Process names and review evidence cannot establish process safety.
- Linux visibility remains partial. Container tests verified guarded refusals and kernel pidfd behavior on owned fixtures. Native Linux user-scope termination remains unverified. macOS management stays blocked.
- A process with the same account's filesystem privileges can still race a path check or alter history. SQLite uses a trusted private parent, bound values, application ID checks, transactional migration, and disabled trusted-schema functions. Treat copied databases and exported files as sensitive. Windows uses inherited ACLs. Mapped drives or mounts are outside the path-spelling checks.
- Sampling can miss brief connections. PortSweep verifies only currently observable bindings. No cleanup action is inferred from history alone.

See the [platform validation](platforms.md) and [release checklist](release.md) for publication gates. Report new security findings privately via [SECURITY.md](../SECURITY.md).
