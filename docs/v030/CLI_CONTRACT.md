# Proposed v0.3.0 CLI contract

These are Phase 0 proposals. Existing commands and examples remain authoritative until a phase is approved, implemented and verified. `scan`, `check`, `free`, `inspect`, `projects`, legacy `docker`, `top`, `doctor`, `watch`, `history`, `storage`, `snapshot`, `diff`, `idle`, `report`, `kill`, and `cleanup` retain their existing syntax and behavior. The intended `scan --dev` change is the evidence-based selection of matches. Inventory shape, filter combinations, summaries, exit status and defaults stay compatible. Existing version 1 schemas for `check`, `projects`, `docker`, `snapshot`, `diff`, and `report` retain keys, types, redaction and meanings. [Current CLI](../cli.md) · [Current report schema](../report-schema.md)

## Host and process observations

```text
portsweep system
portsweep system --memory --cpu
portsweep system --disk --disk-path PATH
portsweep system --processes --group tree --limit 25 --json
portsweep system --processes --group project --json
```

Without section flags, show available memory, sampled CPU and capacity for the current verified local volume. With any of `--memory`, `--cpu` and `--disk`, show the selected sections. `--processes` adds the bounded process view, including processes without observed listeners. `--group application|tree|project` requires it. Application grouping uses a normalized runtime and verified executable identity, tree grouping uses verified temporal parent edges, and project grouping keeps ambiguous or unverified observations separate. Sort with deterministic tie breaks. Report observed, filtered, emitted, omitted and unreadable counts. A display limit never changes the meaning of totals.

`--disk-path` takes explicit, repeatable local paths with a bounded count. Resolve paths through an approved platform adapter and query each verified filesystem once. Memory and filesystem quantities use bytes. CPU percentages carry sampling duration and denominator. Report null with a machine-readable reason when private/shared memory, per-process CPU, path validation or another metric is unavailable. System available memory and summed process working set have distinct meanings. [psutil metric definitions](https://psutil.readthedocs.io/stable/)

## Docker views

```text
portsweep docker --port 5432 --json
portsweep docker audit --json
portsweep docker storage --json
portsweep docker duplicates --project NAME --json
portsweep docker stats --limit 8 --json
```

The first form remains the existing mapping command, including the same options and schema. The optional first positional token selects a new subcommand. Give each subcommand its own parser and supported filters. Keep exact option matching. Reject cross-mode combinations with usage help. `audit` includes active and inactive records when available. `storage` separates daemon-reported image, container, volume and cache data from optional local virtual-disk metadata. `duplicates` reports clusters and supporting facts, with distinct replicas and environment roles preserved when evidence exists. `stats` is explicit, bounded, and uses a finite sample for selected running containers rather than a stream. It preserves measurement units and source caveats. [Docker storage API changes](https://docs.docker.com/reference/api/engine/version-history/) · [Docker stats documentation](https://docs.docker.com/reference/cli/docker/container/stats/)

Keep lifecycle state, health, reported restart count and time-window restart observations separate. Restart counts and health may be null where a safe data source leaves them out. For duplicate candidates, compare verified daemon scope, Compose project/service, compatible image identity, role and mappings. Recognized replicas, one-off jobs and independently named environments qualify or suppress a finding. A display limit or failed detail request qualifies known counts.

## Findings

```text
portsweep diagnose
portsweep diagnose --disk-used-percent 90 --disk-path PATH --json
```

Report safe checks by default and support explicit scopes once defined. Draft stable rule IDs include `dev.duplicate-listener`, `docker.restart-loop`, `resource.high-usage`, `storage.disk-threshold`, `project.ambiguous-root`, `network.bind-conflict`, and `network.owner-unresolved`. A rule ID identifies the rule independently of display order. Each finding includes `severity`, `confidence`, supporting observation references, limitations and a suggested manual next action. Tag recommendation types as inspection or documentation. A single high CPU sample, ordinary restart, or volume with zero references is insufficient for stronger claims. Thresholds are policy and must be printed in JSON alongside the relevant observation.

## Machine-readable output and exits

New commands use separate schemas identified by `schema` and `schema_version: 1`, with `captured_at` in UTC, `coverage`, `limitations`, and `data` or `findings`. Each measurement carries provider, scope, unit, and stationarity or sampling metadata where relevant. Coverage distinguishes `available`, `partial`, `unavailable`, and `unsupported`. Empty data represents a successful observation with no matches. Missing evidence carries null and a reason. Runtime errors use stderr. JSON mode emits one valid, unstyled stdout object, including structured unavailability for requested sources.

Use opaque per-capture references only when needed to join records. Default JSON excludes usernames, absolute paths, executable paths, raw local addresses, PIDs, container IDs and names, project names, image references, volume names and mount sources. Loopback/wildcard scope, ports, counts, role and metric values can remain. Terminal displays sanitize trusted and untrusted strings alike. A future explicit identifier opt-in requires separate review.

Proposed new exits are `0` for a usable result, including partial observations with explicit coverage and informational findings, `1` for operational failure or no usable requested capability, `2` for invalid arguments, and `130` for interruption. Severity does not affect the exit code. Legacy commands retain their own existing exit contracts, including preflight and snapshot-diff distinctions.
