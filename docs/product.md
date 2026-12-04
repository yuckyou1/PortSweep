# Product and competitive research

## Research findings

The comparison covers public documentation and project descriptions reviewed on 4 December 2026. Feature comparisons refer to documented workflows.

| Tool | What it already solves |
| --- | --- |
| Windows netstat | Lists active TCP connections and listening TCP/UDP ports. `-o` adds PIDs, `-b` adds executables when permissions permit, and an interval repeats output. [Microsoft documentation](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netstat) |
| Linux ss | Filters kernel socket state, including listeners, and can show process and TCP internals. [iproute2 manual source](https://github.com/iproute2/iproute2/blob/main/man/man8/ss.8) |
| lsof | Maps open files and network sockets to processes and supports filtered and repeatable output. [Upstream repository and manual](https://github.com/lsof-org/lsof) |
| Sysinternals TCPView | Provides live Windows TCP/UDP endpoint and owner views, highlights changes, and includes the Tcpvcon CLI with CSV output. [Microsoft documentation](https://learn.microsoft.com/en-us/sysinternals/downloads/tcpview) |
| whatport and portwho | Offer direct port-to-process lookup. whatport also lists TCP/UDP endpoints and exports JSON. Both offer optional termination. [whatport on PyPI](https://pypi.org/project/whatport/), [portwho on PyPI](https://pypi.org/project/portwho/) |
| portop | Offers a live TUI, socket ownership, JSON snapshots, and saved baselines with diffs. This is the closest CLI comparison for recurring audits. [Upstream repository](https://github.com/padovanl/portop) |
| Portracker | Offers self-hosted discovery and monitoring across hosts and containers, with a dashboard and port history. [Upstream repository](https://github.com/Mostafa-Wahied/portracker) |

The underserved workflow is a repeatable workstation review. Start with a useful unprivileged inventory, then come back to a bounded local history that explains which process instance stayed visible, what TCP evidence was sampled, and how much of the interval the collector could assess. Baselines, live views, and port-to-PID lookup are already available elsewhere.

Developers would have a reason to install PortSweep if `scan` immediately answers which service owns a port and how it is bound, even when some metadata is inaccessible. They would have a reason to return if a recorded watch makes recurring services reviewable, retains explicit gaps, and produces a shareable redacted report. Validate these hypotheses with hands-on developer trials before the public release.

## Name

GitHub confirmed [yuckyou1/PortSweep](https://github.com/yuckyou1/PortSweep). On 4 December 2026, the exact [PyPI JSON endpoint](https://pypi.org/pypi/portsweep/json) and [Simple index endpoint](https://pypi.org/simple/portsweep/) returned HTTP 404. No listing was visible. PyPI may restrict names, and availability can change before registration. An unrelated [PortSweep shell project](https://github.com/fragsh3ll/PortSweep) already uses the name on GitHub. Use the official repository URL to distinguish the projects and recheck before public release.

## MVP requirements

- Inventory visible IPv4 and IPv6 TCP listeners and UDP bound endpoints. Show protocol, address, port, bind scope and process ownership when available.
- Inspect process name, PID, account, creation time, uptime, resident memory and executable path with field-level permission handling. Add conservative development-service hints from executable names and port associations. Label every hint with its evidence.
- Review non-loopback bindings and sample TCP activity from local OS tables. Track observation coverage and preserve ambiguity. Keep UDP binding rows separate from TCP activity.
- Record history only when requested, surface evidence-based review candidates and support JSON and CSV exports with explicit privacy controls.
- Keep operation local and read-only with respect to the host. MVP scope excludes remote probes, DNS lookups, packet capture, telemetry, process control and service or firewall changes.
