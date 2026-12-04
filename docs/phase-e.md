# v0.2.0 Phase E · Interactive workstation dashboard

Phase E adds `portsweep top [--refresh SECONDS] [--no-color]` to the development branch. The package stays at `0.2.0.dev0`. The stable `main` and `v0.1.0` refs and the published v0.1.0 hashes match the approved baseline.

## Architecture decision

A Rich Live prototype drew a table in 0.15 ms on the local Windows host. Focus, keyboard routing, modal isolation, and interaction automation would require application code around that renderer. A Textual prototype handled row navigation, modal text input, resizing, and clean teardown in one Pilot test, in 324 ms including Pilot scheduling and all those operations. These are different workloads. In the prototype process, RSS was 29.4 MiB before Textual and 40.7 MiB after the interaction. Textual provides the native terminal driver, widget focus, scrollable panels, tables, and interaction test framework. [Rich Live](https://rich.readthedocs.io/en/latest/live.html) · [Textual App API](https://textual.textualize.io/api/app/)

The extra requires `textual>=8.2.8,<9`. The ordinary CLI retains only `psutil` and `rich` as mandatory runtime requirements. Both the library import and terminal driver startup remain behind `top`. Core and dashboard installation are independently exercised. [Installation and keyboard guide](dashboard.md)

## Workflows and refresh

Processes show verified-instance grouping, bounded port previews, process search, sort, scope and protocol filtering, known RSS, and ownership limits. Enter expands bindings. `a` uses the Phase B passive assessment and candidate engine. Projects use bounded working-directory marker attribution. Docker uses one approved local context query at a time, with an eight-second minimum request interval. Compose entries can appear without a published host mapping. Exact host-bind matches remain separate evidence. Changes reads named snapshot summaries and compares a selected baseline with freshly observed or saved state. `n` requires explicit creation using SQLite.

The application holds the last usable inventory. One ordinary worker collects at a time. Manual refreshes coalesce into one pending request, automatic ticks skip busy periods, and stale data visibly survives failed reads. Project, Docker, snapshot loading, and comparison each run in bounded background operations. View generations discard obsolete results. Opening a view or pressing `r` requests enrichment. The table mounts at most 100 rows at once and patches unchanged identity keys in place. The selected owner follows a verified PID and creation time. Unresolved rows carry no management authority. [Architecture](architecture.md#commands)

## Management and security review

The dashboard checks the selected instance against fresh management evidence. It briefly opens the existing backend pin to check eligibility, then releases it while confirmation is pending. The challenge expires after 35 seconds. Exact `yes` text plus activating **Terminate** grants one action. A new pin and complete footprint recheck precede the signal. A completed refresh invalidates stale ownership, and F5 closes the preview and refreshes. The final guard checks cancellation and expiry immediately before the native action. The UI presents the engine's process and binding outcomes independently. [Existing management engine and dashboard controls](management.md#dashboard-preview-and-authorization)

The security review identified Textual's optional environment-driven developer hooks. PortSweep selects a native terminal driver, disables developer features, preset key input, automatic screenshots, and automatic log files, and tests those settings with synthetic inputs. Terminal strings use literal rendering and visible escaping. Project roots remain outside the dashboard display. Snapshot creation is the only dashboard workflow that persists inventory. Existing remote Docker context rejection and independent infrastructure protection remain active. A running OS query can finish after the dashboard begins closing. It cannot deliver late UI results or authorize a process action. [Security policy](../SECURITY.md)

## Visual review

| Before | After | Why |
| --- | --- | --- |
| Three-line navigation buttons | One-line tabs with an underlined active view | Frees rows for inventory and identifies the active view in monochrome. |
| RSS absent from the 120-column process table | Known RSS at 120 columns and uptime at 134 | Keeps useful resource information visible while prioritizing port and action columns at 80 columns. |
| Truncated wildcard text and generic change evidence | Short labels across the table and concrete evidence | Preserves visible change meaning and leaves complete evidence in inspection. |
| Tab trapped in the impact challenge | Inherited Tab and Shift+Tab traversal enabled in dialogs | Makes Cancel and Terminate reachable from the keyboard while Enter in the challenge remains harmless. |

The real Linux PTY rendered seven frames from the synthetic dashboard, including Processes, details, impact, Projects, Docker, Changes, and help. The keyboard recording verifies alternate-screen entry and restoration. It contains synthetic names, ports, and evidence. Captured images and the recording are kept in the local Phase E reports directory. The [reproducible demo](../examples/dashboard_demo.py) disables process actions and uses the actual dashboard renderer.

## Validation and packaging

| Check | Result |
| --- | --- |
| Windows baseline | 387 passed, four skipped before Phase E. |
| Windows 11 standard user, Python 3.12.3 | 408 passed, four skipped. Three skips require Linux or POSIX. The existing Windows project symlink fixture was unavailable under this account. |
| Non-root Linux on WSL2 Docker | 395 passed, 17 Windows-only skips. Python 3.12.16, kernel `5.15.167.4-microsoft-standard-WSL2`. The full regression used the installed optional wheel offline. |
| Dashboard interactions | Headless Textual Pilot covered keyboard and mouse selection, resizing at 80×24 through 210×60, input isolation, scope and protocol controls, stable selection, stale refresh, snapshot operations, protection checks, keyboard confirmation, and teardown. |
| Live Windows workflows | Disposable loopback listeners verified port lookup and stable selection, two distinct project roots, refreshed change evidence, cancelled and authorized termination, and stale-target rejection. The approved Docker Desktop daemon returned 56 published mappings with 56 exact host-bind observations in one capture. |
| Installed package | Fresh offline Windows core and optional-wheel installations passed. Core startup and missing-extra behavior worked without Textual. The optional wheel verified redirected-terminal refusal and headless startup. Linux verified both install modes and tested the installed optional wheel. |
| Artifacts | Built both archives from `d4695d70d486830df1d8a7f9b50a91470c348f95`. Strict Twine and archive inspection passed. The review covered 40 wheel entries and 107 source distribution entries. Captures, local profiles, SQLite files, and known secret or private-path patterns were absent. |

The development wheel SHA-256 is `ce41877351dfe6cccbb5e67995ebf60e77b920ca2e2ea3d50ef77a792b4167f2`. The normalized source distribution SHA-256 is `1d77b78a4a5cd5cc43580517bacedbe24da401877c662afe9ed118f0884880c5`.

PyPI version metadata reported zero known advisories for the audited dependency tree. The exact versions were Textual 8.2.8, linkify-it-py 2.2.0, markdown-it-py 4.3.0, mdit-py-plugins 0.7.0, mdurl 0.1.2, platformdirs 4.14.9, psutil 7.2.2, Pygments 2.21.0, Rich 15.0.0, and typing-extensions 4.16.0. The result reflects the advisory data available during Phase E. Both clean installs passed `pip check`. [Textual package metadata](https://pypi.org/project/textual/8.2.8/)

The Windows process-action workflows used headless Textual with real local processes. An independent native Windows ConPTY run exercised keyboard search, inspection, impact preview, monochrome rendering, and alternate-screen restoration with synthetic data. The 18-second recording and seven captured frames used the Linux terminal driver through a PTY on WSL2 Docker. Native Linux, macOS, and the standalone Windows Terminal application were outside the validated environments. The new hosted optional job has yet to run. [Platform support](platforms.md)

## Performance

Windows 11, Python 3.12.3, standard user. Core timings are medians of seven alternating fresh `python -I -m portsweep --version` launches from separate clean wheel environments. Fresh dashboard import times are medians of five separately launched Python processes. The live dashboard timings are headless Textual lifecycle measurements after imports. CPU samples measure one logical core's capacity and include the headless worker and repaint overhead.

| Operation | Result |
| --- | ---: |
| Core fresh startup with core-only wheel | 678 ms |
| Core fresh startup with TUI extra installed | 809 ms |
| Fresh dashboard module import | 711 ms |
| Live dashboard mount / first usable inventory | 583 / 623 ms |
| Ordinary socket and process collection, median | 264 ms |
| Resident memory after first live inventory | 44.8 MiB |
| Paused CPU / automatic refresh CPU | 5.9% over 5 s / 6.9% over 10 s |
| Project attribution, median | 143 ms |
| Approved Docker context and host comparison, median | 1,888 ms |
| Saved-to-saved / saved-to-current comparison, medians | 7.8 / 13.1 ms |
| Live headless shutdown after completed work | 6.4 ms |

The baseline prototype started the core CLI in 1,180 ms with a different launch setup. Its passive collector averaged 374 ms elapsed and 355 ms CPU over seven trials. The final live sample contained 155 visible bindings and 56 Docker mappings. Docker reported two distinct Compose projects across active containers. The paired core trials verified that importing the CLI leaves Textual unloaded in both environments. Short-run launch differences can also reflect workstation load and caching. The four-second default keeps refresh separate from frame rate. Project and Docker work remain opt-in.

Synthetic inventories use five endpoints per verified process, a 120×40 display, and a 100-row table window. Search and sort are medians of eight model-and-table update trials. First inventory, view switch with a stubbed context source, refresh, shutdown, and included interpreter RSS are single headless samples. Pilot view-switch timing includes keyboard dispatch. RSS grows across successive workloads in the same process.

| Operation | 100 endpoints | 500 endpoints | 1,000 endpoints | 5,000 endpoints |
| --- | ---: | ---: | ---: | ---: |
| First usable inventory, ms | 99.5 | 94.2 | 160.5 | 85.5 |
| Search projection and table update, ms | 1.56 | 6.08 | 10.00 | 7.52 |
| Sort projection and table update, ms | 2.59 | 16.92 | 20.50 | 18.41 |
| Project-view keyboard switch, ms | 118 | 168 | 149 | 144 |
| Synthetic refresh, ms | 2.79 | 20.18 | 13.32 | 28.30 |
| Resident memory, MiB | 50.1 | 52.3 | 54.0 | 56.6 |
| Shutdown, ms | 7.4 | 28.0 | 6.3 | 11.2 |

Measurements preceded the isolated Tab dispatch fix. The data-model, refresh, rendering, and package dependency workloads are unchanged by that fix. The single-sample results characterize this workload and do not establish latency ordering across inventory sizes.

## Phase F scope

**GO for local Phase F stabilization.**

Focus on release-candidate stabilization. Run hosted optional CI, repeat the keyboard and resizing checks in Windows Terminal and on a native Linux workstation, and review remaining macOS capability limits, optional dependency advisories, and the final build. Evaluate improvements to focused interaction and terminal compatibility using actual workstation evidence before release approval.
