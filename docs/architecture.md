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
| Authorized process management | Verified on disposable processes using a native handle under a standard user. | Guarded pidfd backend, synthetic validation only. | Blocked. |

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
| `named_snapshot` | Indexed name, identifier and capture metadata, with a bounded versioned payload containing exact bindings and minimal verified ownership information. |

Database schema version 3 adds named snapshots to the application-ID database. Each watch sample commits with its observations and each named snapshot commits as one row. Indexes cover history queries, snapshot names, and capture order. The main database uses a 64 MiB page budget. A full or locked database can stop writes while leaving committed observations intact. Readers open existing databases read-only. A rollback journal may exist briefly during a write. Finished watch sessions can be pruned once all their old observations qualify. Unfinalized session markers are kept, including while another process records. SQLite reuses pages from deleted observations. [Storage, capacity, and migrations](storage.md)

History reports first and last observation, verified owner identity, successful/eligible/activity sample counts, the last positive timestamp, coverage gaps, and spans within the recorded sessions. Span sums include intervals between observed slots in each session. They exclude elapsed time between sessions. “No TCP activity observed” refers only to available samples. A missing sample never supplies a negative observation.

## Phase 3 review evidence

Match by protocol, IP version, canonical local address, port, verified PID, and process creation timestamp. A changed bind or restarted process needs its own observations. Unknown ownership never inherits prior evidence. An absent PID or a verified replacement can establish that a historical process instance is gone. Otherwise a historical endpoint outside the available snapshot is unconfirmed or no longer visible.

The default seven-day review reads history and takes one fresh inventory. Each TCP listener is evaluated against the latest recorded session that saw that exact identity. Begin the window at its first sighting in that session after the most recent recorded match in the lookback, and count every scheduled slot through the session tail. Eligible slots contain an attributable TCP observation from an available sample. A failed read, an unobserved binding, an ambiguous match or a skip supplies no negative evidence. Use the first-to-last eligible monotonic span and exclude disconnected sessions. Recent matches take priority, including positive evidence from the fresh inventory. Clock changes invalidate a review window. Current partial coverage suppresses candidates.

The default policy needs 100 eligible samples, at least 1,800 seconds of eligible span, 90% of scheduled slots eligible, no more than one consecutive slot without evidence, and a latest eligible sample within 300 seconds. Recent means a TCP match within 30 minutes and within the selected lookback for recorded matches. The coverage ratio measures observed slot eligibility. It is not a confidence score. See `idle --help` for policy flags.

| Classification | Evidence |
| --- | --- |
| Recent TCP activity observed | A matching established row was sampled recently. |
| Review candidate | The verified current listener has no observed matches and meets the one-session policy. Another visible TCP listener for the same PID with activity or inadequate evidence blocks this classification, even when filters hide it. |
| Insufficient observation coverage | History, span, eligible samples, gaps, freshness, current visibility or same-process evidence fail the policy. |
| Ambiguous ownership | Unverified identity, unresolved overlapping bindings or ambiguous TCP attribution prevent a safe match. |
| Historical process no longer present | The PID is absent or now belongs to a different verified process instance. |
| Historical endpoint not visible | The exact recorded binding is absent from the available snapshot and the process exit is unproven. |
| UDP activity not measured | Only the binding was observed. |
| Unknown | Current socket or bind evidence cannot support a narrower conclusion. |

Review candidates indicate a service worth manual review. Uptime, binding scope and RSS help users interpret findings. They do not supply evidence of inactivity or authorize a process action. Displayed RSS totals count each selected verified current process once.

## Snapshot and diff interfaces

`snapshots.capture()` collects one passive inventory, reads minimal owner metadata, and returns immutable `SnapshotSummary`, `Snapshot`, and `Binding` values. The exact key is protocol, IP version, normalized address including any reported IPv6 zone, and local port. Captures without a precise link-local zone report the affected protocol and port as a visibility gap internally. Unknown owners keep their observation status. `snapshot_store` handles indexed summaries, payloads and transactions. `network_diff.compare()` joins exact keys with dictionaries, indexes possible transitions by port and protocol, and returns ordered `Change` records and coverage metadata. Rich and JSON consume the same comparison. [Change rules and exit codes](cli.md#network-state-comparison)

Phase E can call `inventory.collect()` and `inventory_view.group_processes()`, `projects.Attributor`, `docker_cli.capture()`, the `conflicts.PortView` assessments, and the existing management preview and authorization path. Use `snapshot_store.list_summaries()` for saved state and `network_diff.compare()` for changes. Keep collection and storage outside the render loop, and show freshness, coverage and permission state beside each result.

## Commands

The optional Textual dashboard loads through `top` only. Its data adapters reuse the inventory, process grouping, project marker, local Docker, snapshot, diff and management APIs. The screen holds one successful inventory and explicit view context. A worker prepares each local result off the render loop. At most one job runs for each operation, and repeated manual inventory refreshes coalesce to one pending refresh. Project and Docker work begins on demand. View epochs discard obsolete results, and displayed context shows its host sample time. The virtualized table keeps at most 100 rows mounted and updates unchanged row keys in place. Verified process selection uses PID and creation time across sorting and refresh. Saved captures and Docker mappings use their existing identity keys. [Dashboard guide](dashboard.md)

Phase C adds opt-in context providers. Project attribution brackets the working-directory read with fresh creation-time checks, pins each ordinary directory component during marker inspection, and caches identity and marker evidence for one command. Docker uses client-only context queries, then a pinned local transport and isolated configuration for one bounded container listing. It formats only selected fields and the two Compose labels. The mapping and host socket snapshots are independent observations.

Phase A scan separates collection, selection, and rendering. One socket inventory supplies the observed count and coverage. `ScanFilters` selects matching rows, and `ProcessGroup` aggregates verified PID and creation-time pairs. Rendering and RSS aggregation use the matching subset. Simple scans request names and RSS without fetching executable paths or account names. Grouped and development views use the collector’s existing detailed metadata for service hints. These views make no network requests, persist no results, and do not feed filters into management authorization.

Phase B `PortView` indexes passive observations by protocol, port, and address context. `check` scopes owner metadata reads to the requested ports within one enumeration. Candidate selection skips process metadata, rejects every indexed direct or possible overlap, and uses a bounded range. Guided `free` selects against the same management snapshot that supplies its impact plan. It shares `kill`’s preview, pin, confirmation, execution, and outcome path. Candidate and check results supply no authorization for management.

| Command | Behavior |
| --- | --- |
| `scan [--group endpoint or process] [--compact] [filters]` | Point-in-time inventory with matching and full observed counts. |
| `inspect PORT[/tcp or /udp]` | Show matching visible endpoints and process details. |
| `doctor` | Report collector and storage capabilities. |
| `watch [--interval SECONDS] [--duration SECONDS] [--port PORT] [--tcp or --udp] [--non-loopback] [--record]` | Foreground polling, two seconds by default. Recording is opt-in. |
| `history [--days DAYS] [--port PORT]` | Summarize persisted evidence, seven days by default. |
| `storage status` | Report database path, size, counts, schema, capacity, and retention guidance. |
| `storage prune --days DAYS [--dry-run or --yes]` | Preview records older than the cutoff. Deletion requires interactive confirmation or the explicit flag. |
| `idle [--days DAYS] [--port PORT] [--non-loopback] [--explain]` | Compare current listeners against single-session evidence. Supports sorting and threshold options. |
| `report scan, history, or idle [--format json or csv] [--output PATH]` | Export [versioned records](report-schema.md), with local identifiers redacted by default. |
| `kill PORT [--tcp or --udp] [--pid PID] [--dry-run or --yes]` | Preview and authorize one verified process instance. |
| `cleanup [--days DAYS] [--non-loopback] [--dry-run]` | Preview review candidates and select individual instances interactively. |

Exit 0 for usable output, 1 for an unavailable collection, storage or report operation, 2 for invalid arguments, and 130 on a cleanly interrupted watch.

## Management boundary

`management` builds a plan from fresh inventory and compares identity and endpoint fingerprints immediately before executing. `management_cli` owns previews, selection and authorization. Platform backends pin the process through confirmation and provide the only APIs for sending an action and waiting for its exit. The post-action check uses the same passive inventory. Review and history supply context only. See the [management CLI and residual races](management.md).

## Threat model and privacy

Treat process-controlled strings as untrusted. PortSweep uses literal Rich text and escapes terminal control characters, including bidi controls. The collector calls no shell commands and performs no active network probes. It reads no process arguments, process environments, credentials, or packet payloads. Live inspection can display local account names and executable paths. Command output should be redacted before sharing.

Recorded history contains local binding addresses, verified process instance data, and collection evidence. Account names, executable paths, RSS and peer endpoints stay outside history. Watch skips explicit executable and account queries. Peer tuples distinguish established rows in memory during collection and are never emitted or persisted. SQLite uses parameterized values, a private per-user location, owner-only modes on Unix at creation, and inherited ACLs on Windows. Filesystem copies, backups and administrator access are outside these protections.
