# PortSweep

Find the services you forgot were running.

When a new server reports “address already in use,” or a daemon keeps listening after you close your editor, PortSweep shows the local endpoint, its binding scope, and the process behind it. Use it to review what is listening on your workstation before deciding what to do.

Record a foreground watch to collect local evidence, then use `idle --explain` to see which verified listeners deserve manual review. Export inventory or findings as redacted JSON or CSV. On validated Windows systems, a separate cleanup command can terminate a selected process after preview, authorization, and identity revalidation.

## Install from source

Use a current security-patched Python 3.11 or newer. From a checkout on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\portsweep.exe --version
```

On Linux or macOS, use `.venv/bin/python` and `.venv/bin/portsweep`. Activate the environment to use `portsweep` directly. The package and executable are both named `portsweep`.

To install a locally built wheel, run `python -m build` in the development environment and use `python -m pip install dist/portsweep-0.1.0-py3-none-any.whl` in a clean environment. Both `portsweep --version` and `python -m portsweep --version` work outside the checkout. See the [release checklist](docs/release.md) for build pins and the commands to verify after publication.

Uninstall with `python -m pip uninstall portsweep` in the environment where it was installed. History remains on disk. To remove it, stop any running watches and use `portsweep storage status` to find the database before uninstalling. Back up anything you want to keep, then remove the PortSweep history database and its adjacent SQLite sidecars from that directory.

## Usage

See the [full CLI reference](docs/cli.md). Run `python examples/demo.py` from a checkout with PortSweep installed to render a reproducible synthetic example.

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

## Service review and reports

```console
portsweep idle
portsweep idle --days 7 --min-samples 100
portsweep idle --port 5432 --non-loopback --sort memory --explain
portsweep idle --sort uptime
portsweep idle --sort last-activity
portsweep report scan --format json
portsweep report scan --format csv
portsweep report history --format json
portsweep report idle --format json
portsweep report idle --format csv
portsweep report idle --format json --output reports/review.json
```

`idle` matches a fresh, verified listener to recorded observations from one session. Defaults are a seven-day lookback, 100 eligible samples, a 30-minute eligible span, 90% eligible slots, at most one consecutive slot without evidence, and a latest eligible sample within five minutes. A sampled TCP match in the last 30 minutes takes precedence. See `portsweep idle --help` for threshold flags. Memory, uptime, and last-activity sorts are descending with unknown values last.

Synthetic example:

```text
Review candidate / TCP [::1]:5432 / Loopback
  demo-server / PID 4204 / RSS 32.0 MiB / uptime 2h 6m
  One-session span: 30m 0s / eligible: 901/901 / successful: 901
  Failed: 0 / skipped: 0 / longest evidence gap: 0 slots / TCP matches: 0
  No matching TCP activity observed during sufficient eligible samples of one session.
  This service may still be necessary.
```

Reports stream machine-readable output to stdout unless `--output` creates a new file. Create the ignored `reports/` directory before using the example path. Existing files are protected. Local addresses, PIDs, names, and process creation timestamps are redacted by default. `--include-local-identifiers` adds those fields when you need them. See the [report schema](docs/report-schema.md).

## Authorized cleanup

```console
portsweep kill 3000 --tcp --dry-run
portsweep kill 3000 --tcp
portsweep kill 3000 --udp --pid 18452 --timeout 10
portsweep cleanup --dry-run
portsweep cleanup --non-loopback --days 7
```

`kill` resolves a current local binding, previews all visible endpoints of the selected process, and checks protections. Enter declines by default. Type `yes` to authorize, or use `--yes` when running an intentional non-interactive action. Use `--pid` to choose a verified owner when more than one process matches. The action is bound to that process instance and the previewed endpoints. A change requires a new preview and authorization.

`cleanup` groups review candidates by verified process instance. In a terminal, choose individual PIDs and confirm the selected impact preview. Non-interactive cleanup is preview-only.

**Windows termination is immediate and may lose unsaved data.** `--force` uses the same Windows action. Linux has a guarded pidfd backend with SIGTERM by default and SIGKILL only with `--force`. Linux management is best effort and has not been live-validated. macOS management is blocked. After an attempt, PortSweep checks process exit and takes one local socket snapshot to report what remains visible. [Management commands and protection rules](docs/management.md)

## Platform coverage and privacy

- **Windows** is the validated platform. Standard-user tests cover IPv4 and IPv6 TCP and UDP loopback endpoints, IPv4 wildcard UDP, and ownership of those sockets. Protected processes and sandboxed applications can have restricted visibility.
- **Linux** inventory, watch, history, review, and reports were validated in non-root Docker on WSL2. Coverage remains partial because psutil can omit restricted sockets. Native Linux user-scope management remains unverified.
- **macOS** is best effort. The psutil system-wide backend normally denies unprivileged enumeration. `doctor` reports the restriction. See the [psutil capability notes](https://psutil.io/api/#psutil.net_connections).

Inventory, review, reports, and monitoring read local OS socket and process tables. Process management is limited to separately authorized `kill` and `cleanup` actions. PortSweep performs no network probes or telemetry and collects no process arguments, process environments, credentials, or packet payloads. Inspect output may contain local addresses, account names, and executable paths. Share redacted copies. Service hints describe process-name and port evidence, and the local bind scope alone cannot establish reachability or vulnerability.

## Development and roadmap

Install `-e ".[dev]"` in the virtual environment for local development. See [contributing](CONTRIBUTING.md) for test, lint, and build commands, and [security reporting](SECURITY.md) for vulnerability reports.

Current builds include inventory, foreground monitoring, opt-in history, evidence-based review, redacted exports, and explicitly authorized cleanup. See the [architecture](docs/architecture.md) and [delivery plan and measurements](docs/delivery.md).

MIT licensed.
