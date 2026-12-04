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

`doctor` reports the socket backend and its status, probes metadata on its own process, and checks SQLite import and the per-user history path. It uses built-in defaults and creates no configuration or state. An empty successful result and a failed collection remain distinct. [psutil API reference](https://psutil.io/api/)

## Phase 2 monitoring evidence

Watch uses the same OS inventory as scan and also considers established TCP rows. It matches same-family local endpoint, verified process instance, and a single compatible exact or wildcard listener. An ambiguous listener assignment, missing owner or peer, or possible cross-family match leaves the negative evidence unknown. Linux or other partial views can produce positive observations, but cannot establish that matching activity was absent. UDP appears only as a binding.

A poll can report several established rows, and a long-lived connection can appear at several polls. Snapshot evidence does not measure connection totals, traffic volume, direction, or activity between observations. Watch can compare consecutive available snapshots. It suppresses appearance or disappearance claims across failed or partial reads, missed slots, and wall-clock changes. A scope change requires one compatible departure and one arrival for the same verified process and port in the selected view.

The scheduler runs one collection at a time. It uses a monotonic clock for intervals and the session span, and UTC for recorded timestamps. A slow read, render, or write can advance the scheduler past a slot. It records skipped counts and attempts no catch-up backlog. A wall clock difference from the monotonic clock of at least one second flags the sample. This can also indicate a sleep boundary on systems whose monotonic clock pauses. A flagged sample can report positive TCP evidence and cannot supply a negative observation. Clean interruption finalizes a watch. A killed process or failed storage finalization can leave an unfinalized session.

## SQLite data model

Paths are `%LOCALAPPDATA%/PortSweep/history.sqlite3`, `$XDG_STATE_HOME/portsweep/history.sqlite3` (or `~/.local/state/portsweep/history.sqlite3`), and `~/Library/Application Support/PortSweep/history.sqlite3`.

| Table | Stored data |
| --- | --- |
| `session` | UTC start and end, elapsed duration, interval, selected filter, finish status, and trailing missed slots. |
| `sample` | Session and slot, actual UTC timestamp and monotonic offset, collection duration, visibility and reason, preceding skipped slots, wall-clock flag and change counts. |
| `process_instance` | Verified PID and creation timestamp, with optional observed name. A process restart is a separate instance. |
| `endpoint` | Protocol, IP version, local binding, scope and owner reference. Unverified endpoints are kept separate by session. |
| `observation` | Endpoint visibility for a sample, owner status, and a TCP match, no match, or unknown flag. UDP has no activity flag. |

Schema version 2 uses an application ID and transactions for initialization and migrations. Each sample and its endpoint observations commit together. Indexes cover sample time, endpoint identity and port, and observation links. The main database uses a 64 MiB page budget. A full or locked database can stop recording while leaving committed observations intact. Readers open existing databases read-only. A rollback journal may exist briefly during a write. Finished sessions can be pruned once all their old observations qualify. Unfinalized session markers are kept, including while another process records. SQLite reuses pages from deleted observations.

History reports first and last observation, verified owner identity, successful/eligible/activity sample counts, the last positive timestamp, coverage gaps, and spans within the recorded sessions. Span sums include intervals between observed slots in each session. They exclude elapsed time between sessions. “No TCP activity observed” refers only to available samples. A missing sample never supplies a negative observation.

## Commands

| Command | Behavior |
| --- | --- |
| `scan [--tcp or --udp] [--non-loopback] [--sort port, memory, or uptime]` | Point-in-time inventory. |
| `inspect PORT[/tcp or /udp]` | Show matching visible endpoints and process details. |
| `doctor` | Report collector and storage capabilities. |
| `watch [--interval SECONDS] [--duration SECONDS] [--port PORT] [--tcp or --udp] [--non-loopback] [--record]` | Foreground polling, two seconds by default. Recording is opt-in. |
| `history [--days DAYS] [--port PORT]` | Summarize persisted evidence, seven days by default. |
| `storage status` | Report database path, size, counts, schema, capacity, and retention guidance. |
| `storage prune --days DAYS [--dry-run or --yes]` | Preview records older than the cutoff. Deletion requires interactive confirmation or the explicit flag. |

Exit 0 for usable output, 1 for an unavailable collection or storage operation, 2 for invalid arguments, and 130 on a cleanly interrupted watch. Phase 3 can build review suggestions and redacted JSON/CSV reports on this evidence.

## Threat model and privacy

Treat process-controlled strings as untrusted. PortSweep uses literal Rich text and escapes terminal control characters, including bidi controls. The collector calls no shell commands and performs no active network probes. It reads no process arguments, process environments, credentials, or packet payloads. Live inspection can display local account names and executable paths. Command output should be redacted before sharing.

Recorded history contains local binding addresses, verified process instance data, and collection evidence. Account names, executable paths, RSS and peer endpoints stay outside history. Watch skips explicit executable and account queries. Peer tuples distinguish established rows in memory during collection and are never emitted or persisted. SQLite uses parameterized values, a private per-user location, owner-only modes on Unix at creation, and inherited ACLs on Windows. Filesystem copies, backups and administrator access are outside these protections.
