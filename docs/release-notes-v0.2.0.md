# PortSweep v0.2.0

**Find the services you forgot were running.** PortSweep now helps you diagnose a local port conflict before starting a development stack, group endpoints by verified process, and see what changed between captures.

- Group TCP and UDP bindings by process. Sort by memory or binding count and filter by process name, PID, port, and development runtime evidence.
- Use `portsweep check` for passive port preflight. `portsweep free --dry-run` previews the impact of stopping a process, and `--suggest` lists alternative ports without reserving them.
- Inspect project hints from verified local working directories and Docker mappings from an approved local endpoint. PortSweep displays this context alongside verified socket ownership.
- Save named local snapshots and compare them with other captures or the current inventory. Diffs preserve visibility limits and identify evidence of process replacement.
- Install the optional `tui` extra for `portsweep top`. Search and inspect bindings, expand unresolved observations, and browse Projects, Docker, and Changes from the keyboard.

Windows termination is immediate and requires explicit authorization. Linux process actions require a verified native user scope and a pinned pidfd. macOS management, local project attribution, local Docker integration, and named snapshots remain unavailable. Socket visibility depends on OS permissions.

Recording or saving a snapshot can migrate existing history to schema 3. Keep a closed schema 2 backup if you may return to v0.1.0, which cannot open a schema 3 database. [Platform matrix](https://github.com/yuckyou1/PortSweep/blob/v0.2.0/docs/platforms.md) · [Storage migration](https://github.com/yuckyou1/PortSweep/blob/v0.2.0/docs/storage.md#schema-and-migration) · [Full changelog](https://github.com/yuckyou1/PortSweep/blob/v0.2.0/CHANGELOG.md)
