# Phase G release candidate and final acceptance

Phase G prepares the local `0.3.0rc1` candidate on `develop/v0.3.0` from the approved Phase F source `4e133a551d1c65d3bd68431be6d64a005f80ad58`. Review the exact candidate SHA and local SHA-256 values in `reports/v030-phase-g/candidate.json` and `dist/SHA256SUMS` in that report directory. [Phase F security and performance evidence](PHASE_F.md)

## Release baseline

- Public `main` is `07f114a8a2310e7f9f0933bb6a9f9d85f3dd0097` and is an ancestor of the accepted Phase F checkpoint. The four maintenance commits already reach the development branch through its earlier integration. The inspected remote has no `develop/v0.3.0` branch and no additional main commits to integrate.
- GitHub lists the existing v0.1.0 and v0.2.0 releases. The annotated tags peel to `5a09cc261f8a3eaf42a1dfa51262bdfcc609658d` and `0afbf7f246c6cf6869556fd81638ff06bae068d1`. PyPI lists those two versions with the approved unyanked files. The candidate and v0.3.0 are absent at the baseline check. [GitHub releases](https://github.com/yuckyou1/PortSweep/releases) · [PyPI project](https://pypi.org/project/portsweep/)
- Phase A–F evidence remains in the versioned validation documents. Phase G preserves the product code, process authorization policy, privacy contracts, and read-only Docker rules. Local changes cover candidate metadata, release automation, public documentation, demonstration renders, and acceptance helpers.

## Build and CI

`tools/build_release.py` archives the chosen Git commit once, extracts two separate clean source directories, builds and normalizes both pairs using the commit epoch, checks both distributions with strict Twine, and only stages files when SHA-256 values match. Build reproducibility is scoped to the recorded OS, Python patch version, and build tools. The local RC and the eventual stable CI artifacts have independently approved checksums.

The candidate preserves Windows, Ubuntu, and macOS across Python 3.11–3.14. Each platform has core and optional Textual jobs, plus the separate dependency and secret checks. The existing Ubuntu/Python 3.12 push job builds and verifies the canonical tagged-publication inputs without adding a new job. Hosted candidate CI requires explicit approval to push. [CI and stable sequence](RELEASE_RUNBOOK.md)

## Security and publication protection

Review and validation retain Phase F's link protections, process identity rechecks, Docker query restrictions, and scheduler bounds. The candidate changes no process or Docker authority. The publication workflow now requires an explicit successful `main` CI run ID. It checks the workflow, repository, event, main branch, exact tag commit, and both approved hashes before a separate deploy job can enter the `pypi` environment. Only verified files are handed over. This permits PyPI verification before the public GitHub release is created.

The live GitHub environment shows required reviewer `yuckyou1`, `can_admins_bypass: false`, `prevent_self_review: false` for the approved solo-maintainer policy, and exact Tag rules for `v0.1.0` and `v0.2.0`. The owner must add exactly `v0.3.0` before publication. The public PyPI v0.2.0 attestation identifies `yuckyou1/PortSweep`, `publish.yml`, and `pypi`. The active registered publisher is a separate owner-side verification. [GitHub environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) · [PyPI Trusted Publishers](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)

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
| Performance | The Phase F paired quick-diagnostics median exceeded two seconds during Docker lifecycle timeout conditions. The underlying source remains bounded and coverage is visible. |

Stable promotion and public release are both **NO-GO** at the candidate owner acceptance checkpoint. [Platform matrix](PLATFORM_CAPABILITIES.md) · [Release runbook](RELEASE_RUNBOOK.md)
