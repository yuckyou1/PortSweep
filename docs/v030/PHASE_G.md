# Phase G release candidate and final acceptance

Phase G prepares the local `0.3.0rc1` candidate on `develop/v0.3.0` from the approved Phase F source `4e133a551d1c65d3bd68431be6d64a005f80ad58`. Review the exact candidate SHA and local SHA-256 values in `reports/v030-phase-g/candidate.json` and `dist/SHA256SUMS` in that report directory. [Phase F security and performance evidence](PHASE_F.md)

This record covers RC1. The subsequent owner-requested refinements use the [RC2 visual acceptance checklist](RC2_VISUAL_UAT.md).

## Release baseline

- Public `main` is `07f114a8a2310e7f9f0933bb6a9f9d85f3dd0097` and is an ancestor of the accepted Phase F checkpoint. The four maintenance commits already reach the development branch through its earlier integration. The inspected remote has no `develop/v0.3.0` branch and no additional main commits to integrate.
- GitHub lists the existing v0.1.0 and v0.2.0 releases. The annotated tags peel to `5a09cc261f8a3eaf42a1dfa51262bdfcc609658d` and `0afbf7f246c6cf6869556fd81638ff06bae068d1`. PyPI lists those two versions with the approved unyanked files. The candidate and v0.3.0 are absent at the baseline check. [GitHub releases](https://github.com/yuckyou1/PortSweep/releases) · [PyPI project](https://pypi.org/project/portsweep/)
- Phase A–F evidence remains in the versioned validation documents. Phase G preserves the product code, process authorization policy, privacy contracts, and read-only Docker rules. Local changes cover candidate metadata, release automation, public documentation, demonstration renders, and acceptance helpers.

## Build and CI

`tools/build_release.py` archives the chosen Git commit once, extracts two separate clean source directories, builds and normalizes both pairs using the commit epoch, checks both distributions with strict Twine, and only stages files when SHA-256 values match. Build reproducibility is scoped to the recorded OS, Python patch version, and build tools. The local RC and the eventual stable CI artifacts have independently approved checksums.

The candidate preserves Windows, Ubuntu, and macOS across Python 3.11–3.14. Each platform has core and optional Textual jobs, plus the separate dependency and secret checks. The existing Ubuntu/Python 3.12 push job builds and verifies the canonical tagged-publication inputs without adding a new job. Hosted candidate CI requires explicit approval to push. [CI and stable sequence](RELEASE_RUNBOOK.md)

## Local validation

| Environment | Evidence |
| --- | --- |
| Windows 11 standard user, Python 3.12.3 | 592 passed, 9 capability skips. Native ConPTY exercised all eight views, live resize, and terminal restoration. Four additional ConPTY runs exercised repeated startup and shutdown. |
| Non-root Docker on WSL2, Python 3.12.16, kernel 5.15.167.4 | 578 passed, 23 capability skips. Installed-wheel PTY passed navigation, cancellation, resize, and alternate-screen restoration. No host Docker socket was mounted. |
| Windows distribution installs | Fresh offline core and Textual installations from both archive formats, from outside the source tree. Both entry points and version output passed. The core installation worked without Textual. Official v0.2.0 core and Textual installations were smoke-tested separately. An isolated upgrade preserved schema 3 watch data and a named snapshot and accepted a new snapshot. |
| Windows CLI and Docker Desktop | Quick-start commands ran with a disposable loopback listener and fresh application state. The local Linux Engine answered audit, statistics, and duplicate checks. Storage and some deep diagnostic sources reported partial coverage. |

The exact artifact checks and raw outputs are in the local acceptance directory. The archive inspection verifies dependency and Python metadata, the console entry point, every wheel RECORD hash, and the absence of private paths, local state, caches, and public demonstration media.

## Security and publication protection

Review and validation retain Phase F's link protections, process identity rechecks, Docker query restrictions, and scheduler bounds. The candidate changes no process or Docker authority. The publication workflow now requires an explicit successful `main` CI run ID. It checks the workflow, repository, event, main branch, exact tag commit, and both approved hashes before a separate deploy job can enter the `pypi` environment. Only verified files are handed over. This permits PyPI verification before the public GitHub release is created.

On December 16, 2026, pip-audit 2.10.1 queried PyPI's advisory service for 38 recorded dependency versions and four declared minimum versions. It reported no known vulnerabilities in those versions. Runtime dependencies remain psutil and Rich, with Textual optional. The Windows validation used psutil 7.2.2, Rich 15.0.0, and Textual 8.2.8. The package is MIT-licensed and those direct dependency licenses remain BSD-3-Clause, MIT, and MIT, respectively. Exact pins and audit output are in the acceptance directory. The local workflow verifier allowed the expected case and refused 14 mismatched inputs or CI/artifact conditions.

The live GitHub environment shows required reviewer `yuckyou1`, `can_admins_bypass: false`, `prevent_self_review: false` for the approved solo-maintainer policy, and exact Tag rules for `v0.1.0` and `v0.2.0`. The owner must add exactly `v0.3.0` before publication. The public PyPI v0.2.0 attestation identifies `yuckyou1/PortSweep`, `publish.yml`, and `pypi`. The active registered publisher is a separate owner-side verification. [GitHub environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) · [PyPI Trusted Publishers](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)

## Performance

Alternating Phase F and candidate Windows wheel runs used the same interpreter and host. Median results in milliseconds were 715 / 557 for fresh CLI version startup, 1,045 / 1,029 for the default scan, 838 / 861 for system JSON, 3,062 / 2,614 for quick diagnostics, and 14,056 / 12,015 for deep diagnostics. Startup had eight trials per version, scan, system and quick had five, and deep had three. The application source is identical. Workstation load and Docker coverage varied, so these timings describe the run and establish no speedup. Candidate quick diagnostics still exceeded the approximate two-second target. Four synthetic ConPTY sessions observed navigation key-to-frame times of 2.2–29.2 ms and cancellation of 15.7–49.4 ms.

A separate paired run compared the published v0.2.0 wheel with the candidate on four shared routes. Medians in milliseconds were 257 / 292 for version startup, 474 / 484 for default scan, 569 / 566 for project JSON, and 555 / 551 for legacy Docker JSON. This run had eight startup trials and five trials per other route for each version. These local samples include startup and source collection.

## Stability evidence

The Windows workload revisits all eight dashboard views, resizes from 80×24 to 200×60, exercises pause and refresh, requests Docker storage and deep diagnostics, and cancels in-flight work. It includes 5,000 synthetic bindings every third cycle. The acceptance directory records resource peaks and trajectories, observation cache limits, collection and thread counts, children, handles, SQLite counts, temporary files, and shutdown. The first run captured 46 uninterrupted minutes before a 74-minute sample gap. Its post-gap completion is excluded from continuous-hour evidence. The rerun uses an independent Windows awake-time counter and checks for sample gaps. Terminal exit and restoration are exercised separately in repeated ConPTY and PTY sessions.

A separate five-minute SQLite run used a disposable database and real reads and writes. It completed 143 cycles, bounded the visible history to 500 rows, and closed all 288 connections it opened. The synthetic stability workload and installed-package validation never require a user's history or a host Docker socket in the test container.

## Demonstration and acceptance

The [dashboard gallery](../dashboard.md#dashboard-gallery) and [walkthrough](../../assets/branding/v030/walkthrough.gif) come from the actual candidate dashboard with synthetic observations. The walkthrough follows a development listener into its project, reviews Docker lifecycle and storage, and opens a diagnostic finding. The source archive and wheel leave the repository demonstration media out of the installed distribution.

Use the [standalone Windows Terminal checklist](OWNER_UAT.md) with the exact verified candidate wheel. ConPTY, an installed-wheel Linux PTY, and headless rendering provide independent evidence and do not confer owner acceptance.

## Remaining gates

| Gate | State |
| --- | --- |
| Standalone Windows Terminal | The owner must personally complete the exact candidate UAT and record acceptance. |
| Candidate hosted CI | Approval to push the exact candidate and run the 26 hosted jobs remains open. |
| Stable source and distribution | Separate approval to change to `0.3.0`. Rebuild, audit, test, and verify hosted CI for the exact stable source, then request main promotion and rerun on main. |
| Protected publication | Owner must verify the publisher and add the exact `v0.3.0` tag rule, approve the source and stable artifact hashes and explicitly review the pending deployment. |
| Platform limits | Native Linux termination and daemon behavior, fresh macOS runtime evidence, Windows-container Engine metrics, and active VHDX attribution retain their documented limitations. macOS capacity remains unsupported. |
| Performance | The candidate quick-diagnostics median was 2.61 seconds on the measured Windows Docker workload. Review the missed two-second target at acceptance. Source deadlines and explicit partial coverage remain in place. |

Stable promotion and public release are both **NO-GO** at the candidate owner acceptance checkpoint. [Platform matrix](PLATFORM_CAPABILITIES.md) · [Release runbook](RELEASE_RUNBOOK.md)
