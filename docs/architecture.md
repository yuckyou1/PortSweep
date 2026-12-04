# Architecture and command design

## Phase 1 inventory

Python 3.11+ runs the argparse entry point. The `inventory` module handles psutil collection, normalization and permission failures. `services` assigns tentative hints. `output` renders Rich views, and `diagnostics` reports backend and state-directory capabilities. psutil and Rich are the two runtime dependencies.

Take one local `psutil.net_connections(kind="inet")` inventory per command and keep TCP listeners and UDP sockets with bound local endpoints. Group rows by protocol, family, canonical local address, port, and the PID from the socket table. The collector retains IPv6 scope identifiers where the OS backend supplies them. Shared bindings with different observed PIDs have separate rows. The same tuple can represent indistinguishable sockets, so summary totals count distinct observed rows.

Capture the start time and enrich each selected PID once. Read creation time, name, executable, account, and RSS inside a psutil oneshot block. Verify creation time again through a fresh process object after the reads. Reject metadata for an owner that started after enumeration began or whose identity cannot be corroborated. Preserve endpoints when owners exit, access fails, or a PID is reused. Socket and process reads are non-atomic. Uptime is relative to the start time. Totals count RSS once per verified PID and creation time. Summed RSS can include pages shared across processes.

Use `ipaddress` to classify loopback, wildcard, specific-interface and unknown binds. For IPv4-mapped IPv6, classify the mapped IPv4 address while preserving the socket's IPv6 family. A bind describes a local address. Cross-family acceptance, firewall policy, NAT and external reachability require other evidence. Service hints match executable or process names and cite a conventional TCP port when it supports the hint.

## Capability matrix

Windows behavior was checked with a standard user token. Linux and macOS behavior remains best effort.

| Capability | Windows, standard user | Linux, standard user | macOS, standard user |
| --- | --- | --- | --- |
| TCP listeners and UDP bindings | Verified with IPv4/IPv6 loopback sockets and IPv4 wildcard UDP. Sandboxes may deny system table reads. | Restricted sockets may be omitted silently. Visibility is confined to the current namespace. | psutil normally denies system-wide collection without root. Phase 1 reports the restriction. |
| PID, name, owner, executable, creation time and RSS | Best effort. Protected processes can expose fewer fields. | Depends on permissions and procfs visibility. | `doctor` probes the current process separately from the socket table. |

`doctor` reports the socket backend and its status, probes metadata on its own process, and checks SQLite import and the prospective per-user history path. It uses built-in defaults and creates no configuration or state. An empty successful result and a failed collection remain distinct. [psutil API reference](https://psutil.io/api/)

## Phase 2 observation and review rules

- Use a monotonic clock for scheduling and UTC wall time for display and storage. Record expected slots, completed slots, sample timing and reasons for failures or gaps. Keep missing coverage explicit across sleep, interruptions and watch sessions.
- Count a TCP activity hit when a sampled established row has a peer and matches a single visible listener using PID, verified identity, address family and local endpoint. Allow an unambiguous same-family wildcard match. Leave ambiguous listener assignments, PID mismatches, and cross-family wildcard matches unattributed. This is evidence of an established socket consistent with the listener. Direction, session totals, traffic volume and activity between polls are unknown.
- Persist a per-sample Boolean or unknown activity state. A long-lived TCP connection can produce hits in multiple samples. A short-lived connection can be missed entirely. UDP activity is unsupported.
- In the MVP, suggest review only for a verified TCP process instance with repeated observations in one recorded watch, zero observed hits across eligible samples, and a qualifying observed window. Initial policy to validate is 30 minutes and at least 90% eligible scheduled samples, with no gap longer than two intervals. A sample is eligible only when the listener and owner are verified and its activity view is usable. Suppress automated suggestions where coverage for the listener is inherently indeterminate. Print the duration, counts, hit count and gaps. Uptime alone carries no weight. Wording is “review candidate” and “no matching TCP activity observed in eligible samples.”

## Planned SQLite data model

Use a per-user local database. Default locations are `%LOCALAPPDATA%/PortSweep/`, `$XDG_STATE_HOME/portsweep/` (or `~/.local/state/portsweep/`), and `~/Library/Application Support/PortSweep/`. Store a `history.sqlite3` file within the selected directory.

| Table | Keys and stored data |
| --- | --- |
| `watch_run` | Run ID, UTC start/end, interval, backend, finish status. |
| `sample` | Sample ID and foreign key to run, unique run/slot, scheduled and actual UTC timestamps, elapsed duration and coverage/reason. Failed slots can be recorded without endpoint rows. Infer dangling gaps for interrupted sessions when the schedule is known. |
| `process_instance` | Surrogate ID, verified unique PID and creation timestamp, optional process name. Store integer epoch microseconds at source precision. Unknown identity has no instance row. |
| `observation` | Sample FK, optional process FK, observed PID and owner status, protocol, address family, local bind, port, scope and activity state. Use a deterministic per-sample row key that handles absent IDs explicitly. |

Index sample time and observation endpoint and process keys. Store a schema version with `PRAGMA user_version` and apply migrations transactionally. Use parameterized SQL, foreign keys and one transaction per sample. A concurrent writer can retry within a bounded SQLite busy timeout. A failed write ends recording with a clear status and preserves committed samples. Enforce rolling 30-day retention and an observation-row cap on writes, deleting oldest complete samples first and cleaning orphaned rows. Set the cap after measuring Phase 2 workloads. History reads never create a database.

## Commands

| Command | Phase | Behavior |
| --- | --- | --- |
| `scan [--tcp\|--udp] [--non-loopback] [--sort port\|memory\|uptime]` | 1 | Point-in-time inventory. The non-loopback filter includes wildcard and specific-interface binds. |
| `inspect PORT[/tcp\|/udp]` | 1 | Show matching endpoint rows and process details. Accept ports 1–65535, with both protocols selected by default. |
| `doctor` | 1 | Explain available inventory, metadata and future storage capabilities. |
| `watch [--interval SECONDS] [--duration SECONDS] [--record]` | 2 | Foreground polling. Start with a 2-second default and a 1-second minimum. Only `--record` writes history. |
| `history [--since DURATION] [--port PORT]` | 2 | Summarize recorded instances and coverage. Start with a 24-hour default and accept positive integer durations with `m`, `h` or `d` suffixes. |
| `report --source scan\|history --format json\|csv [--since DURATION] [--redact]` | 2 | Export source rows to stdout. `--since` applies to history. |

Human-readable commands use Rich and support `--no-color`. Exit 0 for usable results including partial or empty output, 1 for an unavailable scan or inspection, and 2 for invalid arguments. Phase 2 plans JSON with coverage and rows, CSV with a coverage record even on empty results, and exit 130 for a cleanly interrupted watch.

## Threat model and privacy

Treat process-controlled strings as untrusted. PortSweep uses literal Rich text and escapes terminal control characters, including bidi controls. The collector calls no shell commands and performs no active network probes. It reads no process arguments, process environments, credentials, or packet payloads. Live inspection can display local account names and executable paths. Command output should be redacted before sharing.

For Phase 2, persist endpoint details, process names and identity evidence only with explicit opt-in. Keep usernames, executable paths and RSS in live views. Drop peer endpoints before rendering or persistence. Redacted exports omit process names, PIDs, exact bind addresses and precise process creation times. Use parameterized queries, structured JSON serialization and spreadsheet formula neutralization. Keep database and sidecar files in a per-user directory with owner-only permissions on Unix and inherited user-profile ACLs on Windows. This protects ordinary local access. Administrator access, backups and copied files remain outside that protection.
