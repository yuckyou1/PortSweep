# Report schema v1

`portsweep report {scan,history,idle} --format {json,csv}` uses UTC timestamps with a `Z` suffix and stable field names. JSON writes one document. CSV writes one header, one metadata row even for empty results, then one row per endpoint. Scan and history order by port and stable endpoint fields. Idle also accepts its terminal sort and policy flags.

The v0.2.0 development scan layouts and process filters apply to the terminal `scan` command. `report scan` retains its endpoint-level records, existing filters, and default redaction.

| Document field | Meaning |
| --- | --- |
| `schema_version`, `source`, `generated_at` | Version 1, command source, and generation or inventory timestamp. |
| `local_identifiers_included` | Boolean opt-in for address, PID, process name, and creation time. |
| `coverage` | Scan and idle include collector status and notes. Idle also reports whether the history database exists. History includes recorded-session coverage totals or `missing_history`. |
| `summary` | Endpoint count for scan and history or review and deduplicated current RSS totals for idle. |
| `thresholds`, `limitations` | Idle policy or null, and sampling and reachability limitations. |
| `records` | Ordered endpoint records, possibly empty. |

| Record fields | Meaning |
| --- | --- |
| `endpoint`, `protocol`, `ip_version`, `port`, `binding_scope` | Report-local row number and local bind properties. |
| `current`, `identity_verified` | Snapshot presence and ownership evidence. History leaves `current` null. |
| `local_address`, `pid`, `process_created_at`, `process_name` | Optional local identifiers, null by default. |
| `rss_bytes`, `uptime_seconds` | Current process metadata when available. History does not store them. |
| `classification`, `reasons` | Stable evidence code and idle explanation list. Scan has no classification. |
| `first_observed_at`, `last_observed_at`, `last_tcp_activity_at`, `seconds_since_tcp_activity` | Recorded observation times and time since the most recent match, including the fresh review snapshot where applicable. |
| `eligible_samples`, `successful_samples`, `failed_samples`, `skipped_samples`, `scheduled_slots`, `longest_gap_slots`, `clock_changed`, `span_seconds`, `tcp_matching_samples`, `visible_samples`, `sessions` | Where applicable, sample/window evidence. Idle window counters cover one session; history summarizes sightings across sessions and sums within-session spans. History-level failures and skipped slots are reported under `coverage`. |

Idle classification codes are `recent_tcp_activity`, `review_candidate`, `insufficient_coverage`, `ambiguous_ownership`, `historical_process_absent`, `historical_endpoint_not_visible`, `udp_unmeasured`, and `unknown`. History uses `tcp_activity_observed`, `no_tcp_activity_sampled`, `insufficient_coverage`, `udp_unmeasured`, or `unknown`.

JSON uses null for redacted, unavailable, or inapplicable fields. CSV uses empty cells for null, lower-case booleans, and JSON text for arrays and objects. Its `record_type` is `metadata` or `endpoint`. Version, source, timestamp, and redaction mode repeat on each endpoint row. CSV neutralizes formula-like text and escapes control characters.

Reports omit usernames, executable paths, peer endpoints, credentials, process arguments, and payloads. `--output` requires an existing parent directory and creates a new file exclusively. After a write error, inspect the new path for a partial file before retrying. Diagnostics use stderr.
