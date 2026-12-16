# PortSweep v0.3.0 release notes

**Your development environment, under control.** PortSweep v0.3.0 adds project-aware resource inspection while preserving the passive port inventory and the existing explicit process-management workflow.

- **Developer evidence.** `scan --dev` combines verified process identity, listeners, and bounded local project and runtime hints. Project roots remain inferred and may be unavailable or ambiguous.
- **Host resources.** `system` reports local CPU, physical memory, and supported filesystem usage. Optional process views include programs without listening sockets. Working set, private memory, and per-process CPU retain their measurement limits.
- **Docker.** Local read-only lifecycle, storage, finite statistics, and potential preview-overlap views are available. Docker-reported reclaimable space is an estimate. The optional Windows default WSL VHDX view keeps logical file length, reported allocation, and filesystem capacity separate.
- **Diagnostics.** `diagnose` and `diagnose --deep` report evidence, confidence, coverage, and manual investigative steps. Deep collection is on demand.
- **Dashboard.** `top` opens an Overview and adds Processes, Storage, and Diagnostics alongside Network, Projects, Docker, and History / Changes. Background collectors are bounded. Stale results, timeouts, and unsupported sources remain visible.
- **Performance and safety.** A bounded Windows parent snapshot reduces repeated OS calls. Diagnostic enrichment can overlap independent Docker collection. The Linux management backend rechecks the executable; Windows and Linux history reject linked directory ancestry; the Docker query helper admits read-only inventory operations.

## Install and upgrade after publication

Use Python 3.11–3.14. Install the CLI or optional dashboard in an isolated environment.

```console
python -m pip install --upgrade "portsweep==0.3.0"
python -m pip install --upgrade "portsweep[tui]==0.3.0"
portsweep --version
portsweep top
```

The v0.2.0 history database remains compatible. Back up the closed database before an upgrade if preserving an independent copy matters. If moving from v0.1.0 and you may downgrade, review the [schema 3 migration](https://github.com/yuckyou1/PortSweep/blob/v0.3.0/docs/storage.md#schema-and-migration). Windows and Linux state directories must be ordinary verified local paths. [Platform matrix](https://github.com/yuckyou1/PortSweep/blob/v0.3.0/docs/v030/PLATFORM_CAPABILITIES.md)

Windows process management was exercised on disposable listeners. Linux container validation on WSL2 is scoped to that environment. Native Linux daemon and termination verification remain separate, and macOS keeps its capability restrictions. Docker integrations remain read-only. [Management safeguards](https://github.com/yuckyou1/PortSweep/blob/v0.3.0/docs/management.md) · [CLI reference](https://github.com/yuckyou1/PortSweep/blob/v0.3.0/docs/cli.md)
