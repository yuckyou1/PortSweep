# Phase C Docker resource intelligence

Phase C starts from accepted Phase B commit `2fcc8682b9c32d6669902dcf0a78036618b6ee9f` on `develop/v0.3.0`. The development version is `0.3.0.dev0`.

## Commands

| Command | Observation |
| --- | --- |
| `portsweep docker [--port HOSTPORT] [--project NAME] [--compact] [--json]` | Existing active-container mapping view and host socket comparison. |
| `portsweep docker audit [--project NAME] [--status STATE] [--sort project\|name\|created\|status] [--limit N]` | Active and inactive container counts, Compose groups, bindings and selected lifecycle details. Default 20 details, maximum 100. |
| `portsweep docker storage [--virtual-disk]` | Separate image, writable container layer, local volume and build cache accounting. The disk flag adds a Windows default-path metadata observation. |
| `portsweep docker stats [--project NAME] [--sort name\|cpu\|memory] [--limit N]` | One finite sample of observed running containers. Default 8 instances, maximum 16. Selection is by name, and sorting applies to that sample. |
| `portsweep docker duplicates [--project NAME] [--status STATE] [--limit N]` | Low-confidence clusters of possible preview overlap. Default 20 clusters, maximum 100. |

Use `--json` after a resource subcommand for its own redacted schema. The filters use exact Compose project names, case-insensitively. Valid statuses are running, restarting, exited, created, paused, dead and unknown. Local Docker unavailability is reported as data and a diagnostic. Exit `0` covers usable or empty observations including partial coverage, `1` covers an unavailable requested view, `2` covers usage errors, and `130` covers an interrupt. The two modes have separate options. Legacy routing and its existing exits remain compatible.

## Collection and identity

The existing Docker trust boundary resolves the installed CLI and verifies a local named pipe or Unix socket. The command pins that endpoint and runs a fixed argument vector under a sanitized environment and empty temporary CLI configuration. Context selection can change between invocations. Each resource invocation uses one context. A local endpoint establishes the transport location. The daemon's reported metadata remains untrusted.

Legacy mapping and dashboard callers retain their existing active-only listing. Audit, stats and duplicates fetch a selected structured listing with up to 5,000 retained rows, a truncation sentinel, 8 MiB of stdout, and at most 16,384 retained mappings. A larger or malformed response can make the source unavailable. A truncated list covers the retained observations. Audit inspects only the displayed rows, in batches of at most 32. Only full, validated IDs from that listing can enter inspect or stats arguments. Detail records that change state, conflict with the listing's creation time, or return with mismatched IDs are discarded. Audit preserves the earlier listing status and distinguishes unavailable or changed detail.

The resource commands share a 12-second query budget, including context resolution. Storage has a separate 20-second budget with up to 15 seconds for the daemon's summary query. Each inspect request has a four-second bound. Statistics collection uses one `--no-stream` call with a six-second bound and selected inspection before and after. A reported running instance must retain its full identity, creation time, startup time and restart count for the sample to be accepted. The deadline and output caps also apply on dependency failures. Timeout or cancellation retires the owned Docker CLI process. The daemon may finish an already-submitted read. Results are ephemeral.

Compose project and service associations come from specific daemon labels. A missing label stays unknown. Known one-off and replica markers describe daemon-reported roles. Container names such as preview, blue or green can indicate naming intent alongside explicit Compose evidence. They carry no independent claim of project ownership.

## Accounting

| Field | Interpretation |
| --- | --- |
| Health and restarts | Health is reported only where inspection supplies it. Restart count belongs to the observed container instance. A restarting state or a positive count alone is insufficient evidence of a restart loop. |
| Stats CPU and memory | CPU and memory percentage use the finite Docker CLI sample. The Linux Engine can report more than 100% CPU for multicore workloads and can adjust memory usage for inactive cache. The memory limit is the value returned by Docker, and the sample window remains null when Docker supplies no duration. |
| I/O and tasks | RX/TX and block read/write are cumulative Docker counters. The task count can include process threads. Zero means Docker reported zero. Missing, reset or unverifiable observations remain nullable. Container memory is independent of host Docker backend RSS. |
| Storage summary | `docker system df` returns daemon-reported category counts, active counts, rounded sizes and estimated reclaimable sizes. The CLI normalizes decimal and binary units to bytes, retaining the source's rounding. Image sizes reflect daemon layer accounting, and the summary supplies no separately verified unique or shared image bytes. Writable layer size is distinct from mounted volume data. |
| Host disk | Logical file length, Windows-reported allocation and host filesystem capacity are independent observations. Internal Docker accounting can decline while the host file retains allocation. The query supplies no prediction of when or how much host space will return. |

Storage categories can overlap and the response omits a combined physical total. Reclaimable values describe the daemon's estimate, with no safety determination about the data. [Docker storage summary](https://docs.docker.com/reference/cli/docker/system/df/) · [Docker stats fields](https://docs.docker.com/reference/cli/docker/container/stats) · [Docker Engine API](https://docs.docker.com/reference/api/engine/version/v1.45/)

## Preview evidence

Candidates bucket observations by explicit Compose project and service, the same reported image reference, and the same target-port and protocol set. They require distinct published host-port sets. Host networking, explicit one-off jobs, recognized distinct replicas, and common infrastructure identities are excluded. A shared name or image alone contributes no candidate. Every cluster carries low confidence, states, timestamp bounds where known and an explanation. Distinct deployment roles can explain similar previews. Blue-green, review, and test variants remain plausible. The reported image reference can point to different image revisions over time. Treat findings as comparison leads.

## Windows virtual-disk observation

The optional `--virtual-disk` check looks at the documented default per-profile `AppData/Local/Docker/wsl/disk/docker_data.vhdx` only. It admits a verified local fixed-drive path, holds verified directory components, and uses file metadata rather than reading VHDX contents. Links, junctions and reparse points are refused. Older layouts, relocated disks, and backups are outside this check. A metadata-only handle can report Windows allocation separately. An active engine lock can leave allocation unavailable while a file length remains observable. File-length or identity changes make the observation unavailable. The foreground observation is bounded at two seconds.

Even when the path matches and the local daemon responds, active-disk attribution is unknown. The disk view does not determine guest free space or establish physical recovery. Its coverage is separate from daemon storage coverage. A Windows path refusal or lack of a default disk is explicit. Other platforms return unsupported. [Docker Desktop default location](https://docs.docker.com/desktop/settings-and-maintenance/backup-and-restore/) · [Docker Desktop storage settings](https://docs.docker.com/desktop/settings-and-maintenance/settings/) · [Windows file allocation fields](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_standard_info)

## JSON v1

The names are `portsweep.docker.audit`, `portsweep.docker.storage`, `portsweep.docker.stats`, and `portsweep.docker.duplicates`. Each includes `schema_version`, a UTC `captured_at`, `docker_available`, `coverage`, `units`, `metric_semantics`, `limitations`, an optional diagnostic in `message`, and `data`. Source coverage distinguishes a complete observation, limited coverage, and unavailability. Virtual-disk observations can separately report unsupported. Audit reports matched and displayed counts. Stats reports the observed running selection, attempts and successful samples. Duplicates reports candidate count before display limits.

Container, project and service IDs are ephemeral references. JSON omits raw Docker IDs, names, images, project and service labels, addresses, volumes, mounts, local paths, credentials, environment and commands. Published port numbers, lifecycle observations, and times can still be sensitive in context. Terminal labels are rendered literally after control-character escaping. CLI error messages describe trusted, general failure states. Raw Docker stderr stays outside the response.

## CLI demonstrations

These excerpts come from invoking the actual CLI with synthetic Docker and VHDX observations. Names, port numbers, times and values are fixture data.

```text
$ portsweep docker audit --project demo-store
Docker lifecycle  1 running, 1 restarting, 1 exited
Showing 3 of 3 observed containers
  demo-store  3 containers
store-api [restarting]  example/api:dev  demo-store/api  unhealthy  4 restarts  ports 19001/tcp
store-preview-blue [running]  example/frontend:dev  demo-store/frontend  healthy  0 restarts  ports 20001/tcp
store-preview-green [exited]  example/frontend:dev  demo-store/frontend  0 restarts  ports 20002/tcp

$ portsweep docker storage --virtual-disk
Docker-reported storage
Images  165 total / 59 active  124.7 GiB reported  58.1 GiB reclaimable (reported)
Containers  544 total / 15 active  4.5 GiB reported  2.0 GiB reclaimable (reported)
Volumes  169 total / 92 active  2.0 GiB reported  1.1 GiB reclaimable (reported)
Build cache  455 total / 0 active  50.9 GiB reported  50.9 GiB reclaimable (reported)
Default WSL disk  logical 223.9 GiB  allocated 176.0 GiB
  host capacity 512.0 GiB  available 124.0 GiB
  Active disk attribution unknown.

$ portsweep docker stats --limit 2
Docker statistics  2 sampled / 2 observed running
docs-preview  CPU 2.65%  memory 96.0 MiB / 2.0 GiB
  network RX/TX 122.1 KiB / 1.3 MiB  block read/write 4.0 KiB / 12.0 KiB  tasks 14

$ portsweep docker duplicates
Docker preview candidates  1 groups
demo-store/frontend  2 containers  ports 20001, 20002  low confidence
  Same reported image and service, different published port sets. deployment naming signals observed.
```

In the synthetic `docker audit --limit 1 --json` run, the emitted container was:

```json
{
  "id": "container-5",
  "state": "created",
  "project": null,
  "service": null,
  "detail_status": "available",
  "created_at": "2026-04-07T08:30:00.123000+00:00",
  "started_at": null,
  "health": null,
  "restart_count": 0,
  "storage_attachment_count": 0,
  "compose_dependencies_reported": null,
  "one_off": false,
  "host_network": false,
  "published_bindings": []
}
```

## Validation

| Environment | Result |
| --- | --- |
| Native Windows, Python 3.12.3 | 538 passed, 8 skipped. Live Docker Desktop Linux Engine 29.9.3, API 1.56 returned audit details, finite statistics, storage summaries, duplicate coverage and default-path disk metadata. |
| Non-root Linux Docker on WSL2, Python 3.12.16, kernel `5.15.167.4-microsoft-standard-WSL2` | 524 passed, 22 skipped. The isolated container had no host Docker socket. It exercised Unix socket admission and the unavailable installed CLI path. |
| Native Linux and macOS | No live Phase C daemon validation. macOS local Docker and virtual-disk inspection remain outside supported paths. |

Fixtures cover 544 containers with 529 inactive, 1,000 and 5,000 containers, truncation, large summarized image and volume counts, multiple project previews, metadata injection, permission and transport errors, duplicate and replaced IDs, cancelled subprocesses, and path refusals. The synthetic virtual-disk fixture models 223.93 GiB logical length and separate host allocation. The Windows file test exercises the documented filename with an ordinary text fixture, a backup and a hard link. The full suites retain existing management tests.

## Performance

Native Windows trials used fresh interpreters from an unrelated temporary directory. For the compatibility comparison, 15 samples per revision alternated order against the exact archived Phase B source. Median and nearest-rank p95 are in milliseconds. With these sample sizes, p95 is the largest observed trial.

| Existing route | Phase B median / p95 | Phase C median / p95 |
| --- | ---: | ---: |
| Ordinary `scan` | 484.1 / 702.5 | 493.8 / 543.0 |
| `system --json` | 647.9 / 801.5 | 650.8 / 671.8 |
| Legacy `docker --json` | 540.5 / 689.1 | 529.2 / 593.7 |

The largest median shift was about 2% across the paired commands. The observed tails were lower for Phase C. A regression test verifies that these entry points leave the new resource modules unloaded. The absolute Windows scan measurements vary across sessions. Use the same-session pairs for this comparison.

| Live local Docker route | Trials | Median / p95 |
| --- | ---: | ---: |
| Audit, default detail limit | 7 | 1,322.3 / 1,366.9 |
| Duplicates, default display limit | 7 | 1,393.4 / 1,719.2 |
| Statistics, one container | 5 | 2,427.1 / 2,839.0 |
| Storage | 3 | 7,807.5 / 8,189.8 |
| Storage with virtual disk | 3 | 8,807.6 / 10,124.3 |

The live daemon supplied all four storage categories and omitted build-cache reclaimable percentage. Coverage correctly remained partial, with the separate VHDX source available. The timings include Docker and CLI startup costs. The earlier Phase 0 398 ms inventory primitive and approximately two-second single-container statistics probe had different command boundaries. The new finite sample includes two instance checks. Storage remains an on-demand query.

| Synthetic containers | Listing parser median / p95 (ms) | Duplicate pass median / p95 (ms) | Redacted JSON encoding median / p95 (ms) | Peak traced Python memory |
| --- | ---: | ---: | ---: | ---: |
| 544 | 13.19 / 15.63 | 1.57 / 2.20 | 0.06 / 0.10 | 0.71 MiB |
| 1,000 | 22.52 / 24.30 | 2.86 / 3.01 | 0.07 / 0.10 | 1.25 MiB |
| 5,000 | 125.79 / 132.95 | 15.23 / 17.47 | 0.14 / 0.25 | 6.58 MiB |

The scale benchmark used nine trials per operation and one published binding per synthetic container. Encoding covers the limited duplicate response. Peak traced allocations cover parsing, candidate construction and encoding, excluding the prebuilt input string and native allocations. A disposable subprocess exceeded its 150 ms allowance and returned control in 163.3 ms. Injected cancellation during reader startup reaped the disposable child in 5.2 ms.

## Packaging and checkpoint

Ruff lint and format checks passed. Local wheel and normalized source distributions use the existing development version and dependency declarations. Strict Twine checks and isolated installation validate the published package shape without changing any published release.

**GO for Phase D after owner approval.** Use independently bounded observations, preserve incomplete and unknown fields, and keep duplicate evidence and cleanup safety separate. Windows-container Engine metrics, a native Linux Docker daemon and macOS need their own live evidence before platform claims expand.
