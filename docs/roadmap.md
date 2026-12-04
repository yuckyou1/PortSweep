# v0.2.0 backlog

Phase A on `develop/v0.2.0` adds process-grouped inventory, compact output, and developer filters. Phase B will build passive port preflight and guided conflict resolution on that inventory. Project and container attribution, network-state snapshots, and the dashboard follow after those workflows are verified.

[Phase A implementation, measurements, and validation](phase-a.md)

| Priority | Work | Completion check |
| --- | --- | --- |
| 1 | Improve diagnostics for partial or denied socket visibility | Show what the current process can observe and distinguish a missing permission from an empty result. Cover Windows, Linux, and macOS in tests. |
| 2 | Validate the existing guarded Linux management path on native Linux | Exercise owned disposable listeners and refusal cases in a native user session. Update the platform matrix with observed results. |
| 3 | Improve the monitoring and review onboarding | Make it easier to identify when a recorded watch provides enough evidence to review a listener. Preserve the existing sampling and authorization guarantees. |
| 4 | Add feedback-driven CLI output refinements | Use redacted examples to identify specific readability or scripting problems. Keep current JSON and CSV contracts stable. |

Share workflow feedback in [GitHub Discussions](https://github.com/yuckyou1/PortSweep/discussions) and reproducible bugs in [GitHub Issues](https://github.com/yuckyou1/PortSweep/issues). Follow the [security policy](../SECURITY.md) for private vulnerability reports.
