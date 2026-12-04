# CLI reference

Use `portsweep COMMAND --help` for arguments and defaults. All long options require their full spelling. `--no-color` disables color. Redirected watch writes plain snapshots rather than a live cursor display.

| Command | What it shows or changes |
| --- | --- |
| `scan [--tcp or --udp] [--non-loopback] [--sort port, memory, or uptime]` | Current local bindings and associated processes. Counts honor the filters, and memory totals count each verified process instance once. |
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
