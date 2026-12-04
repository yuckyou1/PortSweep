# PortSweep

Find the services you forgot were running.

When a development server says “address already in use,” PortSweep shows what is listening, which process owns it, and where it is bound. PortSweep is a lightweight, local-first CLI for discovering forgotten background services, auditing listening ports, tracking observed network activity, and safely reclaiming ports.

Use it on the machine you want to inspect. It reads local OS socket and process tables and sends no probes to remote hosts. A foreground watch can record local history so you can review a listener with evidence, then preview and explicitly authorize cleanup if you decide to stop it.

## Install from source

Use a current security-patched Python 3.11–3.14.

```console
git clone https://github.com/yuckyou1/PortSweep.git
cd PortSweep
python -m venv .venv
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\portsweep.exe --version
```

On Linux or macOS:

```sh
.venv/bin/python -m pip install .
.venv/bin/portsweep --version
```

Activate the environment to use `portsweep` directly, or run `python -m portsweep` with the environment's Python. To install a locally built wheel, use `python -m pip install dist/portsweep-0.1.0-py3-none-any.whl`. See the [release checklist](docs/release.md) for the build commands. PortSweep 0.1.0 is available from source at this stage.

## See what owns a port

```console
portsweep scan
portsweep scan --non-loopback
portsweep inspect 5432/tcp
portsweep doctor
```

The following is a condensed, redacted run of the [disposable Windows demo](examples/README.md). The port and PID are replaced with placeholders.

```text
$ portsweep scan --tcp
TCP  127.0.0.1:<port>  PID <pid>  Loopback
$ portsweep inspect <port>/tcp
PID: <pid>
$ portsweep watch --tcp --port <port> --record --duration 0.1
TCP observed (1)
$ portsweep idle --port <port> --explain
Recent TCP activity observed
$ portsweep kill <port> --tcp --pid <pid> --dry-run
Dry run. No termination attempted.
$ portsweep kill <port> --tcp --pid <pid> --yes
Termination requested for PID <pid>. Verifying outcome.
Original process exited. The requested bindings are no longer observed.
```

## Observe, review, and export

```console
portsweep watch --record --duration 60
portsweep history --port 5432 --days 7
portsweep idle --port 5432 --explain
portsweep report idle --format json
portsweep storage status
```

- **Inventory** lists IPv4 and IPv6 TCP listeners and UDP bindings, with process ownership and binding scope where visible. `inspect` lists all visible owners on a port. A non-loopback binding alone cannot establish external reachability.
- **Watch and history** sample in the foreground every two seconds by default. Recording is opt-in. Short TCP connections can fall between samples, and a long connection can appear more than once. UDP activity is unmeasured. Restricted visibility can make activity unknown.
- **Service review** explains which verified listeners have recent TCP matches, enough recorded evidence for manual review, or insufficient evidence. An absence of sampled activity does not establish that a service is unused.
- **Reports** export JSON or CSV with local identifiers redacted by default. Ports, times, and resource usage may remain. An explicit output path creates a new file and protects an existing one.

## Preview before stopping a process

```console
portsweep kill 3000 --tcp --dry-run
portsweep kill 3000 --tcp
portsweep cleanup --dry-run
```

The preview shows the selected process and its visible endpoints. Enter declines the operation. Type `yes` or use the explicit `--yes` flag to authorize `kill`. PortSweep revalidates the pinned process identity and the affected endpoints before acting. A changed target requires a fresh preview and authorization. Interactive `cleanup` requires individual PID selection. In a non-interactive shell, `cleanup` is preview-only.

**Windows termination is immediate and can lose unsaved data.** Review every endpoint in the preview. The post-action check reports process exit and what one subsequent socket snapshot can see. [Management safety and limits](docs/management.md)

## Platform compatibility

| Platform | Inventory, monitoring, history, review, and reports | Process management |
| --- | --- | --- |
| Windows | Validated under a standard user with disposable TCP and UDP endpoints | Validated on disposable processes in an interactive, non-service session |
| Linux | Read-only workflows tested in non-root Docker on WSL2. Restricted sockets may be omitted | Guarded pidfd backend. Native Linux user-scope actions remain unverified |
| macOS | Read-only commands handle backend restrictions. System-wide collection normally requires elevated privileges | Blocked |

See [platform validation](docs/platforms.md) for the environments and CI coverage. Use `--no-color` or `NO_COLOR` for plain output.

## Privacy and removal

PortSweep has no telemetry. It collects no process arguments, process environments, credentials, or packet payloads. Recorded history stays in local SQLite and excludes account names, executable paths, and peer endpoints. Live `inspect` can show local paths and account names. Keep local history and unredacted output private. [Storage paths and retention](docs/cli.md)

To remove PortSweep, run `python -m pip uninstall portsweep` in its installation environment. To remove recorded history too, stop active watches and obtain its path with `portsweep storage status` before uninstalling. Remove the identified database and any adjacent SQLite sidecars after backing up anything you want to keep.

## Contribute

Read the [CLI reference](docs/cli.md), [contribution guide](CONTRIBUTING.md), or [security reporting policy](SECURITY.md).

Released under the [MIT License](LICENSE).
