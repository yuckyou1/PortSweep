# Phase D unified resource diagnostics

Phase D starts at accepted commit `ad75b32f174ecc4615e84ac2765c090da42b7658` on `develop/v0.3.0`. The development version remains `0.3.0.dev0`.

## Command and collection modes

```text
portsweep diagnose
portsweep diagnose --quick --expect-port 3000 --expect-port 5353/udp --json
portsweep diagnose --expect-port 3000/tcp --address 127.0.0.1
portsweep diagnose --deep --category storage --disk-used-percent 92 --build-cache-gib 30
portsweep diagnose --category system --severity warning
portsweep diagnose --explain docker.restart-increase --json
```

Quick is the default. `--category network|system|docker|storage` is repeatable. Category selection controls collection, and `--severity info|warning` controls display. The JSON severity summary still counts all evaluated findings. `--expect-port PORT[/tcp|udp]` is an explicit expectation that a local endpoint should be usable. It can be repeated up to 16 times and defaults to TCP. The optional numeric `--address` applies to those requests. The existing passive preflight supplies the assessment. `--disk-path PATH` adds up to eight verified local directory requests, with the current directory used by default. Unsupported combinations and invalid values use the usual usage exit.

`--explain RULE_ID` shows the stable rule's definition with no collection. It accepts `--json` and `--no-color`. Finding IDs are capture-local and use a different namespace. Native project and Compose evidence can appear in results. There is no project-scoped switch for global host and daemon figures.

| Category | Quick | Additional deep evidence |
| --- | --- | --- |
| Network | One passive socket inventory, verified ownership where available, requested preflight | Phase A development classification and local project evidence on the same snapshot |
| System | Physical memory availability and one host CPU sample | Bounded Phase B process inventory, working sets and inferred project grouping |
| Docker | One bounded Phase C lifecycle listing and comparisons | Detail on up to 64 instances. Up to 16 restarting or previously restarted instances can get a second same-container counter observation. |
| Storage | Verified local filesystem capacity | Docker-reported category summaries and optional Windows default-path VHDX metadata |

Deep still uses one host CPU sample. Per-process CPU, Docker statistics, history queries and disk scans stay outside this diagnostic capture. Lifecycle and storage use separate bounded queries, with independent local-endpoint verification. Storage summaries are daemon-level and carry no per-container allocation claim.

Exit `0` means at least one requested source was usable, including a partial observation. Exit `1` means every requested source was unusable. Usage errors use `2`, and interruption uses `130`. Severity is independent of exit status. An empty filtered result means no findings met the requested scope and severity. Collector coverage remains visible.

## Thresholds

Thresholds are operational heuristics. Boundary comparisons are inclusive. Defaults and overrides are emitted in JSON. Sizes in flags use binary units.

| Flag or policy | Default | Interpretation |
| --- | ---: | --- |
| `--disk-used-percent` | 90% | Local filesystem or observed VHDX host filesystem utilization |
| `--memory-available-percent` | 10% | Available physical memory at or below this share of total |
| `--cpu-used-percent` | 90% | Host busy percentage in one sample |
| `--working-set-mib` | 2,048 MiB | Known summed resident memory in a family or project, deep only |
| `--inactive-containers` | 100 | Sum of observed created, exited and dead states |
| `--build-cache-gib` | 20 GiB | Reported cache bytes, deep only |
| Image storage | 50 GiB | Daemon-reported image category |
| Writable layers | 10 GiB | Daemon-reported container writable-layer category |
| Reclaimable estimate | 20 GiB | One category's estimate, evaluated independently |
| Virtual disk | 100 GiB | Logical file length at the documented default path |
| Preview candidate | 2 containers | Minimum cluster size after Phase C comparison rules |

Positive integer thresholds are validated at parse time. Percent flags accept 1–100, inactive counts 1–5,000, and the configurable size flags 1–999,999. A category must be selected before overriding its thresholds. The two deep-only overrides require `--deep`. Swap availability and process RSS retain the Phase B provider definitions. Docker category figures and VHDX allocation retain the Phase C definitions. [Phase B metric definitions](PHASE_B.md) · [Phase C storage accounting](PHASE_C.md)

## Rule catalog

Severity measures practical urgency. **Warning** highlights observed contention, pressure or health evidence worth prompt review. **Info** covers context, a single busy CPU sample, possible overlap and visibility gaps. Confidence rates the stated evidence. **High** means a direct, valid observation or a verified comparison. **Medium** reflects an inference such as project association or potential bind overlap. **Low** identifies plausible alternatives with weaker corroboration. A high-confidence storage estimate remains an estimate.

| Stable rule ID | Severity | Confidence | Trigger |
| --- | --- | --- | --- |
| `network.bind-conflict` | Warning | Medium | Explicit expected endpoint has a passive overlapping binding. |
| `network.bind-ambiguous` | Info | Low | Explicit expectation has ambiguous scope or owner evidence. |
| `network.expectation-unassessed` | Info | High | Coverage cannot assess an explicit expectation. |
| `network.owner-unresolved` | Info | High | One or more bindings lack a verified process instance. |
| `network.identity-inconsistent` | Info | High | A reported owner changed or contradicts another observation. |
| `dev.wildcard-listener` | Info | Medium | Phase A development evidence supports a wildcard TCP listener. |
| `dev.duplicate-listener` | Info | Low | Verified development processes share project, executable and runtime evidence and use different TCP port sets. |
| `project.ambiguous-listener-root` | Info | High | Listener classification found ambiguous native project evidence. |
| `system.memory-low` | Warning | High | Available physical memory reaches the low threshold. |
| `system.cpu-sample-high` | Info | High | One valid CPU sample reaches the utilization threshold. |
| `system.large-working-set` | Info | High | Known resident memory reaches the application-family threshold. |
| `project.large-working-set` | Info | Medium | Known resident memory reaches the threshold in an inferred project group. |
| `project.ambiguous-root` | Info | High | Phase B process attribution encountered ambiguous roots. |
| `storage.disk-threshold` | Warning | High | An admitted local filesystem reaches the utilization threshold. |
| `docker.engine-unavailable` | Info | High | The requested lifecycle collector could not obtain usable evidence. |
| `docker.incomplete-visibility` | Info | High | A container listing or the bounded deep detail is partial. |
| `docker.inactive-accumulation` | Info | High | The observed inactive count reaches the configured threshold. |
| `docker.restarting` | Info | High | The daemon lists restarting containers. |
| `docker.restart-increase` | Warning | High | Two ordered observations of the same full identity and creation time report a higher counter. |
| `docker.unhealthy` | Warning | High | Selected details report unhealthy status. |
| `docker.preview-overlap` | Info | Low | Phase C reports a possible Compose preview overlap. |
| `docker.ambiguous-project` | Info | High | A Compose service label is present without a project label. |
| `docker.image-storage` | Info | High | Docker's image category reaches its threshold. |
| `docker.build-cache-storage` | Info | High | Docker's build-cache category reaches its threshold. |
| `docker.writable-layer-storage` | Info | High | Docker's aggregate writable-layer category reaches its threshold. |
| `docker.reclaimable-reported` | Info | High | A category's daemon-estimated reclaimable storage reaches its threshold. |
| `docker.volumes-outside-active-count` | Info | High | The reported local-volume total exceeds the reported active count. |
| `docker.virtual-disk-large` | Info | High | Logical file length at the documented Windows default path reaches its threshold. |
| `docker.virtual-disk-host-capacity` | Warning | High | The observed VHDX candidate's host filesystem reaches the utilization threshold. |
| `coverage.source-limited` | Info | High | A requested non-lifecycle source has limited coverage. The finding uses that source's category. |

Listener scope does not establish external reachability. Shared sockets away from an explicit expectation do not independently trigger conflict findings. Native working sets can include shared pages. A restarted count increase confirms a change during the observed interval, without attributing the cause or frequency after the interval. Docker's writable-layer summary cannot isolate bytes attributable to inactive containers. Volume counts neither identify individual volumes nor establish disposability. VHDX logical length gives no active-disk attribution or physical recovery estimate. [Docker restart policies](https://docs.docker.com/engine/containers/start-containers-automatically/) · [Docker storage summary](https://docs.docker.com/reference/cli/docker/system/df/)

## Capture, coverage and privacy

`diagnose_collect` adapts the existing collectors into timestamped observations. It runs each requested source once, with one bounded worker per source and a separate native enrichment pass in deep mode. Independent sources can return while another fails. Each worker has an explicit foreground deadline. The native pass reuses the collected socket and process snapshots, and one attribution cache supplies Phase A and Phase B project evidence. Docker detail is batched under its own list deadline. Docker storage and the Windows disk probe run independently. Docker CLI subprocesses receive the cancellation event. A platform call that the OS cannot interrupt can outlive the foreground wait in its daemon worker.

Quick budgets are 1.8 seconds for sockets, 1.2 for memory, 1.0 for host CPU, 1.4 for filesystems and 1.95 for Docker lifecycle. Deep adds six seconds for process sampling, 5.5 for the lifecycle path, 16 for Docker storage, 2.4 for the Windows disk probe and three for native enrichment after the primary observations. These are source bounds, with a short cancellation grace and caller overhead. The socket path retains up to 8,192 endpoint rows and attempts at most 1,024 owner reads. Phase B and C caps apply to their respective collectors.

Coverage states are `available`, `partial`, `unavailable`, `unsupported`, `timed_out`, `stale` and `skipped`. Partial observations can support positive findings within the retained evidence. A timestamp older than 30 seconds at report completion, an invalid timestamp, or a materially future timestamp cannot support metric findings. The coverage and limitation fields explain refusals and skipped collection. Conflicting socket identities lose verified ownership. Docker counter comparison requires the same full ID, creation time and ordered observations.

Rules run after collection and perform no I/O. They emit static, read-only investigative commands. No finding authorizes management, changes system configuration or recommends resource deletion. The report does not persist observations. It omits raw PIDs, Docker IDs, process names, usernames, image names, arbitrary labels, bind addresses, absolute paths, arguments and environments. Evidence values are selected measurements or controlled descriptions. Ports are included where relevant.

## JSON contract

`portsweep.diagnose` version `1` includes UTC capture and completion times, mode, requested categories, platform capability indicators, thresholds, per-source coverage, severity summary, and findings. `--explain --json` emits `portsweep.diagnose.rule` version `1`.

Each finding has a stable `rule_id`, capture-local `id`, category, severity, confidence, title, explanation, affected-resource references, evidence, limitations, and a `suggested_action` tagged `read_only_inspection`. Evidence references a key in the coverage object and includes observation time, source coverage and selected values. Identical rule/resource combinations collapse to one finding. Ordering is warning before info, then category, rule ID, and capture-local resource references. Filtering keeps that order and preserves IDs within the capture. The terminal shows up to 20 matching findings. JSON returns all evaluated findings matching the severity filter within the source caps.

## Synthetic CLI demonstrations

These excerpts use the actual diagnose CLI with the regression fixture. It contains 544 fictional containers including 529 inactive, three restarting, related preview groups, a 223.93 GiB logical VHDX, and a filesystem at 92%. The Docker categories reproduce 165 images, 133.9 GB image storage, 54.69 GB build cache, and 169 volumes. The network sample has development servers on unconventional ports and an unresolved endpoint. The fixture uses invented metadata and never creates Docker resources.

```text
$ portsweep diagnose --quick --expect-port 18411
Diagnostics  quick  3 warning  9 informational
sockets partial  memory available  cpu available  filesystems available  docker lifecycle available

WARNING  An expected endpoint has an observed binding  (network.bind-conflict)
The passive preflight found a binding that may overlap the requested endpoint. Confidence medium.
  Investigate with portsweep check PORT

$ portsweep diagnose --deep --expect-port 18411
Diagnostics  deep  6 warning  23 informational

WARNING  A container restart counter increased  (docker.restart-increase)
  observed increase 1
  Investigate with portsweep docker audit

$ portsweep diagnose --deep --category storage
Diagnostics  deep  2 warning  7 informational
filesystems available  docker storage available  virtual disk available

INFO  Docker reports substantial build cache  (docker.build-cache-storage)
The daemon's rounded build-cache category reached the selected threshold. Confidence high.
  category build_cache  reported bytes 50.9 GiB  threshold bytes 20.0 GiB
  Investigate with portsweep docker storage
```

The `--quick --category network --expect-port 18411 --json` demonstration includes this finding projection:

```json
{
  "rule_id": "network.bind-conflict",
  "id": "finding-1",
  "category": "network",
  "severity": "warning",
  "confidence": "medium",
  "affected_resources": ["endpoint-2", "expectation-1"],
  "suggested_action": {"kind": "read_only_inspection", "command": "portsweep check PORT"}
}
```

## Platform and regression validation

| Environment | Full regression suite |
| --- | --- |
| Native Windows, Python 3.12.3 | 565 passed, 8 skipped |
| Non-root Linux Docker on WSL2, Python 3.12.16, kernel `5.15.167.4-microsoft-standard-WSL2` | 551 passed, 22 skipped |

The suite added 27 passing cases on each environment. The Windows live checks cover local host sources and Docker Desktop's local Linux Engine. The Linux test environment ran at UID 1000 with an offline, read-only workspace mount and no host Docker socket. Its installed-wheel check exercised partial diagnostic output when Docker was unavailable. Native Linux daemon behavior and macOS live diagnostics remain unverified. Existing Windows handle and Linux user-scope process management restrictions remain in force.

Tests exercise an owned loopback listener, expected ports and address scope, multi-owner ambiguity, duplicate and reused PIDs, malformed and stale metrics, remote Docker refusal, denied sources, a changed container identity and restart counter, timeout isolation, cancellation of a disposable subprocess, and JSON privacy. Quick mode tests forbid deep collection and management entry points. Phase C Docker projection and output-cap regressions also run in the full suite. Ordinary scan, legacy Docker and system overview leave the diagnostic modules unloaded.

## Performance

These native Windows measurements use fresh CLI interpreters from an unrelated temporary directory. Output was captured and the benchmark retained only timings and source status. The median and nearest-rank p95 are in milliseconds. At these trial counts, p95 is the largest observation.

| Diagnostic path | Trials | Median / p95 |
| --- | ---: | ---: |
| Quick, all categories | 9 | 1,885.2 / 2,668.7 |
| Deep, all categories | 3 | 14,928.2 / 17,897.8 |
| Quick network | 5 | 585.1 / 829.8 |
| Quick system | 5 | 683.7 / 796.3 |
| Quick Docker | 5 | 1,663.6 / 2,040.0 |
| Quick storage | 5 | 350.4 / 439.4 |
| Deep storage | 3 | 8,270.1 / 9,384.0 |

The quick median met the approximate two-second target. Docker lifecycle reached its deadline once, and the other four quick sources remained available. Deep mode took several seconds and retained partial lifecycle, working-set and storage coverage. One of three all-category deep runs timed out the Docker storage source and retained a usable report. All three storage-only deep runs returned partial daemon accounting and usable VHDX metadata. Select a category to focus the capture.

| Synthetic containers and sockets | Rule evaluation median / p95 (ms) | JSON serialization median / p95 (ms) | Peak traced Python memory |
| --- | ---: | ---: | ---: |
| 544 each | 3.09 / 3.67 | 0.43 / 0.50 | 428 KiB |
| 1,000 each | 4.86 / 5.21 | 0.43 / 0.49 | 446 KiB |
| 5,000 each | 19.14 / 23.72 | 0.45 / 0.68 | 446 KiB |

Synthetic calculations used nine trials per operation and a fixed grouping pattern that emitted 144 findings at every scale. Report-building peaks exclude prebuilt input and native allocations. The 50 ms collector-budget fixture returned in 62.2 ms with an independent observation retained. Cooperative cancellation reaped the owned, disposable child 1.1 ms after requesting cancellation in the measured run.

| Existing route | Trials per revision | Phase C median / p95 | Phase D median / p95 |
| --- | ---: | ---: | ---: |
| Ordinary scan | 15 | 505.9 / 591.1 | 487.9 / 646.8 |
| System overview JSON | 15 | 643.1 / 744.7 | 646.5 / 720.2 |
| Legacy Docker mapping JSON | 15 | 525.1 / 559.6 | 513.2 / 555.6 |
| Docker audit JSON, four details | 9 | 1,208.1 / 1,339.7 | 1,201.4 / 1,258.3 |

The pairs alternated order and used source from the exact Phase C Git archive. The diagnostic collectors stayed unloaded on the legacy routes. The first ordinary-scan pair set showed a lower median and a higher tail sample. A second identical paired scan run produced 482.8 / 537.8 ms for Phase C and 483.8 / 555.4 ms for Phase D. The tail gap fell from 55.7 to 17.6 ms and median latency was comparable. These small samples leave uncertainty in the scan tail, with no demonstrated material steady-state regression.

## Packaging and checkpoint

Ruff lint and format checks passed. Distribution validation builds the wheel and normalized source archive from the exact local commit, inspects archive contents, checks metadata with strict Twine, and exercises offline wheel installation outside the source tree. Core dependency declarations, optional Textual support and persistent storage schemas remain unchanged.

**GO for Phase E after owner approval.** Reuse the diagnostic model in the dashboard, keep slow collectors out of synchronous refresh, and display independent source freshness. Preserve the read-only recommendation boundary. Longitudinal restart trends, per-volume identity and active VHDX attribution remain outside the evidence collected here.
