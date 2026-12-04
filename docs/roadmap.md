# v0.2.0 backlog

Phases A and B on `develop/v0.2.0` add grouped inventory, passive port preflight, and guided resolution. Phase C can add opt-in project and local Docker attribution that records provenance and leaves unknown associations explicit. Docker metadata must stay separate from verified host socket ownership. Network-state snapshots and the dashboard follow after attribution is verified.

[Phase A implementation, measurements, and validation](phase-a.md) · [Phase B implementation, measurements, and validation](phase-b.md)

| Priority | Work | Completion check |
| --- | --- | --- |
| 1 | Improve diagnostics for partial or denied socket visibility | Show what the current process can observe and distinguish a missing permission from an empty result. Cover Windows, Linux, and macOS in tests. |
| 2 | Validate the existing guarded Linux management path on native Linux | Exercise owned disposable listeners and refusal cases in a native user session. Update the platform matrix with observed results. |
| 3 | Improve the monitoring and review onboarding | Make it easier to identify when a recorded watch provides enough evidence to review a listener. Preserve the existing sampling and authorization guarantees. |
| 4 | Add feedback-driven CLI output refinements | Use redacted examples to identify specific readability or scripting problems. Keep current JSON and CSV contracts stable. |

Share workflow feedback in [GitHub Discussions](https://github.com/yuckyou1/PortSweep/discussions) and reproducible bugs in [GitHub Issues](https://github.com/yuckyou1/PortSweep/issues). Follow the [security policy](../SECURITY.md) for private vulnerability reports.
