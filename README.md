<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/branding/logo-dark.png">
  <img src="assets/branding/logo-light.png" alt="PortSweep" width="440">
</picture>

**Find the services you forgot were running.**

[![PyPI version](https://img.shields.io/pypi/v/portsweep)](https://pypi.org/project/portsweep/)
[![CI status](https://github.com/yuckyou1/PortSweep/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/yuckyou1/PortSweep/actions/workflows/ci.yml)
[![Tested on Python 3.11 to 3.14](https://img.shields.io/badge/python-3.11%20to%203.14-blue)](docs/platforms.md)
[![MIT license](https://img.shields.io/github/license/yuckyou1/PortSweep)](LICENSE)

When a dev server says “address already in use,” PortSweep shows what is listening, where it is bound, and which process owns it. Record sampled activity locally, then review the evidence and preview the impact before authorizing cleanup. PortSweep reads local OS tables without network probes.

## Install

Use a current security-patched Python 3.11–3.14.

For an isolated command-line installation with [pipx](https://github.com/pypa/pipx#install-pipx):

```console
pipx install portsweep
```

To install into an activated virtual environment with pip:

```console
python -m pip install portsweep
```

Check your installation with `portsweep --version`. Find published wheels and checksums in [GitHub Releases](https://github.com/yuckyou1/PortSweep/releases) or [install from source](#install-from-source).

## See it in action

[![PortSweep v0.2.0 dashboard demonstration. Group processes, expand unresolved bindings, and inspect the impact of stopping a process.](assets/branding/dashboard-demo.gif)](assets/branding/dashboard-demo.gif)

The capture uses the v0.2.0 dashboard with synthetic inventory, project, Docker, and snapshot data. The demo disables process actions. [Run the demo](examples/README.md) or read the [v0.2.0 release notes](docs/release-notes-v0.2.0.md).

```console
portsweep scan
portsweep scan --non-loopback
portsweep inspect 5432/tcp
portsweep doctor
```

Group endpoints by verified process instance or narrow the inventory to the bindings relevant to a conflict.

```console
portsweep scan --group process --compact --sort endpoints
portsweep scan --process node --tcp --port 3000
portsweep scan --group process --min-memory 100 --sort memory
portsweep scan --dev --non-loopback
```

Group previews show a few bindings and the number omitted. Run a fresh `portsweep scan --pid PID` for all visible bindings with that observed PID. [Scan filters and evidence](docs/cli.md#scan-inventory)

### Resolve a development port conflict

```console
portsweep check 3000 5432 6379
portsweep free 3000 --dry-run
portsweep free 3000
portsweep free 3000 --suggest
```

`check` uses passive local observations. An unobserved bind can still fail at startup. `free` shows the selected process’s impact and requires an interactive `yes` before termination. Candidate ports stay unreserved. [Developer workflows](examples/port-conflicts.md) · [Exit codes and JSON](docs/cli.md#port-preflight)

### Identify a project or Docker mapping

```console
portsweep projects --compact --process node
portsweep inspect 3000/tcp --project
portsweep docker --port 5432
portsweep check 5432 --docker
```

Project hints come from working-directory markers. Docker mappings come from a verified local Docker transport. Both provide context alongside host socket ownership. [Project and Docker workflows](examples/project-and-docker.md)

On the v0.3.0 development branch, `scan --dev` can recognize project-backed development listeners on unconventional ports. Use `inspect PORT --project` to see the evidence and its limits. [Phase A developer detection](docs/v030/PHASE_A.md)

The development branch also adds `portsweep system` for local CPU, memory and disk capacity. Use `portsweep system --memory --processes --limit 10` to rank application families by observed resident memory. [Phase B resource intelligence](docs/v030/PHASE_B.md)

Use `portsweep docker audit`, `docker storage`, `docker stats` and `docker duplicates` on the development branch to review local Docker lifecycle, accounting, finite resource samples and possible preview overlap. [Phase C Docker resource views](docs/v030/PHASE_C.md)

Use `portsweep diagnose` on the development branch for a quick, read-only view of resource findings and their evidence. Add `--deep` when you need native project attribution, Docker lifecycle detail or storage observations. [Phase D rules and coverage](docs/v030/PHASE_D.md)

### Compare before and after

```console
portsweep snapshot save before-dev
portsweep diff before-dev
portsweep snapshot list
```

Save a baseline before starting a development stack, then compare it with a fresh inventory. The diff reports newly observed bindings, changes in verified process instances, and possible binding transitions. Limited visibility qualifies missing bindings. Named snapshots stay in local SQLite, and JSON omits local identifiers. [Snapshot and diff workflows](examples/network-changes.md)

### Use the workstation dashboard

Install the dashboard extra in your existing pip environment and open `top` in an interactive terminal.

```console
python -m pip install "portsweep[tui]"
portsweep top
```

For a pipx installation, use `pipx install --force "portsweep[tui]"` to reinstall PortSweep with the extra.

Search by name, PID, or port and sort by known RSS or binding count. Expand unresolved observations individually and inspect project markers, local Docker mappings, and saved-state changes from the keyboard. Requesting an impact preview runs fresh verification. Stopping a process requires separate explicit authorization. [Dashboard usage and shortcuts](docs/dashboard.md)

The v0.3.0 development branch opens `top` on a workstation overview and adds process, storage, and diagnostic views alongside Network, Projects, Docker, and Changes. Install `".[tui]"` from the development checkout to try them. [Phase E development and validation](docs/v030/PHASE_E.md)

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

To remove PortSweep, use `pipx uninstall portsweep` for a pipx installation or `python -m pip uninstall portsweep` in the environment where pip installed it. To remove recorded history too, stop active watches and obtain its path with `portsweep storage status` before uninstalling. Remove the identified database and any adjacent SQLite sidecars after backing up anything you want to keep.

## Contribute

Share feedback in [GitHub Discussions](https://github.com/yuckyou1/PortSweep/discussions) or see the [v0.2.0 backlog](docs/roadmap.md).

Read the [CLI reference](docs/cli.md), [contribution guide](CONTRIBUTING.md), or [security reporting policy](SECURITY.md).

Released under the [MIT License](LICENSE).

## Install from source

Check out the `v0.2.0` tag to install the published release from its exact source. To work on current development, follow the [contribution guide](CONTRIBUTING.md).

```console
git clone https://github.com/yuckyou1/PortSweep.git
cd PortSweep
git switch --detach v0.2.0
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

Activate the environment to use `portsweep` directly, or run `python -m portsweep` with the environment's Python. To install the reviewed release wheel, use `python -m pip install dist/portsweep-0.2.0-py3-none-any.whl` or append `[tui]` to a quoted wheel path for the dashboard. Back up recorded history before the first schema 3 write if you may return to v0.1.0. [Release verification](docs/release.md) · [Storage migration](docs/storage.md#schema-and-migration)
