# Implementation roadmap and Phase G checkpoint

Local `develop/v0.3.0` started from the published `v0.2.0` source. Phase A integrated the four maintenance commits by merging `main` in `65ecd55efb2ed5cf9a652cf2397af2e9fb974663` and set `0.3.0.dev0` in baseline commit `5a8c6ba5defe46e358465e291664a45bcc65e230`. [Maintenance CI](https://github.com/yuckyou1/PortSweep/actions/runs/48261944737)

| Phase | Work | Checkpoint |
| --- | --- | --- |
| 0 Design and baseline | Verify release and branches, audit boundaries, run aggregate local and synthetic measurements, prepare these documents. | Confirm measured and unavailable capabilities, review the design and obtain explicit Phase A approval. |
| A Developer evidence | Preserve the socket collector and hint fallback. Add bounded evidence and separate runtime, role, project and infrastructure classifications behind existing routing. Fix false negatives on unconventional ports with corroboration. Constrain incidental root inference. | Verify nonstandard Node.js and representative Python, Java, Go, Rust, PostgreSQL and Redis fixtures, generic runtimes, home markers, protected infrastructure, PID reuse, and legacy contracts. |
| B Host resources | Introduce `system`, low-cost memory and CPU samples, verified local disk capacity, opt-in bounded process collection, and application, ancestry and project views. | Require measured collection bounds, explicit field availability, and no authorization from the expanded inventory. |
| C Docker resources | Add compatible read-only `audit`, `storage`, `duplicates`, and `stats` dispatch. Start with exact local endpoints and limited fields. Investigate per-field Docker version support and virtual-disk metadata as optional capabilities. | Validate legacy Docker output, version and alias handling, privacy-safe lifecycle evidence, bounded stats and storage accounting. |
| D Diagnostics | Add shared evidence-backed rules, stable IDs, explicit disk policy, redacted JSON and manual next steps. | Review deterministic rules, duplicate ambiguity, conflicts, metrics without sufficient evidence, and uncertainty propagation. |
| E Dashboard | Deliver Overview, Network, Processes, Projects, Docker, Storage, Diagnostics and Changes. Preserve `1`–`4`, and add `0`, `5`, `6`, and `7`. Reuse existing typed collectors and the Network confirmation. | Review Windows ConPTY, Linux-on-WSL2, narrow/wide rendering, stale states, single-flight refresh, and process-action isolation. Obtain standalone Windows Terminal owner acceptance. |
| F Stabilization | Repeat the baseline on comparable environments, run compatibility and safety suites, complete dependency, schema and packaging audits. | Resolve material regressions, verify reproducible artifact hashes and publish a scoped platform matrix. |
| G Release | Prepare changelog, documentation and distribution artifacts. Review exact release SHA, hosted CI, version and digest policy with the owner. | Obtain separate approval for tag, GitHub release and protected OIDC publication. |

## Primary risks and mitigation order

- **False attribution.** Fix this first. Use a verified-root policy and model unknown/inferred separately before reusing project results in accounting or diagnostics.
- **Metric semantics and overlap.** Define units and provider scope before grouping, especially Windows working set, Linux RSS, private/unique memory and Docker host versus container memory.
- **Docker fan-out and version drift.** The baseline mapping command reads a narrow running listing. Audit and storage need bounds even on large `--all` fixtures. Recent `/system/df` shapes differ by Engine API version, so parsing needs version-aware fixtures and explicit fallbacks. [Docker API version history](https://docs.docker.com/reference/api/engine/version-history/)
- **Identity, privacy and terminal regressions.** Keep authorization outside resource pipelines, serialize through explicit allowlists, and validate source budgets before defaulting any new view on.
- **Unverified platforms and release integrity.** Treat Windows, Linux container, native Linux and macOS evidence independently. Preserve the released tags, public artifacts and workflow protection through development.

## Decision

Phase 0 is accepted. Phase A adds bounded developer evidence and project attribution to the existing CLI routes. [Implementation and validation](PHASE_A.md)

Phase B adds the independently routed `system` command. [Phase B implementation and validation](PHASE_B.md)

Phase C adds bounded, read-only Docker lifecycle, storage, statistics and preview evidence. [Phase C implementation and validation](PHASE_C.md)

Phase D adds unified diagnostic findings with source coverage, confidence, and manual investigative actions. [Phase D implementation and validation](PHASE_D.md)

Phase E delivers the eight-view dashboard and measured collection limits. Standalone Windows Terminal acceptance remains open. [Phase E implementation and validation](PHASE_E.md)

Phase F hardens local state, Docker query admission, dashboard workers, and Windows process collection under the feature freeze. Phase G engineering and public publication are separate approval gates. The latter requires exact-source hosted CI, standalone terminal acceptance, verified artifacts, and protected trusted publishing. [Phase F findings and release blockers](PHASE_F.md)
