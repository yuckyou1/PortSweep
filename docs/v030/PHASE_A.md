# Phase A developer evidence and project attribution

## Starting point and scope

The local `develop/v0.3.0` branch began at published `v0.2.0` (`0afbf7f246c6cf6869556fd81638ff06bae068d1`). The planning commit `85f9d657` remains in history. Merge `65ecd55e` integrated `b45bd332` (dashboard install guidance), `b65cf215` (absolute state-directory fallback), `79bc8d27` (report destination errors), and `07f114a8` (tagged and contributor installation guidance). Commit `5a8c6ba5defe46e358465e291664a45bcc65e230` is the exact implementation baseline at `0.3.0.dev0`. The implementation changes read-only CLI evidence and project attribution. The published release tags, package artifacts, and independent process-management engine retain their existing behavior.

## Classification and explanation

| Category | Evidence |
| --- | --- |
| Development application | A verified socket owner, an observed TCP listener, and a compatible local project marker with readable required metadata, a project-local executable with an unambiguous Go or Rust marker, or a verified direct development-tool parent. Recognized conventional Node.js, Python and Java bindings keep the legacy, binding-specific fallback. |
| Development infrastructure | A known development or test executable with a visible TCP listener and corroborating local project markers. |
| Database or cache service | A recognized PostgreSQL, MySQL, MariaDB or Redis executable, or a weaker name-only hint when the executable is unavailable. |
| Shared infrastructure | Known Docker, virtualization, proxy, or shared web service identities. |
| System service or ordinary application | Recognized OS service identities or known browser and application identities. |
| Unknown | The owner or supporting evidence is unavailable, stale, conflicting, or insufficient. |

Confidence is separate from role. `confirmed` means the recognized executable basename is consistent with the verified process instance and any available process name. It leaves binary provenance and purpose unverified. `inferred` identifies a supported interpretation or weaker name or port hint, with facts and limitations. `ambiguous` signals conflicting project or runtime evidence. `unknown` means the evidence is insufficient. Classification grants no authorization.

Allowlisted manifest declarations cover Next.js, Vite, React, Angular, Express, NestJS, Django, Flask, FastAPI, Uvicorn, and recognized Maven web or development dependencies. JVM build markers can corroborate runtime without identifying a framework. A declared dependency can be present without serving the observed listener. The shell, unrestricted arguments, process environments, package scripts, and dependency values are outside the evidence model. Go and Rust currently need a local binary observed under its attributed project. There is no general binary provenance or framework detection. The direct-parent check rereads both identities and verifies parent creation time and the parent edge.

## Reproductions and compatibility

The same three CLI assertions were executed before editing application logic. Both endpoint and grouped `scan --dev` variants failed to find synthetic Node.js ports 3166, 45219 and 45220. `projects` printed `Inferred project: Acer` for the fake Docker backend. After Phase A, both scans find all three ports when a valid fixture manifest corroborates the listener, and Docker stays unattributed. A separate live disposable Python listener with a declared FastAPI dependency exercises the complete Windows and Linux CLI path without any framework process or workstation service changes.

```text
Before   scan --dev --group process   Observed endpoints: 3  Matching endpoints: 0
After    scan --dev --group process   Ports: TCP 3166, 45219, 45220 / Scope: Loopback 3
After    scan --dev --group process   Observed endpoints: 3  Matching endpoints: 3
Before   projects                   Inferred project: Acer
After    projects                   Unknown project: Infrastructure and browser identities are excluded from project inference
After    projects                   Classification: Shared infrastructure (inferred)
```

`inspect PORT --project` and full terminal `projects` share the same explanation. `inspect PORT --project --docker` reuses the mapping query already requested and identifies matching Docker tuples as context with unverified host ownership. Ordinary `scan`, `inspect` without project context, and existing JSON schemas retain their routing and fields. `projects --json` retains redacted schema v1. No new CLI flag, mandatory dependency, or SQLite migration is needed. Existing dashboard Processes filtering keeps its v0.2.0 rule and refresh path. [CLI reference](../cli.md) · [Phase 0 CLI contract](CLI_CONTRACT.md)

## Local safety and limits

Attribution reads only verified local filesystem data. The working-directory walk stops at home, repository, filesystem and generic application-data boundaries. Browser, Docker, virtualization and known system or shared identities do not become projects. A bounded explicit package workspace pattern can corroborate the closest package root. Other plausible overlaps stay unresolved. Directory and identity caches are separate and tied to one capture. The existing five-directory depth, 128 visited directory and 256 examined identity caps still apply.

Manifest reads are capped at 64 KiB per file. Windows opens the leaf itself and checks reparse, regular disk file, link count and size conditions while it holds the handle. Linux uses pinned directory descriptors, a no-follow open, regular-file identity and link-count checks, and a bounded read. Malformed, oversized, inaccessible and replaced metadata do not supply new developer evidence. Maven document definitions and declared entities are rejected before XML parsing. Terminal evidence projects only controlled labels and escapes displayed names. Tests cover denied and changed identities, symlink and Windows reparse refusal, hard links, malformed and oversized manifests, misleading names, unowned and partial observations, Docker context, and JSON redaction. [Win32 file opening](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) · [Python XML security](https://docs.python.org/3/library/xml.html#xml-security)

macOS local project verification remains unsupported. Native Linux process termination remains unverified, and Linux socket visibility remains namespace-limited. Escalating process or Docker authority is outside this phase.

## Validation

| Run | Verified result |
| --- | --- |
| Integrated baseline, native Windows | 433 passed, 7 skipped. All three reproduction assertions failed separately before application changes. |
| Phase A, native Windows, Python 3.12.3 | 465 passed, 8 skipped. Native loopback discovery and inspection, the Windows reparse guard and hard-link refusal passed. The account lacked permission for live symlink fixtures. |
| Phase A, non-root Linux under Docker on WSL2, Python 3.12.16 | 452 passed, 21 skipped. The offline installed wheel ran as UID 1000 on kernel `5.15.167.4-microsoft-standard-WSL2`, with external networking disabled and a read-only workspace mount. The guarded native user-scope management cases still refused safely. |
| Static and package validation | Ruff lint and formatting passed. The local `0.3.0.dev0` wheel and source distribution built and passed strict Twine. Linux dependency consistency and installed CLI version checks passed. |

The target environment for a future release still requires separate native Linux and macOS validation as applicable. The checks used synthetic frames and disposable loopback fixtures. The Linux test ran in disposable containers against a downloaded image already present locally.

## Phase A performance

Windows 11, Python 3.12.3, non-administrator. The archived implementation baseline and Phase A source used the same interpreter and dependency environment. Twenty alternating fresh interpreter launches per source and route produced the CLI rows. Other rows use nine same-source trials unless stated otherwise. Observed p95 is nearest-rank. These are one-machine timings under ordinary workstation load.

| Workload | Before median / p95 | After median / p95 |
| --- | ---: | ---: |
| Ordinary `scan` including startup and rendering | 712.07 / 897.61 ms | 725.40 / 1,267.19 ms |
| `scan --dev` including startup and rendering | 603.83 / 739.76 ms | 826.06 / 1,014.84 ms |
| Project attribution across the sampled 42 owners | 210.03 / 237.11 ms | 84.96 / 99.55 ms |
| One Node.js case with a fresh classifier and project manifest | 0.021 / 0.059 ms | 4.775 / 9.293 ms |
| 1,000 repeated calls for one process | 8.076 / 8.932 ms | 0.447 / 0.500 ms |
| 5,000 distinct synthetic non-candidate bindings | 49.35 / 59.46 ms | 47.68 / 62.01 ms |
| 2,000 synthetic bindings for one corroborated Node.js process | 18.00 / 18.95 ms | 7.96 / 8.73 ms |

The ordinary scan median changed by about 2%. Its slower measured tail is a limitation of this run. With a fixed inventory, the ordinary CLI produced byte-identical output and loaded no classifier on either source. The separately timed nine-trial ordinary runs were 685/727 ms before and 704/828 ms after, so the size of the tail change varied between runs. `scan --dev` takes about 222 ms longer at the median in the paired run. It pays for local evidence on demand. The single cold case compares the former port hint to the new local lookup, and the repeated case compares an uncached hint loop to lookups for a cached classification. They measure different work.

In the 2,000-row case, the baseline matched zero listeners and performed zero project checks. Phase A matched 2,000 with three CWD checks around a single identity and reused its result. Tracemalloc peak for that test grew from 1.55 KiB to 234 KiB for selected rows, the capture index and evidence. For the 5,000 non-candidates, peak temporary allocation was approximately 1.31 KiB before and 1.63 KiB after. An earlier Phase A run took 204.65 ms median and about 1.90 MiB at that scale because it constructed classifications for every row. The early candidate check avoids that work without changing the positive fixture results.

An initial headless dashboard sample was materially slower. The dashboard files and the standard refresh path remain unchanged, so the follow-up alternated three fresh processes per source, with seven manual refreshes per process on both live and fixed 1,000-binding inventories. The median of live run medians was **465.80 → 474.98 ms**, with slowest samples of **631.76 → 621.69 ms** and paused RSS medians of **47.88 → 48.73 MiB**. The fixed-inventory run medians ranged from **15.69–20.21 ms** before and **10.30–34.87 ms** after. That wider spread and the small absolute cost leave fixed-fixture p95 and native terminal performance open for later profiling. Refresh runs used headless Textual with the development filter off.

Benchmarks and transcripts are retained in the ignored `reports/v030-phase-a/` directory. `measure.py` accepts the baseline source from `git archive` or the current source directory. `demonstrate.py` uses synthetic owners and a temporary project. Neither introduces a runtime dependency, persistent resource observation or additional production command. Owned loopback processes and temporary project files were released by the fixtures. The offline Linux runs used `--rm` containers and a temporary filesystem. The scratch baseline checkout and superseded local build copies were removed after verification.

**Recommendation: GO for Phase B after owner approval.** Keep host resource collection behind its own route and reuse the capture-local identity and failure semantics. Preserve optional development-classification latency and continue tracking normal scan and dashboard tail latency before the release gate.
