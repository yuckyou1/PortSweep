# Interactive dashboard

Install the optional dashboard in the same environment as PortSweep. PyPI v0.2.0 uses the earlier dashboard. The views and shortcuts on this page describe the `0.3.0rc2` candidate.

```console
python -m pip install ".[tui]"
portsweep top
portsweep top --refresh 3
portsweep top --no-color
```

For the published version, install `portsweep[tui]` through pip or run `pipx install --force "portsweep[tui]"` to reinstall a pipx installation with the extra. A locally built wheel accepts `[tui]` at the end of its quoted path. The extra uses Textual `>=8.2.8,<9`. Core commands work without it.

Use interactive input and output. For redirected execution use a CLI equivalent such as `scan`, `system --json`, `docker audit --json`, or `diagnose --json`. The default Network refresh interval is four seconds and accepts whole seconds from 2 through 120. Use `--no-color` or `NO_COLOR` for a monochrome display. Narrow terminals use two navigation rows, and wider terminals move details alongside the table. The one-line footer includes common keys and actions for the active view. Press `?` for the complete list. Labels, underline, and reverse focus communicate state with or without color.

## Dashboard gallery

These RC1 screens show the dashboard rendering synthetic local resources. [Overview](../assets/branding/v030/overview.png) · [Network inspection](../assets/branding/v030/network-inspection.png) · [Processes](../assets/branding/v030/processes.png) · [Projects](../assets/branding/v030/projects.png) · [Docker lifecycle](../assets/branding/v030/docker.png) · [Storage](../assets/branding/v030/storage.png) · [Diagnostics](../assets/branding/v030/diagnostics.png) · [Compact terminal](../assets/branding/v030/compact.png) · [Monochrome](../assets/branding/v030/monochrome.png) · [Walkthrough](../assets/branding/v030/walkthrough.gif)

## Navigate and collect

| Key | View | View-specific actions |
| --- | --- | --- |
| `0` | Overview | Host CPU, physical memory and local filesystem utilization appear above diagnostics, socket coverage and Docker lifecycle. The bars use the displayed readings and label threshold warnings. CPU and memory trends use up to 24 collected observations on a fixed 0–100% scale and appear after two samples. |
| `1` | Network | `g` switches between process groups and individual bindings. `f` opens protocol, scope, and developer filters. `u` expands unresolved bindings. `a` opens passive port context and `k` requests management impact. |
| `2` | Projects | Inspect inferred project context and verified endpoint owners. Use `m` for a bounded project process/resource sample. Host metrics remain separate from Docker. |
| `3` | Docker | `g` cycles lifecycle, Compose, and legacy mappings. `m` samples one selected running container after checking its instance. `x` cancels pending lifecycle or stats work. |
| `4` | History / Changes | `g` switches between existing recorded endpoint observations and snapshots. `b` marks a baseline, `c` compares it to a new capture, `t` compares to a saved snapshot, `n` starts an explicit save, and `l` returns to the list. |
| `5` | Storage | Shows local capacity and availability. `d` requests Docker-reported storage by category, including reported reclaimable bytes. `m` requests the optional Windows default WSL virtual disk observation. `x` cancels these requests. |
| `6` | Processes | `g` cycles application, verified tree, project, and individual process groupings. `m` toggles a bounded private-memory sample. `x` cancels process work. Includes processes without sockets. |
| `7` | Diagnostics | `r` runs quick diagnostics, `d` starts deep diagnostics, and `x` cancels collection. `f` toggles warnings and `g` cycles categories. Enter inspects evidence, rule ID, confidence, coverage, and the suggested read-only follow-up. |

| Key | Shared action |
| --- | --- |
| `↑`, `↓`, Page Up, Page Down, Enter | Navigate the list and open the current detail or activate a focused control. |
| `[`, `]` | Move through pages of up to 100 rows. |
| `/`, Enter, Escape | Focus search, return to the table, or cancel search and dismiss details. Search is per view. Network accepts a process name, `pid:1234`, `port:3000`, or a bare port. |
| `s` | Choose a Network sort or toggle the contextual sort on resource views. |
| `r`, `p` | Refresh the active view and pause or resume scheduled refresh. Pause leaves in-flight work and explicit requests enabled. |
| Tab / Shift+Tab, `?`, `q` or Ctrl+C | Move focus, see contextual keys, and exit. |

Verified socket owners group by PID and creation time. Inspect a group to see visible affected bindings, including those hidden by current filters. Unresolved rows retain their own address, scope, protocol, port and reported PID. Binding scope describes the local address. Passive port context is subject to visibility, socket behavior, routing and firewall policy, and candidate ports remain unreserved.

Typical host RSS or Windows working set can include shared pages. The Processes view shows measurement coverage and uses one logical CPU as 100% for individual/group CPU. Docker memory and host process memory can overlap and are reported independently. Docker health, restart counts, preview overlap and allocations may have incomplete coverage. Reported reclaimable bytes are daemon estimates. The dashboard observes VHD file length and Windows-reported allocation separately and does not recommend removing volumes.

Each source displays its observation age and state. Failed refreshes can leave the previous observation visible with a stale marker. `—` represents an unavailable metric. The History view reads up to 500 existing endpoint observations from the last 24 hours. Named snapshots can be created explicitly using the existing SQLite store. Host samples, Docker statistics and diagnostic results stay in memory. [Phase E scheduling, design and validation](v030/PHASE_E.md) · [Snapshot coverage and comparisons](cli.md#network-state-comparison)

## Preview a process action

Open Network, select a verified owner and press `k`. The dashboard collects fresh ownership evidence and applies the existing platform and protection checks. The impact identifies the exact instance and visible endpoints. The confirmation expires after 35 seconds. Escape cancels a pending or open preview. Starting a search cancels a pending preview. F5 closes the preview and refreshes ownership.

To authorize the displayed action, type `yes`, move focus to **Terminate**, and activate it. The engine reacquires the pinned instance and revalidates identity and endpoint ownership before signaling. The outcome reports process exit separately from observed endpoints. Windows termination can discard unsaved work. Linux uses the guarded SIGTERM path where supported. Other views, unresolved owners and diagnostic findings offer read-only investigation. [Management safety model](management.md)

## Try the synthetic demo

Run `python examples/dashboard_demo.py --capture-dir reports/dashboard-demo` from a checkout with the optional extra installed. Use F12 to export the rendered frame. Add `--no-color` to review monochrome. The demo provides fixed synthetic data and disables actual process termination. Keep private workstation data out of shared captures. [Owner UAT instructions](v030/PHASE_E.md#owner-acceptance)
