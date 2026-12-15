# PortSweep v0.3.0 product scope

**PortSweep — Your development environment, under control.**

PortSweep helps developers connect local services, processes, Docker environments, and resource consumption to their projects. The v0.3.0 release should answer what is running, which observations can be attributed, what is accumulating, and what to inspect next. It remains a lightweight, local-first MIT-licensed utility with an optional terminal dashboard.

## Evidence behind the release

The owner previously observed 544 Docker containers, 165 images, 133.9 GB of reported image storage, 54.69 GB of reported build cache, 169 volumes, and a Docker virtual disk of approximately 223.93 GiB. Inactive test containers, overlapping previews, restart loops, and native Node.js listeners on unconventional ports also appeared in that session. These are historical observations. The two storage figures and the virtual disk describe different accounting surfaces and cannot be added to calculate reclaimable space.

The existing socket inventory can explain bindings and verified owners. It leaves processes without visible listeners out of view. A runtime on an unfamiliar port can miss the current `--dev` rules, and marker-only inference can associate infrastructure with an incidental ancestor. Current Docker mapping output emphasizes visible published ports. Broader lifecycle and storage evidence belongs in separate, read-only views.

## User outcomes and release scope

| User question | v0.3.0 outcome |
| --- | --- |
| Why did `--dev` miss my service? | Explain runtime, listener, project, and context evidence with confirmed, inferred, ambiguous, and unknown states. |
| What uses resources without opening a listener? | Show opt-in process sampling plus host memory, CPU and local filesystem usage. Group by application, verified process tree or project when the evidence supports it. |
| Which local Docker environments warrant inspection? | Report lifecycle, health, Compose grouping, image and volume references, candidate duplicates, bounded stats, and daemon-reported storage. |
| What should I investigate first? | Provide stable findings with severity, observations, confidence, limitations, and a safe manual next action. |
| Can I see this together? | Extend the optional Textual dashboard with shared evidence, freshness indicators, and keyboard-first drill-down. |

Developer ecosystem coverage starts with Node.js, Python, Java, Go, Rust, PostgreSQL and Redis. Framework evidence is limited to recognized, bounded local metadata. Generic runtime execution, a conventional port, and a marker in an unrelated profile directory are insufficient on their own. Docker observations and native process observations retain distinct identities and accounting scopes.

## Boundaries

- Runtime is local and offline-capable. Core dependencies stay small and dashboard dependencies remain optional. Telemetry, model APIs, and mandatory cloud services are outside the product boundary.
- Docker access is read-only. Automatic cleanup, image and volume deletion, Docker virtual-disk operations, automatic termination, and project lifecycle execution are outside v0.3.0. Existing explicit socket-management operations retain their current safety model.
- Remote management, cloud dashboards, registry editing, Windows service tuning, and OS debloating are outside scope. Project profiles and explicit session lifecycle management are reserved for v0.4.0. Agent integration and optional MCP interfaces are reserved for v0.5.0.
- Host load, OS visibility, supported adapters, and sampling cadence qualify every observation. Suggested investigation handles are advisory. “Unused,” “duplicate,” and “reclaimable” require evidence specific to the source and never confer cleanup authority.

See [CLI contract](CLI_CONTRACT.md), [platform capabilities](PLATFORM_CAPABILITIES.md), and [acceptance criteria](ACCEPTANCE_CRITERIA.md).
