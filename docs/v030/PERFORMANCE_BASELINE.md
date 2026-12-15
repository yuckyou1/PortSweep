# Performance baseline

Measured December 15, 2026 in the existing Windows 11 environment (`10.0.26300`) with a non-administrator user token, using the released PortSweep `0.2.0` wheel with Python 3.12.3, psutil 7.2.2, Rich 15.0.0 and Textual 8.2.8. The host reported 16 logical CPUs and 15.71 GiB of RAM. The local planning branch started at the verified release SHA. The wheel hash matched the published value. An initial editable-environment probe reported older development metadata. The reported measurements use the released installation, which was already available locally. All figures describe this workstation during this run.

## Host and Docker measurements

| Probe | Samples | Median | Observed p95 |
| --- | ---: | ---: | ---: |
| Fresh `python -I -m portsweep --version` | 9 | 374.38 ms | 467.52 ms |
| Fresh `scan` with redirected output | 7 | 787.51 ms | 1,078.01 ms |
| Socket inventory without process resolution | 9 | 2.97 ms | 5.03 ms |
| Socket inventory with verified owner details | 9 | 281.82 ms | 361.98 ms |
| System process primitive with fresh identity and RSS checks | 9 | 2,589.51 ms | 3,369.62 ms |
| Project attribution over a fixed socket frame | 9 | 179.84 ms | 210.59 ms |
| Existing local Docker inventory adapter | 5 | 397.63 ms | 430.99 ms |
| Docker `stats --no-stream` for one existing running container | 3 | 2,001.33 ms | 2,052.13 ms |

Startup includes a fresh interpreter and argument parser with ordinary warmed filesystem state. Socket collection observed 127 endpoints with `Available` coverage on the workload capture. The process probe observed 422 PIDs, with 422 verified RSS reads in that capture. It uses `psutil.pids()`, creation time and RSS inside `oneshot()`, then a fresh process object for creation time verification. This is a read-only benchmark primitive for the proposed process collector. The project probe creates a new attribution cache each time for the same 42 verified socket-owner identities. It found the `cwd_marker` on the disposable loopback process's fixture root.

The existing Docker adapter saw 21 rows in its running-oriented listing on local Docker Desktop with Linux Engine 29.9.3, reporting API 1.56. This differs in scope from the historical count of 544 containers. The stats probe reused the verified local executable and endpoint, an empty temporary CLI configuration, a five-second timeout and a 16 KiB output limit. It kept only timings and field availability for one container. The latency includes Docker's finite sample collection. It supplies no fleet-wide estimate. Phase 0 took no live Docker storage, image cache or virtual-disk size measurements. [Docker stats sampling](https://docs.docker.com/reference/api/engine/version/v1.57/operations/ContainerStats/)

## Dashboard and scale

At 120×40 in Textual headless mode, the released dashboard took **430.18 ms** from app startup to its first inventory frame, after imports. A separate live run including a pilot settle took **512.30 ms** to its first checked frame. Seven manual live refreshes measured **318.03 ms median / 447.40 ms p95**. With refresh paused, five RSS samples across four seconds ranged from **48.35 to 48.45 MiB**. In a separate current-process sample, paused CPU was **0.26% of one core** over six seconds and a ten-second window with the default four-second refresh averaged **11.88% of one core**. The two live headless shutdown measurements were **6.23 ms** and **9.54 ms**.

| Synthetic workload | Scale | Median | Observed p95 |
| --- | ---: | ---: | ---: |
| Existing process grouping, one binding per verified process | 100 / 1,000 / 5,000 | 0.07 / 1.09 / 8.77 ms | 0.25 / 1.22 / 23.45 ms |
| Existing Docker JSON-lines parsing, one mapping per row | 100 / 544 / 1,024 | 2.49 / 16.31 / 25.92 ms | 3.85 / 25.73 / 42.91 ms |
| Headless dashboard search at 5,000 bindings | 1,000 process groups | 8.78 ms | 16.10 ms |
| Headless dashboard sort at 5,000 bindings | 1,000 process groups | 16.03 ms | 59.31 ms |
| Headless dashboard protocol filtering at 5,000 bindings | 1,000 process groups | 12.16 ms | 15.87 ms |

The 5,000-binding headless case mounted 100 table rows, refreshed in 22.67 ms and sampled 62.88 MiB RSS. The synthetic dashboard uses one process instance across five bindings, with stubbed project context. Timing includes Textual test-driver overhead. Terminal paint, subprocess cold caches, native macOS, native Linux, and high-load Docker daemon behavior need separate runs. Nearest-rank p95 with fewer than 20 trials is the largest observed sample at those trial counts. The numbers are baselines, not capacity or speed claims.

## Initial scheduling decisions and repeatability

- Keep native process enrichment out of basic CLI startup and the default dashboard refresh. The sampled process primitive is substantially slower than the raw socket table. Request process details explicitly and expose deadline-limited results instead of blocking the first view.
- Separate Docker inventory, stats and storage schedules. Use one in-flight request per source, a shared wall-clock budget per interaction, a finite container selection, and stale markers. Fetch large storage data only on demand. Preserve the paged table model and avoid recursive filesystem scans.
- Compare candidate and released builds on the same machine, workload and dependency versions. Capture fresh startup, p50/p95 collection, time to first useful dashboard frame, refresh, RSS and shutdown. Use at least 20 paired repetitions for a meaningful p95 comparison. Treat a reproducible 15% or 50 ms startup regression, whichever is larger, as a proposed investigation trigger. Set per-platform release gates after comparable measurements.

The existing `tools/benchmark_dashboard.py` produced the dashboard scale data. The local `reports/v030-phase0/measure.py` probe produced aggregate host and dashboard results when run with the released wheel interpreter and the `host` or `dashboard` segment. Aggregate outputs are `release-host.json`, `release-dashboard-live.json`, and `release-dashboard-scale.json` in the same ignored report directory. The probe used one ephemeral loopback listener, a temporary project marker and temporary Docker CLI configuration. All were released at exit. Synthetic fixtures stayed in memory. The run reused the existing wheel environment and Docker daemon and created no containers, images or volumes.

## Implementation comparisons

[Phase B](PHASE_B.md) records the host resource costs and repeated scan comparisons. [Phase C](PHASE_C.md) records paired measurements against the exact Phase B source, separate live Docker timings, synthetic inventory scale, JSON encoding cost, and disposable child timeout and cancellation. Storage and statistics remain on-demand paths with independent caps. Their timing includes Docker's daemon work and should be compared on a similar fleet.

[Phase D](PHASE_D.md) records quick and deep diagnostic timing, category-specific collection, paired scan/system/Docker measurements against Phase C, rule and encoding costs, traced memory and cancellation.

[Phase E](PHASE_E.md#performance) compares the exact Phase D source with the expanded dashboard. It separates initial host rendering, later Docker readiness, matched Network timings, synthetic display cost, process memory, terminal navigation and cancellation.

[Phase F](PHASE_F.md#performance-investigation) compares the exact Phase E source with the hardened build. It records Windows parent snapshot costs, verified process collection, remaining Docker daemon latency, concurrent enrichment and the 5,000-binding renderer profile.
