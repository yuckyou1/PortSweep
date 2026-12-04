# v0.2.0 Phase D · Network state snapshots and diffs

Phase D adds explicit, bounded local snapshots and coverage-aware diffs to `develop/v0.2.0`. The development package version remains `0.2.0.dev0`.

## Implementation

`snapshot save`, `list`, `inspect`, and `delete` manage named captures of observed IPv4 and IPv6 TCP listeners and UDP binds. `diff BASELINE` takes one fresh inventory. `diff BASELINE TARGET` reads only the two saved captures. Both modes use the same exact-key comparison and suppress unchanged bindings from the detailed view. The CLI offers a compact view, a redacted JSON schema, and explicit status codes for missing snapshots, incompatible comparisons, and incomplete evidence. Full captures and unfiltered diffs keep the interface small and scope comparisons explicit. Project and Docker enrichment are deferred.

The capture records start and end times, monotonic collection duration, platform, coverage, exact normalized endpoints, and owner availability. Windows stores native creation FILETIME units, boot identifier evidence, and a privilege-tier marker. Linux stores process start ticks and local boot, network namespace, and PID namespace evidence. The inventory checks for a stale owner around enrichment. Identity continuity requires a comparable boot and process context. The diff reports a different process instance at the same exact endpoint without inferring an application restart. [Microsoft process times](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes) · [Linux boot ID](https://www.kernel.org/doc/html/latest/admin-guide/sysctl/kernel.html#random)

The comparison groups owner evidence by exact binding key. A same-instance rebind requires one compatible old and new binding at the protocol and port. A broadly partial capture gives separate observations. Windows can also report a localized gap when the socket table omits a required IPv6 link-local zone. Any such gap prevents unqualified absence claims, while an unrelated protocol and port can still support a same-instance transition. Changed privilege tiers and operating-system restarts limit coverage. Different collection platforms, scopes, or same-boot Linux network namespaces are incompatible. [CLI classifications and exit codes](cli.md#network-state-comparison) · [JSON schema](report-schema.md#snapshot-and-diff-json-v1)

## Storage and security review

The existing SQLite database moves to schema 3 in an explicit write transaction. Named snapshots use a case-sensitive indexed name and a unique ID. Payloads are bounded at 5,000 observation rows, 4 MiB each, 16 MiB combined, and 32 snapshots per database. SQLite maintains its shared 64 MiB main-file page budget. Logical size counts serialized payloads. The physical file includes history, indexes and reusable pages. History pruning leaves named snapshots intact. Delete checks the previewed ID and database file identity after explicit authorization. [Storage and migration details](storage.md)

Reviewed parameter binding, name and path validation, migration rollback, concurrent writes, corrupt data rejection, terminal escaping, and default JSON redaction. Windows and Linux share the existing directory verifier for named snapshot paths, reusing application-ID and SQLite safeguards. The Windows path guard rejects unsuitable drive types and reparse points. The Linux guard rejects unapproved mount types and follows no symlinks during verification. A process with equivalent local filesystem privileges can still tamper with observations or attempt a path race. Ordinary SQLite deletion can leave remnants in reusable pages and backups. The boot identifier and namespace checks describe the local context supplied by the OS. They do not attest to copied or tampered databases.

Snapshot and diff do not send traffic, query Docker, read project manifests, or give historical identities authority over a current process. Local captures contain more information than JSON. Default JSON excludes snapshot names and IDs, bind addresses and zones, process names, PIDs and start units, and boot, namespace, and privilege markers. The terminal inspection deliberately shows local addresses and verified process hints. [Security policy](../SECURITY.md)

## Representative workflows

```text
Comparing before-dev -> running-dev
Socket visibility: partial -> partial.
3000/tcp  Newly observed
  127.0.0.1:3000
  python.exe (PID 4204)
5000/udp  Binding scope changed / newly observed wildcard
  127.0.0.1:5000 -> 0.0.0.0:5000
  python.exe (PID 4204)
Reachability depends on socket behavior, firewall, and routing.
```

The names, addresses, and ports above are illustrative. The live suite started and stopped a disposable child with TCP and UDP binds, traced both to one verified instance, and replaced a TCP listener with another disposable process on the same port. The same-process wildcard case used a passive UDP bind with no receive loop or response. Windows correlated the verified rebind. Linux preserved separate observations under partial coverage. [Reproduce the developer workflows](../examples/network-changes.md)

## Validation

| Check | Result |
| --- | --- |
| Windows baseline | 348 passed, 4 skipped before implementation. |
| Windows 11 standard user, Python 3.12.3 | 387 passed, 4 skipped. Three skips require Linux or POSIX. The Windows account could not create the existing project symlink fixture. |
| Non-root Linux on WSL2 Docker | 377 passed, 14 Windows-only skips. Python 3.12.16 and kernel `5.15.167.4-microsoft-standard-WSL2`. Installed wheel, read-only source mount, no network, no Docker socket, and temporary storage. |
| Local schema migration | Created fixtures with the actual `v0.1.0` and `40d4ef6` source. Both schema 2 databases stayed readable and migrated to schema 3 with history intact. The suite also verified schema 1 upgrade, interrupted migration rollback, and capacity, corruption, deletion and concurrency handling. |
| Development artifacts | Built wheel and normalized source distribution from `8836390e72203da0800f429357a86326948802ff`. Strict Twine passed. Review covered 37 wheel entries and 98 source distribution entries, including the absence of local databases, credentials, and known private workstation paths. |
| Clean installs | Windows installed offline in a clean environment outside the checkout. Console and isolated module entry points agreed on the version, and the smoke verified snapshots, diffs, deletion, storage status, and existing commands with a disposable listener. The Linux suite and smoke ran against an offline-installed wheel and exercised qualified diff status even on an empty restricted capture. |
| Checks | Ruff lint and formatting passed, along with the relative Markdown link and anchor check. |
| Public release | GitHub `main` and the annotated `v0.1.0` refs match the Phase C baseline. Public PyPI metadata still reports the approved v0.1.0 artifact hashes. |

The development wheel SHA-256 is `6f5deaef075e648972c177890d760e1e2c6c8cc5fd3421d7d19a62b57c2878db`. The source distribution SHA-256 is `c250c93d7df1751381c314ccf28fbf4089a7fd8249aee352247139a941ece532`. The runtime dependency set remains `psutil` and `rich`.

No native Linux or macOS runtime was validated. Partial Linux coverage and its namespace boundary limit negative observations. The named snapshot path verifier supports Windows and Linux. macOS snapshot operations report that verification is unavailable. The existing management support boundaries continue to apply. [Platform matrix](platforms.md)

## Performance

Windows 11 and Python 3.12.3, standard user, using temporary databases. Each CLI result is a median of five freshly launched processes with output redirected. The local snapshot captured 139 exact bindings and reported partial visibility. The separate in-process trials used nine runs. Before implementation, ordinary collection returned 159 rows with a 381 ms median. A seven-sample watch database occupied 108 KiB. The median history sample commit was 8.13 ms and status was 0.22 ms.

| Live operation | Median |
| --- | ---: |
| Fresh `snapshot --help` | 1,506 ms |
| Fresh `snapshot list` | 1,272 ms |
| Fresh `snapshot save` | 1,476 ms |
| Fresh saved-to-current `diff --compact` | 1,352 ms |
| In-process snapshot capture | 36.1 ms |
| In-process ordinary inventory in the same run | 582.4 ms |

Snapshot capture reads native ownership evidence without fetching RSS. These are sequential runs with different metadata workloads and changing workstation activity. The timings do not establish a speedup for ordinary inventory.

Synthetic workloads used up to 20 binds per verified process with a mix of TCP and UDP. One in eight bindings changed address and one in eight changed port. SQLite results include transaction and disk time. Lookup includes payload validation and decoding. Rendering displays every change in a 100-column in-memory Rich console. Timings are medians of nine trials except listing at 17 and rendering at three.

| Operation | 100 binds | 500 binds | 1,000 binds | 5,000 binds |
| --- | ---: | ---: | ---: | ---: |
| Encode snapshot, ms | 1.91 | 1.00 | 2.27 | 27.22 |
| SQLite save with payload prepared, ms | 18.68 | 20.12 | 17.54 | 35.43 |
| Indexed lookup and decode, ms | 4.68 | 13.87 | 31.59 | 165.33 |
| List nine summaries, ms | 0.52 | 0.47 | 0.49 | 0.44 |
| SQLite delete, ms | 21.94 | 18.51 | 23.23 | 7.24 |
| Diff computation, ms | 0.88 | 4.89 | 11.77 | 104.61 |
| Redacted JSON, ms | 0.33 | 1.43 | 3.19 | 34.25 |
| Full terminal rendering, ms | 27.96 | 143.87 | 246.23 | 1,897.53 |
| Payload per snapshot, KiB | 8.2 | 41.1 | 82.1 | 410.2 |
| SQLite file growth for nine snapshots, KiB | 80 | 372 | 756 | 3,708 |
| Peak traced diff and JSON allocation, KiB | 44.6 | 227.0 | 547.6 | 2,205.3 |

Allocation measurements cover Python allocations for comparison and JSON and exclude interpreter startup and existing model memory. Full rendering was the largest measured cost at 5,000 binds, with 1,875 emitted changes. The separate retention run accepted 32 snapshots of 5,000 bindings each and rejected the 33rd. It used 12.82 MiB of logical payload and a 12.95 MiB SQLite file.

## Phase E foundation

**GO for local Phase E development.**

Use the existing presentation-independent inventory, grouping, context, port assessment, and management preview APIs. Add a dashboard state model that carries capture time, coverage, and unavailable reasons beside each view. Run collection on explicit refresh or a bounded cancellable worker, use one result per refresh, and keep rendering free of storage access and daemon queries. Lazy-load opt-in project and Docker panels. Render `SnapshotSummary`, `Comparison`, and `Change` records directly. Any management action must build and verify a fresh preview through the current authorization path. [Architecture interfaces](architecture.md#snapshot-and-diff-interfaces)
