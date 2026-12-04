# CLI reference

Use `portsweep COMMAND --help` for arguments and defaults. All long options require their full spelling. `--no-color` disables color. Redirected watch writes plain snapshots rather than a live cursor display.

| Command | What it shows or changes |
| --- | --- |
| `scan [--group endpoint or process] [--compact] [filters]` | Current local bindings and associated processes. The observed count covers the whole snapshot. Matching counts and memory honor the selected filters. |
| `inspect PORT[/tcp or /udp]` | All visible matching owners, bindings, and available metadata. |
| `doctor` | Socket collection, metadata capabilities, and local history location. |
| `watch [--interval SECONDS] [--duration SECONDS] [--port PORT] [--tcp or --udp] [--non-loopback] [--record]` | Foreground samples. Two seconds by default. Only `--record` stores observations. |
| `history [--port PORT] [--days DAYS]` | Recorded evidence. Seven-day default. |
| `storage status` | History location, size, schema, and counts. |
| `storage prune --days DAYS [--dry-run or --yes]` | Preview removal and require an interactive confirmation or the exact `--yes` flag. |
| `idle [--port PORT] [--non-loopback] [--days DAYS] [--explain]` | Compare current verified listeners with recent single-session evidence. Use `--help` for configurable thresholds and sort options. |
| `report scan, history, or idle [--format json or csv] [--output PATH]` | Export [versioned records](report-schema.md) to stdout or a new file. Default output is redacted. |
| `kill PORT [--tcp or --udp] [--pid PID] [--dry-run or --yes] [--force] [--timeout SECONDS]` | [Preview and authorize](management.md) one current local process owner. |
| `cleanup [--days DAYS] [--non-loopback] [--dry-run]` | Use review evidence to preview current candidates. An interactive terminal is required to select and authorize individual PIDs. |

Exit 0 generally means usable output, a successful action, preview, or explicit cancellation. Exit 1 indicates an unavailable operation, a refusal, or incomplete management verification. Exit 2 indicates invalid arguments. An interrupted watch or management workflow returns 130 when interrupted by the CLI. An empty usable inventory or missing optional history can return 0 with an explanatory message.

## Scan inventory

The default view lists individual endpoints. `--group process` groups matching endpoints by verified PID and creation time. Each unverified binding stays separate, even when the OS returns the same numeric PID. Grouped output previews up to three matching binds per group, or one with `--compact`. Each protocol’s port list previews up to four distinct ports. To expand, run an endpoint scan with `--pid PID` and add the original filters if you want the same subset. `inspect PORT/tcp` shows all visible TCP owners on that port.

Filters combine with AND:

| Option | Matching rule |
| --- | --- |
| `--tcp`, `--udp` | TCP listeners or UDP bindings respectively. Mutually exclusive. |
| `--non-loopback` | Wildcard and specific-interface binds. Unknown scope is excluded. |
| `--process NAME` | Case-insensitive literal substring of a verified process name. Missing names are excluded. |
| `--pid PID` | Exact observed PID. Rows with unresolved process ownership may match. |
| `--port PORT` | Exact local port. Select the protocol separately if needed. |
| `--min-memory MIB` | Known resident set size of at least the supplied value, in MiB (1,048,576 bytes). Decimals and zero are accepted. Excludes unknown RSS. Covers the whole process, including potentially shared pages. |
| `--dev` | Verified process name or executable evidence for Node.js on TCP 3000, 5173, or 8080, Python on TCP 5000, 8000, 8080, or 8888, or Java on TCP 8080 or 8443. Indicates a development-service candidate. The same runtime and port can serve production traffic. |

`--sort port` is the default, using the smallest matching port for each group. Name and PID sort ascending. Memory, uptime, and endpoint count sort descending. Unknown values sort last for name, PID, memory, and uptime. `--sort endpoints` requires `--group process` and counts matching bindings within each group.

Scope counts, ownership counts, and deduplicated known RSS describe the matching subset. Both views retain the socket coverage and its limitations. An empty subset on a partial snapshot leaves other bindings unverified. Scope describes a local bind and cannot establish external reachability.
