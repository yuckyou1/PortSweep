# v0.2.0 backlog

Phases A through F on `develop/v0.2.0` cover grouped inventory, port preflight, guided resolution, opt-in project and Docker context, local snapshots and diffs, the optional terminal dashboard, and release-candidate stabilization. Phase G covers owner-approved hosted validation and publication preparation.

[Phase A implementation, measurements, and validation](phase-a.md) · [Phase B implementation, measurements, and validation](phase-b.md) · [Phase C implementation, measurements, and validation](phase-c.md) · [Phase D implementation, measurements, and validation](phase-d.md) · [Phase E implementation, measurements, and validation](phase-e.md) · [Phase F stabilization and release gates](phase-f.md)

| Priority | Work | Completion check |
| --- | --- | --- |
| 1 | Close the release candidate gates | Run the hosted matrix on the reviewed commit, complete the standalone Windows Terminal check, and review the release workflow and artifacts before owner approval. |
| 2 | Validate the existing guarded Linux management path on native Linux | Exercise owned disposable listeners and refusal cases in a native user session. Update the platform matrix with observed results. |
| 3 | Improve the monitoring and review onboarding | Make it easier to identify when a recorded watch provides enough evidence to review a listener. Preserve the existing sampling and authorization guarantees. |
| 4 | Add feedback-driven CLI output refinements | Use redacted examples to identify specific readability or scripting problems. Keep current JSON and CSV contracts stable. |

Share workflow feedback in [GitHub Discussions](https://github.com/yuckyou1/PortSweep/discussions) and reproducible bugs in [GitHub Issues](https://github.com/yuckyou1/PortSweep/issues). Follow the [security policy](../SECURITY.md) for private vulnerability reports.
