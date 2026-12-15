# Local storage

Recorded watch sessions and named snapshots share one SQLite database. PortSweep creates it when you run `watch --record` or `snapshot save`. Read-only commands leave an absent database uncreated. `portsweep storage status` reports the location, physical file size, reusable pages, history counts, and logical snapshot payload usage.

| Platform | Default database |
| --- | --- |
| Windows | `%LOCALAPPDATA%/PortSweep/history.sqlite3` |
| Linux | `$XDG_STATE_HOME/portsweep/history.sqlite3`, or `~/.local/state/portsweep/history.sqlite3` |
| macOS | `~/Library/Application Support/PortSweep/history.sqlite3` |

History and named snapshot commands on Windows and Linux require a verified local state path. They accept ordinary directories on supported Windows fixed drives and approved Linux filesystem types. Linked, redirected, and unverifiable paths are refused. macOS supports the existing watch storage path when its backend permits collection. Named snapshots require a supported path verifier.

## Named snapshot lifecycle

```console
portsweep snapshot save baseline
portsweep snapshot list
portsweep snapshot inspect baseline --json
portsweep snapshot delete baseline --dry-run
portsweep snapshot delete baseline
```

Use `--yes` for explicit non-interactive deletion. Approval applies to the previewed snapshot ID and database identity, so replacing the name or database during the prompt invalidates it. Snapshot names are case-sensitive and never interpreted as paths. Existing snapshots cannot be overwritten. `storage prune` affects recorded history. Named snapshots remain until explicitly deleted.

| Bound | Limit |
| --- | ---: |
| Named snapshots per database | 32 |
| Endpoint observation rows per capture, including shared owners | 5,000 |
| Serialized payload per capture | 4 MiB |
| Serialized payload across named snapshots | 16 MiB |
| Shared SQLite main-file page budget | 64 MiB |

Logical size measures the serialized payloads. The SQLite file also contains indexes, metadata, history, and reusable pages. Journal space and filesystem overhead are additional. A successful deletion releases pages for reuse and may leave the physical file size unchanged. At capacity, inspect `storage status` and delete an unneeded snapshot or prune old watch records explicitly. PortSweep leaves previous data intact when a write fails. A snapshot limit or disk error can occur before the SQLite page budget is reached.

## Schema and migration

| SQLite `user_version` | Data |
| ---: | --- |
| 1 | Earlier watch sessions, samples, and observations. |
| 2 | The published v0.1.0 and Phase C schema, including watch clock and coverage fields. |
| 3 | Adds `named_snapshot` and capture order index. Watch tables retain their contents. |

The published v0.1.0 CLI refuses a schema 3 database. Before upgrading, finish active watches and make a backup of the schema 2 database using SQLite backup tooling or a copy while the database is closed. If you return to v0.1.0, use that schema 2 backup and retain the schema 3 file separately. Upgrading the Python package alone leaves schema 2 readable until an explicit upgrade write.

An explicit recorded watch or snapshot save applies any missing migrations under an immediate transaction. Schema 2 history reads continue without an upgrade. A failed migration rolls back schema and data together. Readers and concurrent writers use the existing SQLite timeout. Snapshot collection and serialization finish before the write transaction. Save checks duplicate names and capacity with the writer transaction held. A capture failure leaves saved snapshots intact. A newer database schema requires a compatible PortSweep version. Back up the database before using it with an older release.

The named snapshot payload has a separate schema version. A unique snapshot ID survives naming operations until explicit deletion. Name lookup and capture order are indexed. A list reads summary columns only. Inspect and diff load the requested payloads and validate their structure and bounds.

## Privacy and evidence

The local payload stores normalized IPv4 or IPv6 bind addresses and any reported IPv6 zones, listener protocols and ports, binding scope, bounded process names, verified PIDs and native creation units, owner availability, capture diagnostics, and local boot, privilege-tier, and available namespace markers. Windows creation uses 100 ns FILETIME units. Linux uses process start ticks. These markers support same-boot identity comparisons and are absent from JSON. Snapshot capture skips account names, executable paths, RSS, command-line arguments, process environments, connection peers, project markers, and Docker metadata.

POSIX state files use owner-only permissions and Windows uses the per-user directory's inherited ACLs. An administrator, local account with equivalent access, or anyone with access to database copies can read the local metadata. Database files, journals, backups, and terminal output warrant the same privacy treatment. Deletion is ordinary SQLite deletion. Backups and free pages can retain data.

[CLI and exit codes](cli.md#network-state-comparison) · [Redacted JSON](report-schema.md#snapshot-and-diff-json-v1)
