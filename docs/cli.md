# CLI reference

Use `portsweep COMMAND --help` for arguments and defaults. All long options require their full spelling. `--no-color` disables color. Redirected watch writes plain snapshots rather than a live cursor display.

| Command | What it shows or changes |
| --- | --- |
| `scan [--group endpoint or process] [--compact] [filters]` | Current local bindings and associated processes. The observed count covers the whole snapshot. Matching counts and memory honor the selected filters. |
| `check PORT [PORT ...] [--tcp or --udp] [--address IP] [--json] [--docker]` | Passive preflight, TCP by default. |
| `free PORT [--tcp or --udp] [--pid PID] [--dry-run] [--docker]` | Guided selection, inspection, and explicit authorization. |
| `free PORT --suggest [--tcp or --udp] [--address IP] [--range START-END] [--count N] [--docker]` | Bounded, unreserved candidates based on one passive snapshot. |
| `inspect PORT[/tcp or /udp] [--project [--show-paths]] [--docker]` | Visible socket owners and opt-in project or Docker context. |
| `projects [--path PATH] [--process NAME] [--port PORT] [--compact] [--sort name or memory] [--json] [--show-paths]` | Group listeners by inferred project. |
| `system [--memory] [--cpu] [--disk] [--processes] [--json]` | Observe local host resources and opt into process metrics on the v0.3.0 development branch. [System options and metric definitions](v030/PHASE_B.md) |
| `docker [--port HOSTPORT] [--project NAME] [--compact] [--json]` | List reported published mappings from approved local Docker. |
| `docker audit\|storage\|stats\|duplicates` | Read-only Docker resource evidence on the v0.3.0 development branch. [Docker resource options and schemas](v030/PHASE_C.md) |
| `doctor` | Socket collection, metadata capabilities, and local history location. |
| `diagnose [--quick or --deep] [--category CATEGORY] [--json]` | Evidence-based, read-only resource findings on the v0.3.0 development branch. [Rules, thresholds and coverage](v030/PHASE_D.md) |
| `watch [--interval SECONDS] [--duration SECONDS] [--port PORT] [--tcp or --udp] [--non-loopback] [--record]` | Foreground samples. Two seconds by default. Only `--record` stores observations. |
| `top [--refresh SECONDS] [--no-color]` | Open the optional interactive dashboard on Overview. The Network timer defaults to four seconds and accepts whole seconds from 2 through 120. See [dashboard controls](dashboard.md). |
| `history [--port PORT] [--days DAYS]` | Recorded evidence. Seven-day default. |
| `storage status` | History location, size, schema, and counts. |
| `storage prune --days DAYS [--dry-run or --yes]` | Preview removal and require an interactive confirmation or the exact `--yes` flag. |
| `snapshot save NAME` | Explicitly capture and save visible TCP and UDP bindings. |
| `snapshot list` | Show saved names, times, coverage, and logical sizes. |
| `snapshot inspect NAME [--json]` | Show a saved capture. JSON redacts local identifiers. |
| `snapshot delete NAME [--dry-run or --yes]` | Preview and explicitly delete one capture. |
| `diff BASELINE [TARGET] [--compact or --json]` | Compare a saved baseline with current or saved state. |
| `idle [--port PORT] [--non-loopback] [--days DAYS] [--explain]` | Compare current verified listeners with recent single-session evidence. Use `--help` for configurable thresholds and sort options. |
| `report scan, history, or idle [--format json or csv] [--output PATH]` | Export [versioned records](report-schema.md) to stdout or a new file. Default output is redacted. |
| `kill PORT [--tcp or --udp] [--pid PID] [--dry-run or --yes] [--force] [--timeout SECONDS]` | [Preview and authorize](management.md) one current local process owner. |
| `cleanup [--days DAYS] [--non-loopback] [--dry-run]` | Use review evidence to preview current candidates. An interactive terminal is required to select and authorize individual PIDs. |

Exit 0 generally means usable output, a successful action, preview, or explicit cancellation. Exit 1 indicates an unavailable operation, a refusal, or incomplete management verification. Exit 2 indicates invalid arguments. An interrupted watch or management workflow returns 130 when interrupted by the CLI. An empty usable inventory or missing optional history can return 0 with an explanatory message.

## Scan inventory

The default view lists individual endpoints. `--group process` groups matching endpoints by verified PID and creation time. Each unverified binding stays separate, even when the OS returns the same numeric PID. Grouped output previews up to three matching binds per group, or one with `--compact`. Each protocol’s port list previews up to four distinct ports. To expand, run an endpoint scan with `--pid PID` and add the original filters if you want the same subset. `inspect PORT/tcp` shows all visible TCP owners on that port.

Filters combine with AND:

| Option | Matching rule |
| --- | --- |
| `--tcp`, `--udp` | TCP listeners or UDP bindings respectively. Mutually exclusive. |
| `--non-loopback` | Wildcard and specific-interface binds. Unknown scope is excluded. |
| `--process NAME` | Case-insensitive literal substring of a verified process name. Missing names are excluded. |
| `--pid PID` | Exact observed PID. Rows with unresolved process ownership may match. |
| `--port PORT` | Exact local port. Select the protocol separately if needed. |
| `--min-memory MIB` | Known resident set size of at least the supplied value, in MiB (1,048,576 bytes). Decimals and zero are accepted. Excludes unknown RSS. Covers the whole process, including potentially shared pages. |
| `--dev` | TCP listeners with inferred development application or tooling evidence. Verified runtime or executable evidence plus a corroborating local project or verified development-tool parent can qualify on any port. The previous Node.js, Python and Java conventional-port hints remain a weaker fallback for those matching bindings. |

`--sort port` is the default, using the smallest matching port for each group. Name and PID sort ascending. Memory, uptime, and endpoint count sort descending. Unknown values sort last for name, PID, memory, and uptime. `--sort endpoints` requires `--group process` and counts matching bindings within each group.

Scope counts, ownership counts, and deduplicated known RSS describe the matching subset. Both views retain the socket coverage and its limitations. An empty subset on a partial snapshot leaves other bindings unverified. Scope describes a local bind and cannot establish external reachability.

Use `inspect PORT --project` to explain classification and project evidence. An unconventional port needs corroboration beyond the runtime name. A dependency declaration describes the project and leaves the running framework uncertain. The dashboard's Network developer filter loads the same bounded classification on demand. Its status identifies the conventional-port fallback while fresh evidence is unavailable. [Phase A evidence and limitations](v030/PHASE_A.md)

## Port preflight

`check` reads one local socket table and defaults to TCP listeners. Pass up to 256 port arguments. Duplicates collapse in first-request order. `--address` accepts a numeric IPv4 or IPv6 literal without brackets. IPv6 zones can use interface names or numbers. Without an address, all visible bindings of the requested protocol on that port are relevant.

Address-specific checks consider exact binds, wildcards, and IPv4-mapped IPv6 addresses. A native IPv6 wildcard crossing into IPv4 is possible overlap because the socket’s IPv6-only option is unavailable. An omitted or unmatched IPv6 zone can make otherwise matching addresses ambiguous. Shared ownership on the matching binds also makes the assessment ambiguous. Even a directly observed binding is evidence of a potential conflict. Socket reuse, address configuration, and OS port exclusions are outside the observation. [Windows dual-stack sockets](https://learn.microsoft.com/en-us/windows/win32/winsock/dual-stack-sockets) · [Windows socket reuse](https://learn.microsoft.com/en-us/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse) · [Linux IPv6 sockets](https://man7.org/linux/man-pages/man7/ipv6.7.html)

| Exit | Overall result |
| --- | --- |
| 0 | `no_matching_binding` for every request with available coverage. |
| 1 | At least one `observed_binding`. A single binding can qualify even when its owner is unresolved. |
| 2 | Invalid arguments or `operational_failure` while reading the socket table. |
| 3 | `ambiguous_conflict`, `insufficient_visibility`, or `unsupported_assessment` without a decisive observed binding. |

Mixed results use precedence **2, then 1, then 3, then 0**. Within code 3, ambiguity takes precedence over unsupported assessment and insufficient visibility. The result still includes each individual port. Linux observations are partial. A positive binding can still return 1. Absence on a partial view returns 3. The macOS system-wide collector normally denies access for unprivileged accounts.

### Check JSON v1

Valid `--json` requests write one JSON document to stdout, including operational failures. Invalid arguments write usage errors to stderr. Collection failures also emit a short stderr diagnostic.

| Field | Meaning |
| --- | --- |
| `schema_version`, `status`, `exit_code` | Version 1 and the overall status and code above. |
| `protocol`, `requested_address` | `tcp` or `udp` and the supplied numeric address, or null. |
| `coverage`, `limitations` | Lowercase collector status and notes, plus passive assessment limits. |
| `local_identifiers_included` | Whether `--include-local-identifiers` was supplied. |
| `assessments` | Ordered per-port objects with `port`, `status`, nullable `reason`, and sorted `bindings`. |
| Binding fields | `relation` (`observed` or `possible`), `scope`, `owner_status`, nullable `service_hint`, and nullable `address`, `pid`, and `process_name`. |

Bind addresses, PIDs, and verified process names are null by default. The opt-in flag includes those fields when known. Executable paths and usernames are excluded in either mode. Use [report schema v1](report-schema.md) for the separate report commands.

## Guided conflict resolution

`free` defaults to TCP and resolves a whole protocol and port. Choose **Inspect**, **Candidate ports**, or **Preview termination** in a terminal. Enter cancels. If several verified owners match, select a specific PID before preview or pass `--pid`. Read-only inspection can show unresolved owners. An eligible action previews the process’s entire visible footprint, pins its identity, and asks for `yes` once. Redirected execution and `--dry-run` remain preview-only. Management uses the existing [platform and protection checks](management.md#protection-and-os-behavior).

`free --suggest` takes one fresh passive snapshot. It returns up to three candidates by default and accepts `--count 1–10`. An inclusive `--range START-END` can contain at most 1,024 ports in 1024–65535. The default range covers 100 ports starting just above the requested port, shifting down near 65535. The requested port and all observed or possible overlaps are excluded. Candidates can come from a partial view, which is identified in the output. A denied or unsupported view supplies none. OS exclusions can still prevent a bind, and another process can acquire the port.

`free` exits 0 after a complete preview, cancellation, successful observed release, an absent conflict on an available view, or a candidate result. Exit 1 covers refusals, incomplete verification, or no candidates. Invalid arguments return 2. Interruption returns 130.

## Project context

`projects` reads working directories of verified process instances and checks recognized markers in each directory and up to four ancestors. Repository markers, the home directory, common application-data roots and filesystem roots bound the walk. A repository-only ancestor provides context when no closer manifest is known. A package workspace declaration can corroborate a nested package. Competing roots without that relationship remain ambiguous. Known Docker, virtualization, browser and system identities are excluded from project inference. A command checks up to 128 marker directories and 256 verified process identities.

`--path PATH` confines the search to a verified local directory. Processes with inaccessible metadata remain unknown. `--process NAME` matches a case-insensitive substring in verified process names. `--port PORT` matches the observed port across protocols. `--sort memory` displays higher known associated RSS first, counted once per verified process instance. `--show-paths` explicitly includes inferred roots in terminal output. `inspect PORT --project --show-paths` uses the same rules. A working directory can differ from the application being served.

`projects --json` schema v1 emits coverage and groups with an `attributed` flag, counts, observed port/protocol pairs, scopes, known RSS, and association evidence. Associations include the evidence method, marker names, verified-identity flag, uptime, and matching endpoint count. Names, PIDs, creation times, and filesystem paths are excluded.

Full terminal project output and `inspect PORT --project` report the role separately from its confidence. Roles cover development applications, development infrastructure, databases and caches, shared infrastructure, system services, ordinary applications and unknown processes. Confidence is confirmed, inferred, ambiguous or unknown. Confirmed refers to consistent recognized executable and process identity evidence. It leaves binary provenance and service intent outside the claim. Declared framework hints come from allowlisted manifest fields in ordinary local files up to 64 KiB each. PortSweep never executes project code and never reads process command lines or process environments for classification. [Management authority](management.md)

## Docker context

`docker` lists active containers and published ports. `--port` selects a published host port. `--project` matches a Compose project label case-insensitively and exactly. Plain exposed ports are excluded. Host-network containers can report no published mapping. Stopped containers are outside this active listing.

A matching address, family, protocol, and port is reported as an exact visible bind. That comparison cannot establish container ownership or external reachability. Missing binds can reflect namespace, address-family, timing, or collector limitations.

`inspect PORT --docker`, `check PORT ... --docker`, and `free PORT --docker` add the same independent mapping data. Check statuses and exit codes still describe host socket assessments. `free PORT --docker --suggest` also excludes reported published ports for the selected protocol. When Docker is unavailable it reports the limitation and bases candidates on host observations.

`docker --json` schema v1 returns Docker status, socket coverage, and records with container state, a host-network flag, and host and target ports, protocol, binding scope, and exact-bind status. Container names, IDs, images, labels, and bind addresses are excluded. `check --docker --json` embeds this redacted structure under `docker`.

## Network state comparison

`snapshot save` collects visible IPv4 and IPv6 TCP listeners and UDP bindings. Names are case-sensitive, 1–48 ASCII characters, and start with a letter or digit. Use letters, digits, underscores, or hyphens. Duplicate names require a different name or explicit deletion first. Read-only operations leave the database untouched. `snapshot delete` previews one named capture and requires an interactive `yes` or the exact `--yes` flag. `--dry-run` shows the preview only.

`diff BASELINE` collects current observations once. `diff BASELINE TARGET` compares two saved captures offline. The first name always identifies the baseline. Both modes suppress unchanged exact bindings and count them in the summary. Some unchanged bindings have unresolved owners. `--compact` keeps one line per change and shows the coverage summary. [Local snapshot lifecycle](storage.md)

| Classification | Evidence |
| --- | --- |
| `newly_observed` | The exact binding key appears only in the target. The wildcard flag applies when the new binding is wildcard. |
| `not_observed_in_target` | The baseline key was outside the target observations. With incomplete visibility or an uncertain context, the evidence is `limited_socket_visibility`. |
| `process_instance_changed` | The exact key has a different single verified process instance on the same boot and in a comparable identity context. This can describe process replacement. |
| `verified_ownership_changed` | The complete verified owner sets of a shared exact key differ. |
| `binding_address_changed` | A single verified instance has exactly one observed binding for this port and protocol before and after, and coverage for that port permits correlation. Scope, family, and wildcard flags add detail to that record. |
| `ownership_became_unavailable`, `ownership_became_available` | The exact key remains visible and complete owner verification changed. |
| `ownership_indeterminate` | The evidence cannot compare the available owner sets. |

Different platforms, collection scopes, or known Linux network namespaces on the same boot are incompatible. Missing boot, privilege, or namespace evidence can limit comparisons. Incomplete visibility always qualifies missing bindings. A localized missing address zone on a different port can still permit a verified binding transition. A wildcard binding can broaden local acceptance. Firewall, routing, and socket options affect reachability.

| Exit code | Snapshot and diff behavior |
| ---: | --- |
| `0` | Successful operation, including an ordinary comparison with changes or a cancelled interactive deletion. |
| `1` | Collection or storage failed, duplicate name, or deletion lacked explicit authorization. |
| `2` | Invalid argument or name. |
| `3` | A named snapshot was not found. |
| `4` | The comparison or saved schema is incompatible. |
| `5` | The comparison completed with limited socket visibility or an inconclusive owner change. Output can still contain useful observations. |
| `130` | Interrupted. |

[Snapshot and diff JSON v1](report-schema.md#snapshot-and-diff-json-v1) · [Developer examples](../examples/network-changes.md)

Docker uses an approved local CLI. `DOCKER_CONTEXT` selects a named context; otherwise `DOCKER_HOST` takes priority over configured context. The combination of explicit `default` context and `DOCKER_HOST` is refused as ambiguous. The integration supports approved Windows Docker pipes and verified local Linux Unix sockets. TCP, SSH, HTTP, HTTPS, remote named pipes, and unverifiable endpoints are refused. [Docker CLI configuration](https://docs.docker.com/reference/cli/docker/#environment-variables) · [Container listing fields](https://docs.docker.com/reference/cli/docker/container/ls/#format-the-output---format)
