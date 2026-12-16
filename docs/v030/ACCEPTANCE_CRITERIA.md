# Acceptance criteria

## Phase 0 and entry to Phase A

- The local branch starts from the exact published v0.2.0 commit. Match the GitHub tag, protected publication run and PyPI metadata, record later maintenance history, and preserve release tags and unrelated files.
- Deliver all eight Phase 0 documents with evidence, assumptions, compatibility contracts, bounded proposals, threat controls, measured baselines and explicit gaps.
- Establish separate Phase A owner approval before any app code, package version or release-workflow changes. Reconcile the four maintenance commits on `main` before implementation. Use `0.3.0.dev0` once implementation begins.

Phase A approval and baseline integration are complete. The [Phase A validation record](PHASE_A.md) tracks the developer-evidence acceptance cases, compatibility checks, measured costs and platform limits. Later acceptance rows remain release gates.

The [Phase B validation record](PHASE_B.md) tracks the host resource gate, security tests, paired scan measurements and local packaging. Native macOS capacity and native Linux management support require separate evidence.

The [Phase C validation record](PHASE_C.md) tracks the Docker resource gate, including bounded historical-scale fixtures, read-only live Docker Desktop evidence and releases' legacy mapping compatibility. Live native Linux daemon claims require separate evidence.

The [Phase D validation record](PHASE_D.md) tracks the diagnostic gate, including deterministic findings, partial-result handling, read-only actions, and regression measurements against the exact Phase C source.

The [Phase E validation record](PHASE_E.md) covers the bounded dashboard, real terminal captures, cancellation, measured latency and read-only routes. Standalone Windows Terminal owner acceptance is an explicit checkpoint alongside the next phase approval.

The [Phase F validation record](PHASE_F.md) covers source findings and regressions, paired benchmarks, async and soak evidence, supply chain, and the platform matrix. Phase F is accepted. The [Phase G candidate report](PHASE_G.md) records the local candidate checks and keeps standalone Windows Terminal acceptance and hosted CI approval open.

## Functional and compatibility acceptance

| Area | Gate before release |
| --- | --- |
| Existing CLI | The v0.2.0 entry points, option rules, exit codes, JSON keys and types, redaction, `docker` legacy flag routing, snapshots and SQLite history remain covered. Verify installed console script and module entry point. |
| Developer evidence | A native Node.js listener on an unconventional port plus corroborating local developer evidence is recognized. An idle runtime, unrelated profile marker, infrastructure listener, inaccessible CWD and reused PID stay appropriately classified. Exercise Python, Java, Go, Rust, PostgreSQL, Redis and common framework marker fixtures. |
| Host resources | Observe owned processes without listeners. Report independent memory, sampled CPU and admitted local volume capacity. Verify units, sample window, process ancestry, scope boundaries, missing fields, and unavailable or partial results. |
| Docker | Use verified local transport and read-only commands under tested Engine versions. Exercise active/inactive lifecycle, health and restart evidence with absent fields, Compose identity, images/cache/volume accounting, and candidate duplicate/hard ambiguity cases. Keep bounded one-shot stats and validated optional virtual-disk metadata separate from filesystem or cleanup claims. |
| Diagnostics | Every rule has a stable ID and deterministic evidence, severity, confidence, limitations and suggested manual next action. Test threshold boundaries, no-baseline and partial samples, and false positives involving intentional replicas or shared bindings. |
| Dashboard | Validate keyboard routes, contextual drill-down, search, sorting, responsive layouts, monochrome, source freshness, shutdown, and bounded workers. Explicitly test that the new views confer no process or Docker action authority. |

## Safety, performance and release acceptance

- Run identity-race, unsafe-path, context spoofing, malformed/oversized data, timeout, cancellation, output sanitization and redaction regressions. Verify subprocess bounds under simultaneous errors. Maintain current protections and use only disposable owned targets for action tests.
- Compare candidate and public wheel on matching environments, with current baselines for startup, host and socket collection, project attribution, Docker, headless/real-terminal dashboard, scale and shutdown. Include measurement definitions and limitations. Investigate repeatable regressions before setting claims.
- Run Ruff, pytest, hosted platform matrices, core and optional installed-wheel smoke, strict Twine, dependency/security checks and package content inspection. Rebuild from the exact source with reproducible hashes. Document native and simulated platform coverage separately.
- Verify GitHub and PyPI assets and obtain independent owner approval for public release operations through the existing protected publishing process.

Phase owners can review the [roadmap](IMPLEMENTATION_ROADMAP.md), [security model](SECURITY_MODEL.md), [CLI contract](CLI_CONTRACT.md), and [baseline](PERFORMANCE_BASELINE.md) against these gates.

Stable promotion requires the owner's acceptance of the checked candidate and explicit approval of the stable version change. Build the exact stable source twice, audit and smoke-test it, and verify CI on that exact commit after separately authorized `main` promotion. The protected workflow requires the approved successful main CI run and both approved stable artifact hashes before its independent `pypi` reviewer gate. [Promotion and verification sequence](RELEASE_RUNBOOK.md)
