# v0.2.0 Phase C · Project and Docker context

The local `develop/v0.2.0` branch builds on approved Phase B. The development package remains `0.2.0.dev0`.

## Implementation

`projects` groups visible listeners using inferred working-directory evidence. A fresh creation-time check brackets each process lookup. Local filesystem checks pin directory components before marker metadata reads. A command checks at most five directories per working directory and uses bounded per-invocation identity and directory caches. It supports explicit local root, runtime, port, and memory order filters. A directory basename is a display hint. Marker contents, process ancestry, and executable names do not supply project attribution.

The evidence model distinguishes a marker at the working directory, a marker in a bounded ancestor, multiple plausible roots, no marker, inaccessible metadata, identity change, and a reached budget. Unknown associations stay visible. Existing reports, history, and default command output retain their prior schemas. `inspect --project` provides the same context for one port. Default project JSON excludes paths, names, PIDs, and creation timestamps.

`docker` resolves an approved installed CLI, validates effective context configuration, and pins the approved local endpoint into the daemon-facing command. That command runs with an empty temporary client configuration and an allowlisted environment. Its fixed template selects fields from a read-only active-container listing, including only the two Compose labels. Child output has a byte cap, a deadline, and cleanup on failure. Docker mappings, exact matching host binds, and verified host owners remain separate. `inspect --docker`, `check --docker`, and `free --docker` display context, and opt-in suggestions exclude Docker-reported ports.

## Representative workflows

```text
Inferred project: synthetic-api
  Verified processes: 1 / TCP 1 / UDP 0 / Known associated RSS: <sample>
  Ports: 3000/tcp / Scope: Loopback 1
  PID 4204 python.exe / up <sample>
  Marker evidence: pyproject.toml

Docker-reported mappings
fixture-db / running / Compose example-stack / service db
  127.0.0.1:5432 -> 5432/tcp / Loopback / exact host bind visible
```

The example uses synthetic names and ports. The controlled project test launched the same Python runtime from separate isolated project roots and reconciled each PID and listen port to its own marker evidence. The local Docker check read existing mappings without changing user containers or publishing identifiable fixture metadata. [Developer workflows](../examples/project-and-docker.md) · [CLI reference](cli.md#project-context)

## Validation

| Check | Result |
| --- | --- |
| Phase B baseline on Windows | 310 passed, one POSIX-only skip. |
| Windows 11, standard user, Python 3.12.3 | 348 passed, four skips. Three require POSIX or Linux. This Windows account could not create fixture symlinks. The Windows reparse-point test passed. |
| Linux, Python 3.12.16, WSL2 kernel `5.15.167.4-microsoft-standard-WSL2` | 338 passed, 14 Windows-only skips. Tests ran against an installed wheel in a network-isolated, non-root container with a read-only source mount and no Docker socket mounted. |
| Live Docker Desktop on Windows | The `desktop-linux` context resolved to the local Docker Desktop Linux Engine named pipe. A measured capture showed 117 active containers, two distinct Compose projects, and 55 published mappings. Each mapping had an exact host-bind observation in that capture. |
| Assessment and management boundaries | Fixtures verified remote endpoint refusal before a daemon call, unknown and unmatched mapping output, and independent protection of Docker infrastructure in `kill`, `free`, and `cleanup`. Existing Windows disposable-process tests exercised pinned ownership and management. |
| Packaging | Built the wheel and normalized source distribution from `652f981f439b442814b657d0866c73483c281a49`. Strict Twine, archive and sensitive-content review, and installed-wheel checks passed. Runtime dependencies are `psutil` and `rich`. |
| Stable release | Live GitHub references for `main` and annotated `v0.1.0` matched the baseline. PyPI v0.1.0 still advertises the approved wheel and source-distribution SHA-256 hashes. |

The Phase C wheel SHA-256 is `63a78fcaadbf7a07171214c149ea68fb13789d20c92b65aeada196dd486f918f`. The normalized source distribution SHA-256 is `04a2c505c44fce2e5c399382560d6026406e6cb6f9a4117bcc8664af921aa73a`. These identify the tested development artifacts.

## Performance

Medians on Windows 11 with Python 3.12.3 and local Docker Desktop. Each fresh CLI command ran three times as a separate subprocess. Inspection used a disposable loopback listener in a marked local project. The capture counted 160 visible endpoints. Docker counts and socket visibility can change between runs.

| Operation | Median |
| --- | ---: |
| Fresh `scan` | 1,750 ms |
| Fresh `inspect` | 928 ms |
| Fresh `inspect --project` | 1,531 ms |
| Fresh `inspect --project --docker` | 2,670 ms |
| Fresh `docker --help` | 1,247 ms |
| Fresh `docker --json` | 3,464 ms |
| First project attribution, 7 trials | 8.65 ms |
| One directory’s marker metadata, 7 trials | 7.56 ms |
| Cached attribution, 301 trials | Below 0.001 ms at recorded precision |
| Approved Docker context resolution and listing, 3 trials | 2,099 ms |
| Filtered mapping payload and JSON serialization, 31 trials | 0.282 ms |

The previous Phase B scan median was 1,972 ms with 163 visible endpoints. These runs were taken at different times on a shared workstation, so the comparison cannot isolate a change in scan performance. Local Docker retrieval accounted for substantially more elapsed time than serializing the mapping data. Docker stays opt-in and each command retrieves a single listing for all requested ports. [Phase B measurements](phase-b.md#performance)

## Security and limitations

- Project collection uses file type metadata. It excludes manifest contents, credentials, process arguments, process environments, and project execution. It rejects symlinks and junctions and requires local fixed drives or an approved Linux filesystem. Ambiguous, unverifiable, and unsupported paths produce unknown attribution.
- Docker rejects TCP, SSH, HTTP, HTTPS, remote pipes, and unverified endpoints before daemon communication. A local pipe or socket is a transport boundary. PortSweep cannot attest to what a local proxy forwards or what an independently installed Docker daemon does behind that endpoint.
- Docker-reported metadata never supplies host process identity or management authorization. The existing pinned management path retains its owner, footprint, protection, and revalidation checks. Docker helper names and recognized installation paths strengthen blocking without relying on Docker availability.
- The active container listing omits stopped containers and reports only published bindings. OS visibility, network namespaces, changes between observations, and differing bind representations can affect exact host comparisons. External reachability remains unverified.
- Linux Unix-socket path policy and Linux project attribution were exercised in the test container. A native Linux daemon and native Linux management were outside the validated environment. No macOS runtime was available. The new attribution and Docker commands report those local integrations as unsupported there. [Platform matrix](platforms.md)

## Phase D scope

**GO for local Phase D development.** Implement explicit, bounded local snapshots and coverage-aware diffs. Keep verified process identity and exact endpoint keys in the snapshot model. Suppress confirmed-removal claims when either collection has incomplete visibility. Keep project and Docker enrichment out of snapshots by default and preserve current storage and authorization protections.
