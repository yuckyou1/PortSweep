# Phase B system resource intelligence

Phase B started from the accepted Phase A commit `52ab46e01fbdab10ee543838c6db5f24f3eb2faf` on `develop/v0.3.0`. The development version is `0.3.0.dev0`.

## Commands

| Command | Observation |
| --- | --- |
| `portsweep system` | Compact physical memory, paging, sampled host CPU and the current directory's verified local filesystem. |
| `portsweep system --memory`, `--cpu`, `--disk` | Select one or more independent metric sources. |
| `portsweep system --disk --disk-path PATH` | Measure admitted local directories' filesystems. Repeat for up to eight directories. |
| `portsweep system --memory --processes --limit 10` | Rank application families by observed RSS. Non-listening processes are included. |
| `portsweep system --cpu --processes --sort cpu` | Rank application families by sampled CPU. |
| `portsweep system --memory --processes --group project` | Group by locally inferred marker root. Unresolved entries form their own group. |
| `portsweep system --processes --group tree` | Group by ancestry observed among the sampled processes. |
| `portsweep system --memory --processes --group process --process python` | Show individual instances with a case-insensitive name filter. Terminal rows can show PID. |
| `portsweep system --memory --processes --private-memory` | Attempt Windows private bytes or USS where the provider returns them. These are separate columns. |
| `portsweep system --processes --network --classify` | Add passive endpoint evidence and Phase A classifications. `--classify` implies `--network`. |
| `portsweep system --json` | Emit redacted schema v1. Combine with any supported selection. |

`--group application|process|tree|project`, `--sort memory|cpu|name|count`, `--process TEXT`, and `--limit 1..200` require `--processes`. The default is 20 application groups ranked by memory, or CPU with a CPU-only selection. Known numeric values sort ahead of unknowns. Filtering applies before grouping. The group limit only changes the emitted groups. Resource totals cover the matching verified sample before the display limit. `--no-color` works on this route.

Exit `0` means at least one requested section was usable, which includes partial observations. Exit `1` means all requested sections were unavailable or unsupported. Usage errors use `2`. Ctrl+C returns `130` with a diagnostic on stderr and cancels collection.

## Measurement and grouping

| Metric | Interpretation |
| --- | --- |
| Physical memory | `used = total - available`. Available is the provider's estimate of memory usable without swapping. Zero and unavailable have distinct representations. |
| Paging | Linux reports swap. Windows reports a psutil page-file estimate. A system without swap can report zero capacity. |
| RSS | Windows working set and Unix resident set, in bytes. Each verified process contributes once within a grouping. Shared pages can appear in multiple processes. Summed RSS measures neither unique resident memory nor bytes reclaimable by termination. |
| Private memory and USS | Windows private bytes use the provider's private field when present. USS is the provider's unique resident footprint where supported. This release leaves unavailable values null and omits PSS and shared-memory accounting. |
| Host CPU | Delta across logical CPUs over a requested 200 ms wait. Linux iowait is counted as non-busy and separately reported guest counters are skipped to avoid duplication. Windows overlapping DPC and interrupt counters are excluded. Returned sample duration reflects elapsed time. Invalid, zero-progress or reset counters give unavailable utilization. |
| Process CPU | Delta of user and system CPU seconds divided by elapsed wall-clock sample time, multiplied by 100. The basis is one logical CPU, so a multithreaded process can exceed 100%. The first sweep captures identity and metrics. The second follows a 200 ms wait, so a given process's elapsed window can be longer. New processes outside the first sweep are outside that capture. Exited, reused and reset identities have no CPU percentage. First-sweep RSS remains an observation of the earlier verified instance. |
| Windows disk | Fixed local drive capacity from `GetDiskFreeSpaceExW`, using the current caller's capacity and available bytes. Used is the difference, subject to quota. Verified volume GUIDs deduplicate local aliases. |
| Linux disk | `fstatvfs` on a verified, pinned local directory. Used is total minus all free blocks. Available excludes blocks reserved by the filesystem, and percent is used divided by used plus available. Device IDs deduplicate aliases such as bind mounts. |

See [psutil metrics](https://psutil.readthedocs.io/stable/) · [Windows capacity API](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getdiskfreespaceexw) · [Python filesystem counters](https://docs.python.org/3/library/os.html#os.statvfs).

Application families use the observed absolute executable path of verified instances. The same executable can serve unrelated applications or projects. Name-only observations remain independent. A process tree follows parent IDs only when both sampled instances were verified and the parent was observed to be strictly older. Missing, tied and inconsistent parent identities leave edges unresolved. A root describes the observed portion of a tree.

Project groups reuse Phase A's verified CWD and bounded local marker discovery. The nearest corroborated marker can distinguish nested projects or workspaces. Each association needs its own evidence, including for non-listening children. Known browser, system, Docker, WSL and database identities are excluded from project inference. These are inferred associations. An observed project may include several application families. Container resources remain outside native host process totals.

The optional network join reads the local socket table once, then associates observed TCP listeners and UDP bindings using verified process creation identity. On a partial or denied table, a missing matching observation remains unknown. The development totals count applicable Phase A evidence and exclude conventional-port-only guesses. A process can have an inferred project and unknown service classification.

System counters describe what psutil can see from the current OS or VM. A Linux container can expose host-level CPU and memory counters alongside a namespace-limited process inventory. This release does not normalize those counters against cgroup quotas.

## Redacted JSON v1

| Field | Meaning |
| --- | --- |
| `schema`, `schema_version`, `captured_at` | `portsweep.system`, `1`, and the UTC time when the collection began. Sources can be observed at different times. |
| `platform`, `units` | Runtime name, capability indicators, bytes, seconds, and percentage bases. Indicators describe the collector policy. Actual data depends on section status. |
| `sections.<name>` | A selected `memory`, `cpu`, `disk` or `processes` section with `status`, `limitations` and `data`. Status is `available`, `partial`, `unavailable` or `unsupported`. An unavailable source can have empty data. |
| Memory and CPU | Memory exposes `physical` and `paging` capacity objects. CPU exposes logical and physical counts, `used_percent` and `sample_seconds`. |
| Disk | `volumes` contains capacity objects with capture-local IDs. A capacity object has `total_bytes`, `used_bytes`, `available_bytes` and `used_percent`. `unavailable` lists request indices and refusal reasons. |
| Processes | `coverage` counts enumerated, attempted, verified, filtered, unreadable, exited, changed and omitted PIDs, alongside attribute availability. `group_count` includes groups outside the display limit. Group metrics and `observed_totals` use `{value, measured}` for sums and coverage. |
| Per-process fields | Local `id`, selected metrics, optional `cpu_status` and sample duration. With ancestry, `parent` resolves to another emitted row or is null. Project mode adds attribution method and confidence. Optional network mode adds `observed_bindings`. Classification mode adds category, confidence, evidence, runtime, limitations and development totals. |

Null means a selected measurement is missing or unverified. Metric-selection flags control which fields are requested. JSON omits paths, project and process names, usernames, raw PIDs, creation times, interface addresses, and socket ports. The capture-local IDs support references inside one response and can change between responses. Existing JSON schemas stay independent.

## CLI demonstration

These excerpts come from running the Phase B CLI with synthetic source fixtures. PIDs, labels and metrics are synthetic.

```text
$ portsweep system
Memory  12.0 GiB used / 32.0 GiB total  20.0 GiB available  (37.5%)
Swap  1.0 GiB used / 8.0 GiB total  7.0 GiB available  (12.5%)
CPU  12.5% used  16 logical / 8 physical
Disk demo-volume  160.0 GiB used / 256.0 GiB total  96.0 GiB available  (62.5%)

$ portsweep system --memory --processes --limit 3
Processes  4 matched / 4 enumerated  3/3 application groups shown
browser  2 process(es)  RSS 962.0 MiB (2/2)
node  1 process(es)  RSS 188.0 MiB (1/1)
python  1 process(es)  RSS 64.0 MiB (1/1)
RSS can count shared pages more than once.

$ portsweep system --cpu --processes --limit 2
CPU  12.5% used  16 logical / 8 physical
Processes  4 matched / 4 enumerated  2/3 application groups shown
node  1 process(es)  CPU 22.5% (1/1)
python  1 process(es)  CPU 8% (1/1)

$ portsweep system --disk
Disk demo-volume  160.0 GiB used / 256.0 GiB total  96.0 GiB available  (62.5%)

$ portsweep system --memory --processes --group project
Processes  4 matched / 4 enumerated  2/2 project groups shown
Unknown project  2 process(es)  RSS 962.0 MiB (2/2)
demo-store  2 process(es)  RSS 252.0 MiB (2/2)

$ portsweep system --memory --processes --process python --group process --network
python (PID 104)  1 process(es)  RSS 64.0 MiB (1/1)  observed bindings 0 (1/1 measured)
```

The same synthetic transcript's `--memory --processes --limit 1 --json` response contains this group, reformatted from stdout.

```json
{
  "id": "group-1",
  "count": 2,
  "metrics": {"rss_bytes": {"value": 1008730112, "measured": 2}},
  "project_attributed": null,
  "processes": [
    {"id": "process-1", "rss_bytes": 744488960},
    {"id": "process-2", "rss_bytes": 264241152}
  ]
}
```

## Safety and platform evidence

- Native Windows and non-root Linux in Docker on WSL2 both exercised an owned Python child with no listener. The test verified RSS for that instance and let it exit through stdin. Windows also verified that two directories on the same drive yield one volume. The Linux wheel returned one volume for the repeated local tmpfs request.
- Automated cases cover rapid exit, permission failure, PID reuse before and after reads, resets and invalid samples, cancellation, oversized PID lists, cycles and tied timestamps, infrastructure exclusion, missing network evidence, hostile terminal metadata, JSON redaction, and lazy imports on ordinary scan. The broader suite retains the existing process management cases.
- Disk admission rejects remote or otherwise unverified paths, links and junctions. No recursive walks, process environment reads, unrestricted arguments, resource persistence, or process management are involved in `system`.
- Process inspection attempts at most 512 PIDs in ascending PID order. CPU collection reserves time for the second sweep within a six-second process budget. At most 24 requested private/USS probes are attempted, with lower-PID matches reached first. Memory, host CPU, disk and optional context have separate foreground budgets of 1, 1, 1.5 and 3 seconds. Workers check the monotonic budget between operations. A blocked kernel read may outlive the foreground wait, and timed-out results are discarded.
- Live macOS coverage was unavailable. The local disk adapter refuses unsupported macOS requests, and socket visibility may depend on privilege. No additional native Linux management capability was verified.

| Environment | Full regression suite |
| --- | --- |
| Native Windows, Python 3.12.3 | 494 passed, 8 skipped |
| Non-root Linux Docker on WSL2, Python 3.12.16, kernel `5.15.167.4-microsoft-standard-WSL2` | 481 passed, 21 skipped |

The suites added 29 passing cases over the Phase A totals. Skips cover platform-specific tests, unavailable symlink creation on Windows, and the existing Linux container pilot's unverified user scope. The Linux suite ran against the installed wheel with the optional TUI extra. Ruff lint and format checks passed. The core dependencies remain psutil and Rich. Textual stays optional.

## Ordinary scan regression check

The native Windows comparison reused Phase A's paired benchmark without changing its timing method. Each route ran 20 fresh interpreters per revision in alternating order, from the same temporary working directory, with CLI output redirected. The reference source came from `git archive 52ab46e`. Median and nearest-rank p95 are in milliseconds.

| Run | Route | Phase A median / p95 | Phase B median / p95 |
| --- | --- | ---: | ---: |
| 1 | `scan` | 2,548.9 / 3,217.6 | 2,493.4 / 3,180.4 |
| 1 | `scan --dev` | 3,039.9 / 3,618.5 | 2,770.5 / 3,426.8 |
| 2 | `scan` | 2,401.4 / 3,086.7 | 2,370.8 / 2,733.2 |
| 2 | `scan --dev` | 2,627.6 / 3,194.2 | 2,388.4 / 2,972.1 |

The Phase A source itself ran considerably slower than its historical 725 ms median and 1,267 ms p95. The Phase B implementation showed no slowdown relative to that same source in either paired run. A regression test verifies ordinary scan's module isolation from `system_cli` and `resources`. The cause of the earlier tail variation remains unknown.

The same host observed 126 endpoints in the component run. The raw socket table took 3.5/15.4 ms median/p95, and the full inventory with owner enrichment took 548.1/659.7 ms. That difference places substantially more work in the enriched inventory on this run. It leaves fresh interpreter and terminal-output costs in the end-to-end measurements above.

## Resource collection performance

The native Windows run used 15 samples per resource route and measured fresh CLI calls with JSON redirected from a temporary unrelated directory. Component timings measure in-process collection. Median and nearest-rank p95 are in milliseconds. A representative process pass enumerated 421 PIDs and verified 419.

| Workload | Median | p95 |
| --- | ---: | ---: |
| Fresh overview | 707.8 | 1,077.3 |
| Fresh memory only | 541.0 | 813.6 |
| Fresh host CPU only | 508.3 | 666.5 |
| Fresh disk only | 376.0 | 617.4 |
| Fresh memory with application groups | 2,461.2 | 4,257.7 |
| Fresh memory with project groups | 6,790.9 | 9,187.3 |
| Fresh CPU with process samples | 6,824.6 | 7,624.5 |
| In-process host CPU sample including wait | 208.4 | 220.5 |
| In-process local filesystem capacity | 1.8 | 12.9 |
| In-process process inventory, with a longer benchmark budget | 4,766.1 | 5,636.9 |
| Application grouping on the native capture | 5.4 | 13.5 |
| 5,000 synthetic PIDs with the 512-inspection cap | 8.4 | 13.6 |
| Application grouping on 512 synthetic observations | 4.1 | 22.7 |
| Project lookup on 512 synthetic observations with shared CWD | 218.1 | 310.5 |

Project lookup still applies the Phase A cap of 256 identities. Python allocation peaks for inventory plus grouping were 291 KiB on a native pass and 790 KiB on the synthetic scale pass. These tracemalloc results exclude native allocations. A pre-cancelled sampling wait returned in 0.004 ms median. A simulated stalled call returned control in 154.3 ms with a 50 ms budget and the worker's 100 ms scheduling allowance. An unwrapped native memory source occasionally took longer than one second, which the CLI bounds independently. The opt-in CPU and project views can take several seconds on a busy workstation. Keep them out of default and high-frequency refresh paths.

## Packaging and checkpoint

Distribution validation uses a normalized source archive, strict Twine checks, archive inspection, and a clean wheel installation outside the checkout. The Phase B artifacts use the local `0.3.0.dev0` version. The [CLI contract](CLI_CONTRACT.md), [architecture](ARCHITECTURE.md), and [platform matrix](PLATFORM_CAPABILITIES.md) describe the implemented boundaries.

**GO for Phase C after owner approval.** Keep Docker lifecycle and storage collection read-only, separately bounded and separate from host RSS accounting. Continue tracking ordinary scan tail latency under comparable workloads before release.
