# PortSweep

Find the services you forgot were running.

When a new server reports “address already in use,” or a daemon keeps listening after you close your editor, PortSweep shows the local endpoint, its binding scope, and the process behind it. Use it to review what is listening on your workstation before deciding what to do.

## Install from source

Use Python 3.11 or newer. From a checkout on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\portsweep.exe --version
```

On Linux or macOS, use `.venv/bin/python` and `.venv/bin/portsweep`. Activate the environment to use `portsweep` directly. The package and executable are both named `portsweep`.

## Usage

```console
portsweep scan
portsweep scan --non-loopback
portsweep scan --tcp
portsweep scan --udp
portsweep scan --sort port
portsweep scan --sort memory
portsweep scan --sort uptime
portsweep inspect 5432
portsweep inspect 5432/tcp
portsweep doctor
portsweep --help
portsweep --version
```

Scan counts reflect the matching inventory rows. `--non-loopback` selects wildcard and specific-interface bindings. Memory and uptime sorts put the largest values first and keep the chosen metric visible in compact layouts. Unknown values sort last. Inspect shows all visible rows on a port, including shared ports. An optional protocol suffix limits the result. Use `--no-color` or `NO_COLOR` for plain output.

Synthetic example:

```text
PortSweep / Local inventory
Proto  Local address   Port   PID  Process        RSS     Uptime  Binding
TCP    127.0.0.1       5432  4204  postgres  31.0 MiB      19m 0s  Loopback
UDP    0.0.0.0         5353     -  -                -           -  Wildcard

TCP listeners: 1  UDP bindings: 1  Associated processes: 1
Non-loopback: 1  Wildcard: 1  Unknown scope: 0  Unresolved owners: 1
Known associated process RSS: 31.0 MiB (1/1 processes).
RSS covers whole processes and can include shared pages.
Binding scope describes local addresses. External reachability is unverified.
Socket visibility: available.
```

Commands return 0 for usable results, including empty or partial inventories, 1 if socket enumeration prevents scan or inspection, and 2 for invalid arguments. `doctor` can report a denied or failed backend and still return a usable diagnostic.

## Watch and history

```console
portsweep watch
portsweep watch --interval 5 --port 5432 --tcp --duration 60
portsweep watch --udp --non-loopback
portsweep watch --record --duration 60
portsweep history
portsweep history --port 5432 --days 7
portsweep history --days 30
portsweep storage status
portsweep storage prune --days 30 --dry-run
portsweep storage prune --days 30
```

Watch samples in the foreground every two seconds by default. It prints a live view on an interactive terminal and writes one view per sample when redirected. `--duration` bounds the run, and Ctrl+C stops it and finalizes a recorded session when storage is available. A slow collection can skip a slot. The view separates missed slots, failed reads, and successful observations.

A TCP match means the current socket table contains an established row that PortSweep can associate with a listener. A connection that lasts several polls can appear in several observations. Short connections can be missed. Partial coverage and ambiguous socket ownership can leave TCP activity unknown. PortSweep observes UDP bindings only. History shows observations and within-session spans with their gaps. It cannot establish continuous uptime between sessions or prove inactivity.

**Recording is opt-in.** `watch` without `--record`, `history`, and `storage status` leave an absent database untouched. Recorded data includes local bindings, verified PID and creation time when available, process names, and sampled TCP activity flags. Executable paths, account names, RSS, and peer endpoints are excluded from history.

The database is `history.sqlite3` under `%LOCALAPPDATA%\PortSweep` on Windows, `$XDG_STATE_HOME/portsweep` or `~/.local/state/portsweep` on Linux, and `~/Library/Application Support/PortSweep` on macOS. PortSweep creates private file and directory modes on Unix and uses inherited profile ACLs on Windows. Backups and copies follow their own permissions.

The main database is capped at 64 MiB, with a transient SQLite rollback journal during writes. Recording stops with an error if the database needs more space. PortSweep suggests keeping 30 days and leaves deletion to you. Prune previews records older than the requested cutoff and asks for `yes`. Use `--dry-run` for preview only, or `--yes` to confirm in non-interactive use. SQLite reuses freed pages, so the file may stay the same size.

## Platform coverage and privacy

- **Windows** is the validated platform. Standard-user tests cover IPv4 and IPv6 TCP and UDP loopback endpoints, IPv4 wildcard UDP, and ownership of those sockets. Protected processes and sandboxed applications can have restricted visibility.
- **Linux** is best effort. psutil can silently omit restricted sockets, and the inventory is limited to the current network namespace.
- **macOS** is best effort. The psutil system-wide backend normally denies unprivileged enumeration. `doctor` reports the restriction. See the [psutil capability notes](https://psutil.io/api/#psutil.net_connections).

PortSweep reads local OS socket and process tables. It performs no network probes, telemetry, process termination, or system changes. It collects no process arguments, process environments, credentials, or packet payloads. Inspect output may contain local addresses, account names, and executable paths. Share redacted copies. Service hints describe process-name and port evidence, and the local bind scope alone cannot establish reachability or vulnerability.

## Development and roadmap

Install `-e ".[dev]"` in the virtual environment for local development. See [contributing](CONTRIBUTING.md) for test, lint, and build commands, and [security reporting](SECURITY.md) for vulnerability reports.

Current builds include inventory, foreground monitoring, and opt-in history. Phase 3 will use this evidence for review suggestions and redacted export. See the [architecture](docs/architecture.md) and [delivery plan and measurements](docs/delivery.md).

MIT licensed.
