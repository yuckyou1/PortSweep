# v0.3.0 CLI contract

The host, Docker resource and diagnostic commands below describe `0.3.0.dev0`. Phase A adds evidence-based selection to `scan --dev`. Existing command syntax, inventory shape, other filters, summaries, exit status and defaults stay compatible. Existing version 1 schemas for `check`, `projects`, `docker`, `snapshot`, `diff`, and `report` retain keys, types, redaction and meanings. [CLI reference](../cli.md) · [Report schema](../report-schema.md)

## Host and process observations

```text
portsweep system
portsweep system --memory --cpu
portsweep system --disk --disk-path PATH
portsweep system --processes --group tree --limit 25 --json
portsweep system --processes --group project --json
```

Without section flags, show available memory, sampled CPU and capacity for the current verified local volume. With any of `--memory`, `--cpu` and `--disk`, show the selected sections. `--processes` adds a bounded process view when memory or CPU is selected, including processes without observed listeners. `--group application|process|tree|project` requires it. Application grouping uses the observed executable path, tree grouping uses verified temporal parent edges, and project grouping keeps unresolved observations separate from attributed projects.

`--disk-path` takes explicit, repeatable local paths with a bounded count. The platform adapter verifies each path and queries each admitted filesystem once. Memory and filesystem quantities use bytes. CPU percentages carry sampling duration and denominator. Unavailable metrics use null alongside section limitations and coverage counts. Disk failures and per-process CPU have their own reason or status fields. System available memory and summed process working set have distinct meanings. [psutil metric definitions](https://psutil.readthedocs.io/stable/)

`--limit` (1–200, default 20 groups), `--process NAME` (case-insensitive substring), `--sort memory|cpu|name|count`, and `--group` all require `--processes`. Default grouping is `application`. Default sorting is by selected memory or CPU, highest first. Unknown measurements sort last. `--network` adds passive socket association, and `--classify` implies it for Phase A role evidence. `--private-memory` requests bounded private and unique memory probes and requires the memory section and process view. A display limit does not change totals. Disk paths select up to eight local directories, with the current directory as the default. macOS disk inspection reports unsupported until a verified local-path adapter is available.

`--json` emits schema `portsweep.system` version 1 with capture-local references and no identifier opt-in. Exit status is `0` for usable observations including partial results, `1` when every requested section is unavailable or unsupported, `2` for invalid arguments, and `130` on interruption. Inspect per-source status before interpreting totals. [Metric semantics and schema](PHASE_B.md)

## Docker views

```text
portsweep docker --port 5432 --json
portsweep docker audit --json
portsweep docker storage --json
portsweep docker duplicates --project NAME --json
portsweep docker stats --limit 8 --json
```

The first form is the existing mapping command. Put resource options after their subcommand. `--port` and `--compact` apply to mappings. Audit and duplicates support `--project`, `--status` and `--limit`. Audit also sorts by project, name, creation date or status. Stats selects up to 16 observed running containers and can rank the sampled set by name, CPU or memory. Storage's `--virtual-disk` requests default Windows Docker Desktop WSL metadata separately from daemon accounting. Exact flags and separate schemas preserve the mapping contract. [Phase C commands and JSON](PHASE_C.md)

The lifecycle summary covers all retained rows before display limits. Detail fields may be null even when a listing row is usable. Restart counts describe the reported instance. Preview candidates require shared Compose evidence, the same reported image and target binding shape, and different published host-port sets. A candidate carries low confidence about redundancy. [Docker stats documentation](https://docs.docker.com/reference/cli/docker/container/stats/) · [Docker storage documentation](https://docs.docker.com/reference/cli/docker/system/df/)

## Findings

```text
portsweep diagnose
portsweep diagnose --quick --expect-port PORT[/tcp|udp] --address IP --json
portsweep diagnose --deep --category storage --disk-used-percent 90 --disk-path PATH --json
portsweep diagnose --explain network.bind-conflict
```

Quick is the default and runs one bounded pass across the selected network, system, Docker and storage categories. Deep adds project, process, Docker lifecycle detail and daemon storage evidence using separate budgets. `--category` is repeatable. `--severity info|warning` filters output without changing exit status. Use `--explain RULE_ID` for a static rule description without collecting data.

`--expect-port` accepts explicit local requests, up to 16, with TCP as the default protocol. One optional numeric `--address` applies to the requested ports. The passive conflict preflight decides overlap. Disk paths select up to eight verified local directories. Threshold overrides apply to the corresponding selected category and mode. `--json` emits `portsweep.diagnose` v1 with per-source coverage, stable rule IDs, capture-local resource IDs and read-only investigative actions. [Phase D rule catalog, thresholds and JSON](PHASE_D.md)

## Machine-readable output and exits

New commands use separate schemas identified by `schema` and `schema_version: 1`, with `captured_at` in UTC, `coverage`, `limitations`, and `data` or `findings`. Each measurement carries provider, scope, unit, and stationarity or sampling metadata where relevant. Coverage distinguishes `available`, `partial`, `unavailable`, and `unsupported`. Empty data represents a successful observation with no matches. Missing evidence carries null and a reason. Runtime errors use stderr. JSON mode emits one valid, unstyled stdout object, including structured unavailability for requested sources.

Use opaque per-capture references only when needed to join records. Default JSON excludes usernames, absolute paths, executable paths, raw local addresses, PIDs, container IDs and names, project names, image references, volume names and mount sources. Loopback/wildcard scope, ports, counts, role and metric values can remain. Terminal displays sanitize trusted and untrusted strings alike. A future explicit identifier opt-in requires separate review.

Diagnostic exits are `0` for a usable result, including partial observations and informational findings, `1` for no usable requested source, `2` for invalid arguments, and `130` for interruption. Severity does not affect the exit code. Legacy commands retain their own existing exit contracts, including preflight and snapshot-diff distinctions.

`top [--refresh SECONDS] [--no-color]` remains the interactive entry point in Phase E. It starts on Overview and preserves numeric shortcuts for Network, Projects, Docker and Changes. It uses the optional `tui` extra and creates no additional machine-readable output or persistent resource schema. [Dashboard controls](../dashboard.md)
