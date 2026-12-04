# Architecture and command design

## Components

Use Python 3.11+, argparse, psutil, Rich and stdlib SQLite. Keep collection, normalization, evidence rules, storage and presentation separate. The proposed modules are `collector`, `model`, `evidence`, `storage`, `output` and `cli`. Collectors return normalized observations plus backend and coverage diagnostics. Put OS-specific handling behind the collector boundary. The initial scaffold has zero runtime dependencies. Add psutil and Rich with the first real commands.

Take one local `psutil.net_connections(kind="inet")` inventory per sample and keep TCP listeners and UDP sockets with bound local endpoints. Where the OS exposes a UDP peer, it still yields only a bound endpoint. Use literal addresses and group rows by protocol, family, normalized local address including any IPv6 scope, port and verified owner when available. Preserve socket family and shared bindings. Group indistinguishable rows as observations without implying a socket count. Keep unknown owners visibly ambiguous.

Capture the sample start time and enrich each returned PID once. Use fresh process handles to compare creation times before and after reading an explicit metadata allowlist. Reject an owner instance that started after enumeration began or whose identity cannot be corroborated. Preserve the endpoint when its owner exits, access fails or a PID is reused. Socket and process reads are non-atomic. Track clock anomalies and leave identity unverified where timing is unreliable. Process uptime is relative to the sample time. Show RSS once per process instance in totals. Summed RSS can include pages shared across different processes.

Use `ipaddress` to classify loopback, wildcard and specific-address binds. Check IPv4-mapped IPv6 loopback while preserving the original family. Wildcard means an unspecified local bind for the reported family. Cross-family acceptance, firewall policy, NAT, network namespaces and external reachability are outside the evidence provided by a bind. Label development-service hints as tentative and use process-name evidence where available. Port numbers alone carry no vulnerability judgment.

## Capability matrix

These are backend expectations. Product support depends on the release tests.

| Capability | Windows, standard user | Linux, standard user | macOS, standard user |
| --- | --- | --- | --- |
| TCP listeners and UDP bindings | Expected from the system table. Confirm IPv4 and IPv6 with owned fixtures. | Expected in the current namespace. psutil can silently omit restricted sockets. | System-wide psutil enumeration requires root. Evaluate per-process enumeration for accessible processes. |
| PID, name, owner, executable, creation time and RSS | Best effort. Protected processes can expose fewer fields. | Best effort. PID and process fields depend on permissions and procfs visibility. | Best effort for accessible processes. Confirm with fixtures under a regular account. |
| TCP activity and history | Sampled attribution with explicit gaps. Primary implementation target. | Positive observations are possible. Treat the system-wide view as potentially partial. | Defer activity claims until the fallback is validated. Report unavailable capability in the meantime. |

`doctor` reports backend, status by capability (`available`, `partial`, `denied`, `unsupported`, `failed`), and useful local diagnostics. An inventory that may omit sockets is partial. An empty successful sample and a failed collection are distinct. Basic Windows inventory and diagnostics run without elevation. Linux and macOS coverage follows the tested backend. [psutil API reference](https://psutil.io/api/)

## Observation and review rules

- Use a monotonic clock for scheduling and UTC wall time for display and storage. Record expected slots, completed slots, sample timing and reasons for failures or gaps. Keep missing coverage explicit across sleep, interruptions and watch sessions.
- Count a TCP activity hit when a sampled established row has a peer and matches a single visible listener using PID, verified identity, address family and local endpoint. Allow an unambiguous same-family wildcard match. Leave ambiguous listener assignments, PID mismatches, and cross-family wildcard matches unattributed. This is evidence of an established socket consistent with the listener. Direction, session totals, traffic volume and activity between polls are unknown.
- Persist a per-sample Boolean or unknown activity state. A long-lived TCP connection can produce hits in multiple samples. A short-lived connection can be missed entirely. UDP activity is unsupported.
- In the MVP, suggest review only for a verified TCP process instance with repeated observations in one recorded watch, zero observed hits across eligible samples, and a qualifying observed window. Initial policy to validate is 30 minutes and at least 90% eligible scheduled samples, with no gap longer than two intervals. A sample is eligible only when the listener and owner are verified and its activity view is usable. Suppress automated suggestions where coverage for the listener is inherently indeterminate. Print the duration, counts, hit count and gaps. Uptime alone carries no weight. Wording is “review candidate” and “no matching TCP activity observed in eligible samples.”

## SQLite data model

Use a per-user local database. Default locations are `%LOCALAPPDATA%/PortSweep/`, `$XDG_STATE_HOME/portsweep/` (or `~/.local/state/portsweep/`), and `~/Library/Application Support/PortSweep/`. Store a `history.sqlite3` file within the selected directory.

| Table | Keys and stored data |
| --- | --- |
| `watch_run` | Run ID, UTC start/end, interval, backend, finish status. |
| `sample` | Sample ID and foreign key to run, unique run/slot, scheduled and actual UTC timestamps, elapsed duration and coverage/reason. Failed slots can be recorded without endpoint rows. Infer dangling gaps for interrupted sessions when the schedule is known. |
| `process_instance` | Surrogate ID, verified unique PID and creation timestamp, optional process name. Store integer epoch microseconds at source precision. Unknown identity has no instance row. |
| `observation` | Sample FK, optional process FK, observed PID and owner status, protocol, address family, local bind, port, scope and activity state. Use a deterministic per-sample row key that handles absent IDs explicitly. |

Index sample time and observation endpoint and process keys. Store a schema version with `PRAGMA user_version` and apply migrations transactionally. Use parameterized SQL, foreign keys and one transaction per sample. A concurrent writer can retry within a bounded SQLite busy timeout. A failed write ends recording with a clear status and preserves committed samples. Enforce rolling 30-day retention and an observation-row cap on writes, deleting oldest complete samples first and cleaning orphaned rows. Set the cap after measuring Phase 2 workloads. History reads never create a database.

## Planned CLI

| Command | Behavior |
| --- | --- |
| `scan [--protocol tcp\|udp\|all] [--non-loopback]` | Point-in-time inventory. The non-loopback filter replaces `exposed` and includes wildcard and specific-address binds. |
| `inspect PORT[/tcp\|udp]` | Show all matching endpoint rows and distinct process details. Accept ports 1–65535; omitted protocol means both. |
| `watch [--interval SECONDS] [--duration SECONDS] [--record]` | Foreground polling, with 2 seconds as the initial default and a 1-second minimum. Run until interrupted unless duration is provided. Only `--record` writes history. |
| `history [--since DURATION] [--port PORT]` | Summarize recorded instances and coverage. Use a 24-hour default and accept positive integer durations with `m`, `h` or `d` suffixes. |
| `report --source scan\|history --format json\|csv [--since DURATION] [--redact]` | Export source rows to stdout. `--since` is valid for history. The user can redirect output to a file. |
| `doctor` | Explain available inventory, metadata, history and activity capabilities and their limitations. |

Human-readable commands use Rich with plain output when redirected and support `--no-color`. Diagnostics go to stderr so exports stay parseable. JSON v1 includes coverage and rows. CSV v1 includes record type, source coverage and row fields, with a coverage record even for an empty result. Exit 0 for usable results including explicitly partial or empty output, 1 for operational failure without usable output, 2 for invalid arguments, and 130 for an interrupted watch after clean shutdown.

## Threat model and privacy

Treat process-controlled strings and local database contents as untrusted. Render literal terminal text after escaping control characters and Rich markup. Neutralize spreadsheet formula prefixes in exported text fields, including leading whitespace/control variants. Use structured serialization for JSON, parameterized SQLite queries, and no shell calls in the initial collector. Fail clearly on inaccessible or incompatible storage. Keep database and sidecar files in the private per-user directory and apply owner-only permissions on Unix and user-profile ACL inheritance on Windows. Local account compromise, administrator access, backups, and files copied by users are outside that protection.

Keep usernames, executable paths and RSS in live inspection only. Persist endpoint details, process names and identity evidence with explicit opt-in. Local addresses and process names can still identify the workstation or user environment. Redacted exports omit process names, PIDs, exact bind addresses and exact process creation times while keeping protocol, port, scope, coverage and activity evidence. Avoid host identifiers, command lines, environment reads, credentials and packet payloads entirely. Use peer endpoint data only in memory to evaluate TCP rows and drop it before rendering or persistence. No cloud or telemetry calls. Diagnostics contain only operational counts and sanitized errors.
