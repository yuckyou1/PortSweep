# Implementation roadmap and Phase A checkpoint

Local Phase 0 branch `develop/v0.3.0` starts from the exact published `v0.2.0` source. The four later maintenance changes stay available on `main`. Reconcile those changes before application implementation, using a history-preserving integration that includes the Windows state-path and report error fixes. Confirm the branch, commit and clean tracked state before setting `0.3.0.dev0` in Phase A. [Maintenance CI](https://github.com/yuckyou1/PortSweep/actions/runs/48261944737)

| Phase | Work | Checkpoint |
| --- | --- | --- |
| 0 Design and baseline | Verify release and branches, audit boundaries, run aggregate local and synthetic measurements, prepare these documents. | Confirm measured and unavailable capabilities, review the design and obtain explicit Phase A approval. |
| A Developer evidence | Preserve the socket collector and hint fallback. Add bounded evidence and separate runtime, role, project and infrastructure classifications behind existing routing. Fix false negatives on unconventional ports with corroboration. Constrain incidental root inference. | Verify nonstandard Node.js and representative Python, Java, Go, Rust, PostgreSQL and Redis fixtures, generic runtimes, home markers, protected infrastructure, PID reuse, and legacy contracts. |
| B Host resources | Introduce `system`, low-cost memory and CPU samples, verified local disk capacity, opt-in bounded process collection, and application, ancestry and project views. | Require measured collection bounds, explicit field availability, and no authorization from the expanded inventory. |
| C Docker resources | Add compatible read-only `audit`, `storage`, `duplicates`, and `stats` dispatch. Start with exact local endpoints and limited fields. Investigate per-field Docker version support and virtual-disk metadata as optional capabilities. | Validate legacy Docker output, version and alias handling, privacy-safe lifecycle evidence, bounded stats and storage accounting. |
| D Diagnostics | Add shared evidence-backed rules, stable IDs, explicit disk policy, redacted JSON and manual next steps. | Review deterministic rules, duplicate ambiguity, conflicts, metrics without sufficient evidence, and uncertainty propagation. |
| E Dashboard | Wire shared observations and findings to Overview, Processes, Projects, Docker, Storage and Changes. Keep existing `1`–`4` routes. Add `0` for Overview and `5` for Storage as initial proposals, with the help overlay and monochrome mode. | Run narrow/wide Textual and real-terminal tests. Verify keyboard access, stale values, single-flight refresh and safe process-action isolation. |
| F Stabilization | Repeat the baseline on comparable environments, run compatibility and safety suites, complete dependency, schema and packaging audits. | Resolve material regressions, verify reproducible artifact hashes and publish a scoped platform matrix. |
| G Release | Prepare changelog, documentation and distribution artifacts. Review exact release SHA, hosted CI, version and digest policy with the owner. | Obtain separate approval for tag, GitHub release and protected OIDC publication. |

## Primary risks and mitigation order

- **False attribution.** Fix this first. Use a verified-root policy and model unknown/inferred separately before reusing project results in accounting or diagnostics.
- **Metric semantics and overlap.** Define units and provider scope before grouping, especially Windows working set, Linux RSS, private/unique memory and Docker host versus container memory.
- **Docker fan-out and version drift.** The baseline mapping command reads a narrow running listing. Audit and storage need bounds even on large `--all` fixtures. Recent `/system/df` shapes differ by Engine API version, so parsing needs version-aware fixtures and explicit fallbacks. [Docker API version history](https://docs.docker.com/reference/api/engine/version-history/)
- **Identity, privacy and terminal regressions.** Keep authorization outside resource pipelines, serialize through explicit allowlists, and validate source budgets before defaulting any new view on.
- **Unverified platforms and release integrity.** Treat Windows, Linux container, native Linux and macOS evidence independently. Preserve the released tags, public artifacts and workflow protection through development.

## Decision

**GO for Phase A after owner approval.** The existing verified identity and path boundaries can support a scoped classification improvement without a new dependency, database migration or management redesign. The first change should cover the nonstandard-listener false negative and incidental-root/infrastructure false attribution, with regression fixtures and measurements before broader rollout. Missing native platform measurements limit later capability claims. They do not block controlled Phase A fixtures. Phase 0 stops at this approval checkpoint.
