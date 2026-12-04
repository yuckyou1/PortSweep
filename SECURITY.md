# Security

PortSweep 0.1.0 is a local development build. Public release support starts with a published release.

Report vulnerabilities through [GitHub private vulnerability reporting](https://github.com/yuckyou1/PortSweep/security/advisories/new) when enabled. If the form is unavailable, ask the maintainers for a private contact channel through a public issue containing only that request.

Include the affected version or commit, OS, relevant permissions, and a minimal reproduction. Use synthetic data in place of real usernames, executable paths, addresses or history.

Opt-in local history contains timestamps, local bindings, process instance identities and names, and sampled activity flags. Keep history databases and rollback journals private. Unix modes are set when PortSweep creates the data directory and database. Windows inherits the profile directory's ACLs. Account compromise, administrator access, backups, and user-created copies are outside those protections. Pruning removes selected logical records. It does not guarantee forensic erasure.

Reports redact local addresses, PIDs, process names, and process creation timestamps by default. Usernames, executable paths, peer addresses, process arguments, and packet payloads are excluded even when local identifiers are enabled. Reports can still reveal ports, timings, and resource usage. Keep exports private as appropriate. CSV text is guarded against spreadsheet formulas, and terminal views escape control characters.

PortSweep reads native process name and executable metadata without psutil's command-line fallback. Unavailable native fields stay unavailable.
