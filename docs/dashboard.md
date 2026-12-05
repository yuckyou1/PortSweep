# Interactive dashboard

The dashboard is available on the v0.2.0 development branch. From its checkout, use Python 3.11 or newer inside a virtual environment.

```console
python -m pip install ".[tui]"
portsweep top
portsweep top --refresh 3
portsweep top --no-color
```

The core install is `python -m pip install .`. A locally built development wheel also accepts the extra, for example `python -m pip install "dist/portsweep-0.2.0.dev0-py3-none-any.whl[tui]"`. An installation from the published v0.1.0 release has the stable CLI. The `tui` extra uses Textual `>=8.2.8,<9`.

Run `top` with interactive input and output. For a pipeline or a redirected file, choose `scan`, `check --json`, or another corresponding CLI command. Startup refuses redirected terminals with a plain error. Use `--no-color` or `NO_COLOR` for a monochrome terminal. Four seconds is the default refresh interval. The accepted range is 2–120 whole seconds. Below 110 columns, the selected-item summary moves below the table. Wider terminals make room for RSS and uptime columns.

## Find and inspect a process

Press `/`, enter a process name, `port:3000`, `pid:1234`, or a bare port, and press Enter to return to the table. Move to a row and press Enter again for full details and all its visible endpoints, including those hidden by the active filter. `s` selects sort order and `f` opens protocol, binding scope, and development filters. Grouping and known RSS follow scan's verified-instance rules. Owner details that the OS cannot verify stay unknown.

Press `a` for a passive assessment of the first matching binding on the selected row. Candidate ports use that sample and apply already collected Docker mappings when available. Candidates remain unreserved. Bind scopes describe local addresses. Reachability depends on the firewall, routing, and socket behavior.

## Inspect project or Docker context

`2` requests a bounded project marker lookup against the displayed host inventory. Inspect a project for the runtime processes, ports, and evidence. Project names are inferred. Open `inspect PORT --project --show-paths` in the CLI when you need to see the verified local root. `3` requests the existing approved local Docker context. Each row is a published mapping with separate host-bind evidence. `r` refreshes the current context. Docker requests are spaced at least eight seconds apart. The displayed host sample time identifies the inventory used in each comparison.

## Compare saved state

Press `4`, select a saved snapshot and press `b` to make it the baseline. Press `c` for a fresh inventory, or highlight another snapshot and press `t` for an offline comparison. Enter shows the selected change and its evidence. Use `l` or Escape to return to the snapshot list. `n` opens explicit creation. Type a name and choose **Save snapshot**. The existing `snapshot delete` command owns deletion and authorization. [Coverage rules and result vocabulary](cli.md#network-state-comparison)

## Preview a process action

Select a verified owner and press `k`. The dashboard queries fresh ownership and runs the audited platform and protection checks. If allowed, the impact shows the exact process instance and all visible affected endpoints. The confirmation lasts up to 35 seconds. Escape cancels while the preview is loading or open. Starting a search cancels a pending preview. F5 closes an open preview and refreshes observed ownership. To authorize, type `yes`, then move to **Terminate** and activate it. Enter in the text input leaves the preview open. Windows can terminate immediately and lose unsaved data. Linux uses the guarded SIGTERM path where permitted.

The action worker reacquires the exact pinned instance and verifies owner and endpoint impact before signaling. The outcome reports whether process exit was confirmed and what is still observed. Opening a preview or typing into search has no process-side effects. [Management safety model](management.md)

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| `1` / `2` / `3` / `4` | Processes / Projects / Docker / Changes |
| `↑`, `↓`, Page Up, Page Down | Browse rows within the displayed page |
| `[` / `]` | Previous or next group of 100 rows |
| Enter | Inspect the highlighted row or activate a focused control |
| `/`, `s`, `f`, `a` | Search, sort, filter, or inspect a candidate port in Processes |
| `r` / `p` | Refresh the current view / pause or resume the inventory timer |
| `k` | Open a fresh termination impact preview |
| `b`, `c`, `t` | Set baseline, compare current, compare saved in Changes |
| `n` / `l` | Save a named snapshot / return to the snapshot list |
| Tab / Shift+Tab | Move focus |
| Escape / F5 | Close a dialog / close termination preview and refresh |
| `?`, `q`, Ctrl+C | Help, quit, interrupt |

The [synthetic demonstration](../examples/dashboard_demo.py) runs the same UI with deterministic evidence and process actions disabled. After installing the extra, run `python examples/dashboard_demo.py --capture-dir reports/dashboard-demo`. F12 saves the current terminal frame. Keep private workstation data out of recordings and shared screenshots.
