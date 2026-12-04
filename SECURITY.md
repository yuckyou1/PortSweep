# Security

PortSweep 0.1.0 is the published stable release. The `develop/v0.2.0` branch contains pre-release work.

Report vulnerabilities through [GitHub private vulnerability reporting](https://github.com/yuckyou1/PortSweep/security/advisories/new) when enabled. If the form is unavailable, ask the maintainers for a private contact channel through a public issue containing only that request.

Include the affected version or commit, OS, relevant permissions, and a minimal reproduction. Use synthetic data in place of real usernames, executable paths, addresses or history.

Opt-in local history contains timestamps, local bindings, process instance identities and names, and sampled activity flags. Keep history databases and rollback journals private. Unix modes are set when PortSweep creates the data directory and database. Windows inherits the profile directory's ACLs. Account compromise, administrator access, backups, and user-created copies are outside those protections. Pruning removes selected logical records. It does not guarantee forensic erasure.

History opens regular local files in a private directory on Unix. It rejects linked database files, linked sidecars, and linked or reparse-point application directories. A prune confirmation is tied to the file identity observed in its preview. Windows uses inherited ACLs and rejects explicit network or device paths. Keep the state location under a private, trusted parent and treat imported databases as untrusted.

Reports redact local addresses, PIDs, process names, and process creation timestamps by default. Usernames, executable paths, peer addresses, process arguments, and packet payloads are excluded even when local identifiers are enabled. Reports can still reveal ports, timings, and resource usage. Keep exports private as appropriate. CSV text is guarded against spreadsheet formulas, and terminal views escape control characters.

PortSweep reads native process name and executable metadata without psutil's command-line fallback. Unavailable native fields stay unavailable.

Opt-in project attribution checks an identity-verified working directory and marker file types on a bounded local path. It excludes marker contents. Project names and paths stay out of default JSON, existing reports, and history. Terminal paths require `--show-paths`.

Optional Docker context uses an approved local endpoint and a limited container listing. The daemon-facing subprocess uses isolated configuration and bounded output. PortSweep excludes container environment variables, argument strings, secret values, and registry credentials. Docker metadata stays out of existing reports and history. Shared backend protection remains independent of mapping availability.

Grouped scan is read-only. It uses verified PID and creation time for its groups, with separate entries for unresolved owners. Process name, RSS, and development filters require verified process evidence. A numeric PID returned by the OS can still match the display filter when identity verification fails. The resulting view provides no authorization for process management.

Named snapshots store exact local binding addresses, names supplied to `snapshot save`, and minimal verified process and boot context in the per-user SQLite database. They exclude process arguments, environments, credentials, account names, executable paths, project paths, and Docker metadata. Snapshot and diff JSON redact local identifiers. Terminal inspection can display local data. A historical identity carries no management authority. Delete previews bind authorization to both the database file and the snapshot ID. [Local storage and limitations](docs/storage.md)

The optional dashboard renders untrusted process and local context strings as literal text. It can show private local identifiers on the screen, so use the synthetic demo for public captures. The native terminal driver ignores Textual's custom driver, developer logging, automatic screenshots, and automatic input settings. Project and Docker work stays opt-in and uses the same filesystem and local endpoint verification as the CLI. The impact dialog expires and releases its eligibility-check handle while waiting for input. Authorization uses a fresh pin and the existing ownership, impact, and protection checks. [Dashboard safety](docs/management.md#dashboard-preview-and-authorization)

Process termination is isolated to `kill` and interactive `cleanup`. A current local endpoint, an unambiguous selected owner, and a stable process handle are required. Checks cover PortSweep itself, its ancestors, OS protection and ownership, service ownership, and known shared infrastructure. These checks cannot establish application dependencies or guarantee service classification. Windows termination may cause immediate data loss. The action is abandoned if revalidation changes the authorized identity or footprint. A post-action socket snapshot confirms only what is visible at that time.

PortSweep writes no cleanup action log and does not modify monitoring history during cleanup. Report authorization, identity-reuse, or protection bypass issues privately.

See the [Phase 5 security audit](docs/security-audit.md) for findings, tests, reviewed boundaries, and residual risk.
