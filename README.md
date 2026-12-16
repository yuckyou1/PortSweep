<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/branding/logo-dark.png">
  <img src="assets/branding/logo-light.png" alt="PortSweep logo" width="320">
</picture>

# PortSweep

**Your development environment, under control.**

See what owns your development ports, connect running services to projects, and review host and Docker resources from a local CLI or an optional keyboard dashboard.

[![Published version on PyPI](https://img.shields.io/pypi/v/portsweep)](https://pypi.org/project/portsweep/)
[![CI on stable main](https://github.com/yuckyou1/PortSweep/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/yuckyou1/PortSweep/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/github/license/yuckyou1/PortSweep)](LICENSE)

<a href="assets/branding/v030/walkthrough.gif">
  <picture>
    <source media="(max-width: 600px)" srcset="assets/branding/v030/compact.png">
    <img src="assets/branding/v030/walkthrough.gif" alt="PortSweep dashboard showing a development listener, its project, Docker storage, and a diagnostic finding">
  </picture>
</a>

The walkthrough runs the actual dashboard with synthetic workstation data and signals disabled. [Dashboard gallery and keyboard guide](docs/dashboard.md)

An occupied port tells you where to start. PortSweep shows the listener's verified owner when the OS exposes it, adds project and Docker evidence, and lets you inspect the impact before authorizing a supported process action.

## Install

**PyPI currently serves v0.2.0.** This branch documents the local v0.3.0 release candidate, `0.3.0rc1`. The resource and diagnostic commands below require the candidate.

On a supported Python 3.11–3.14 environment, install the published CLI or its dashboard extra.

```console
pip install portsweep
pip install "portsweep[tui]"
```

For the candidate, use its reviewed local wheel. Append `[tui]` inside the quotes for the dashboard.

```console
python -m pip install "./portsweep-0.3.0rc1-py3-none-any.whl[tui]"
portsweep --version
```

From an approved source checkout, install `.` for the core CLI or `".[tui]"` for the dashboard. For the published version, `pipx install portsweep` or `pipx install "portsweep[tui]"` creates an isolated installation. [GitHub releases](https://github.com/yuckyou1/PortSweep/releases)

## Quick start

```console
portsweep scan
portsweep scan --dev
portsweep projects
portsweep system
portsweep top
```

Use `scan --dev` for evidence-backed development hints, including corroborated listeners on unconventional ports. `projects` groups verified listener owners by inferred local project. `system` reports local CPU, memory, and supported filesystem usage. Press `0` for Overview and `1` for Network in `top`, or use `?` for the full keyboard reference. [CLI reference](docs/cli.md)

### Resolve a port conflict

```console
portsweep check 3000 5432 6379
portsweep inspect 3000/tcp --project
portsweep free 3000 --suggest
portsweep free 3000 --dry-run
```

`check` and `--suggest` use passive local observations. Candidate ports remain unreserved, and missing observations can reflect limited visibility. A dry run previews the visible impact. Interactive `free`, `kill`, and the Network dashboard action require separate authorization of the verified target. [Process-management safeguards](docs/management.md)

### Inspect Docker and resource findings

```console
portsweep docker audit
portsweep docker storage
portsweep docker stats --limit 1
portsweep docker duplicates
portsweep diagnose
portsweep diagnose --deep
```

Docker collection is read-only and requires a supported local transport. It reports lifecycle and health details where available, finite statistics, storage categories, and possible preview overlap. Docker-reported reclaimable figures are estimates. Diagnostics explain findings and coverage and suggest read-only next steps. Deep collection adds project, process, and storage evidence and can take longer. [Docker views](docs/v030/PHASE_C.md) · [Diagnostic rules](docs/v030/PHASE_D.md)

### Compare changes

```console
portsweep snapshot save before-dev
portsweep diff before-dev
portsweep watch --record --duration 60
portsweep report history --format json
```

Named snapshots and opt-in watch history use local SQLite. A snapshot diff reports observed changes and qualifies gaps in visibility. [History and storage](docs/storage.md)

## Platform support

| Platform | Verified behavior and limits |
| --- | --- |
| Windows | Local socket inventory and standard-user process management on disposable listeners. Resource views and the local Docker Desktop Linux engine were exercised. VHDX metadata covers the documented default path and cannot identify the running engine's active disk. |
| Linux | Core and dashboard validated in non-root Docker on WSL2. Native Linux daemon and process-management support await separate validation. The guarded pidfd backend requires verified user scope. |
| macOS | Portable read-only commands can return partial or unavailable data. Filesystem capacity, local Docker transport, project-root attribution, named snapshots, and process termination are unsupported by their current adapters. Fresh candidate CI is pending. |

[Detailed platform matrix](docs/v030/PLATFORM_CAPABILITIES.md)

## Safety and privacy

PortSweep has no telemetry and does not probe network reachability. It does not collect process environments, unrestricted command lines, credentials, or packet payloads. Local terminal inspection may show workstation identifiers. Machine-readable reports use their documented redaction defaults. Shared memory and Docker storage estimates do not establish what could safely be reclaimed.

**Windows termination is immediate and can lose unsaved work.** Review the full visible impact before authorizing an action. PortSweep rechecks identity and ownership, then reports process exit and endpoint observations separately. [Safety model](docs/management.md) · [Report schema](docs/report-schema.md)

## Contribute

[Contributing](CONTRIBUTING.md) · [Security reporting](SECURITY.md) · [Discussions](https://github.com/yuckyou1/PortSweep/discussions) · [MIT License](LICENSE)
