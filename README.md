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

## Platform coverage and privacy

- **Windows** is the validated platform. Standard-user tests cover IPv4 and IPv6 TCP and UDP loopback endpoints, IPv4 wildcard UDP, and ownership of those sockets. Protected processes and sandboxed applications can have restricted visibility.
- **Linux** is best effort. psutil can silently omit restricted sockets, and the inventory is limited to the current network namespace.
- **macOS** is best effort. The psutil system-wide backend normally denies unprivileged enumeration. `doctor` reports the restriction. See the [psutil capability notes](https://psutil.io/api/#psutil.net_connections).

PortSweep reads local OS socket and process tables. It performs no network probes, telemetry, process termination, or system changes. It collects no process arguments, process environments, credentials, or packet payloads. Phase 1 keeps observations in memory. Inspect output may contain local addresses, account names, and executable paths. Share redacted copies. Service hints describe process-name and port evidence, and the local bind scope alone cannot establish reachability or vulnerability.

## Development and roadmap

Install `-e ".[dev]"` in the virtual environment for local development. See [contributing](CONTRIBUTING.md) for test, lint, and build commands, and [security reporting](SECURITY.md) for vulnerability reports.

Phase 1 covers current-state inventory and diagnostics. Phase 2 plans foreground watching, opt-in SQLite history, evidence-based review suggestions, and JSON/CSV reports. See the [architecture](docs/architecture.md) and [delivery plan](docs/delivery.md).

MIT licensed.
