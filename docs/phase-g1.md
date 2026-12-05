# Phase G.1 dashboard refinement

Review baseline `42f6887c921a5a19141b9ba0c0c9d48f57530af2`. The owner opened the dashboard on Windows and reported crowding from repeated unresolved observations, an oversized search field, empty selection details and a misleading management label on `vmms.exe`. The development version remains `0.2.0.dev0`.

## Layout and keyboard behavior

- The header shows the application and version with a restrained teal accent. The selection has a muted background and bold, legible text in both color modes. Search takes one row, has a visible focus state, and retains its text during refresh. Global management shortcuts stay inactive while typing.
- Processes default to known RSS descending, with deterministic ties and unknown values last. All prior orderings remain available. Protected rows stay visible. A single binding shows port and protocol. Multiple bindings show distinct port count and total bindings. Wider layouts add scope and individual TCP/UDP counts.
- The **Unresolved** row shows the exact number of matching observations. The full inventory count remains in the header. `u` or Enter on the section toggles it. Port or PID searches and relevant filters reveal matching observations individually. Each observation retains its protocol, address, port and reported PID. Verified process counts and authorized actions use the original ownership evidence.
- The selected row shows its name, PID, known RSS, binding count, protocol split, scope and management status from the cached inventory. No collection or enrichment is scheduled by row movement. Enter opens expanded details. The summary moves below the table below 110 columns. On the narrowest reviewed screen, long names may end in an ellipsis. Full details remain available through Enter.
- Management labels are **Protected**, **Unverified**, **Unsupported**, and **Requires review**. `k` still asks the shared engine to build a fresh preview. It does not authorize execution. The existing explicit confirmation, identity pinning, ownership revalidation, protection and outcome verification remain in place. The grouping row and unresolved observations cannot request a termination preview.

The first capture pass uncovered a delayed resize paint and cached selection-summary height. The changes now recalculate columns after the terminal's layout refresh and invalidate content dimensions when the summary changes. Screen teardown checks keep scheduled paints from updating widgets after removal. [Dashboard controls](dashboard.md) · [Management safety](management.md)

## Virtualization protection audit

The read-only Windows Service Control Manager inventory confirmed that `vmms` runs Hyper-V Virtual Machine Management from the Windows system directory. It also showed `vmcompute` (Host Compute Service), HNS hosted by `svchost.exe`, `WSLService`, and Docker Desktop's registered helper. The prior dashboard displayed **Preview** for `vmms.exe` because that column used a preliminary metadata check. The authoritative native path already rejects executables in the verified Windows system directory, active service owners, service logon tokens, and targets outside the caller's interactive session. No previously bypassable `vmms.exe` termination path was reproduced. [Microsoft Hyper-V management documentation](https://learn.microsoft.com/en-us/windows/win32/hyperv_v2/msvm-virtualsystemmanagementservicesettingdata) · [Host Compute Service](https://learn.microsoft.com/en-us/virtualization/windowscontainers/troubleshooting) · [Microsoft WSL components](https://learn.microsoft.com/en-us/windows/wsl/opensource) · [Docker Desktop privileged helper](https://docs.docker.com/desktop/setup/install/windows-permission-requirements)

The shared protection check now recognizes Hyper-V management, worker and compute executable basenames, WSL service and host helpers, and `com.docker.service` before opening a process handle. The conservative deny rules also recognize known process names. Synthetic regressions exercise mismatched display names and protected executable paths, and the existing native API fixtures verify executable-location and service-metadata denial independently. No real virtualization services were opened for termination or signaled.

## Performance

Measured paired headless runs on Windows using Python 3.12.3 and Textual 8.2.8. Each build ran twice at 100, 1,000 and 5,000 synthetic observations with 10% unresolved. Each run measured 36 selection updates, 36 search paints and 36 sort paints. The first inventory was collected exactly once in each run. Row movement did not trigger project or Docker enrichment or start a worker. These are UI update timings in milliseconds, excluding terminal transport and keyboard pacing.

| 5,000 observations | Phase F median range | Phase G.1 median range | Phase G.1 P95 range |
| --- | ---: | ---: | ---: |
| Cached selection details | 0.28–0.30 | 0.31–2.61 | 0.87–4.90 |
| Search paint | 15.53–16.43 | 8.30–8.50 | 19.71–51.19 |
| Sort paint | 37.01–41.98 | 31.07–31.17 | 65.36–81.83 |

Cached selection work increased in some runs and stayed below a 4.1 ms median at every tested size. The largest selection P95 was 21.34 ms at 1,000 observations. Search and sorting results apply to this fixture and include fewer rendered unresolved rows in the default view. Host activity varied across runs.

## Regression validation

The unchanged Phase F archive reproduced a Docker fixture timing out while trying to exercise output limits. The output-cap cases now allow Python startup time separately from the deliberately short timeout case. Windows live CLI fixtures also allow additional subprocess startup time after timed recording cases hit the previous outer deadline. These changes preserve the expected outcome assertions and the application deadlines.

- Windows 11, Python 3.12.3. **426 passed, 4 skipped** in 209.67 seconds. The skips cover a Linux Unix socket, Windows symlink creation unavailable in the session, Linux mount checks, and POSIX modes. The native management tests used disposable children.
- Non-root Debian Python 3.12.16 in Docker Desktop on WSL2, kernel `5.15.167.4-microsoft-standard-WSL2`. **413 passed, 17 Windows-specific skips**. The source was mounted read-only and the container had no network or added privileges. Native Linux and hosted macOS remain separate checks.
- Ruff lint and format and Git whitespace checks passed. Package metadata and mandatory runtime dependencies are unchanged.

## Owner acceptance checklist

1. In standalone Windows Terminal, open a standard-user PowerShell profile and the development checkout with the `tui` extra installed. Run `python examples/dashboard_demo.py`. The demo uses synthetic records and disables process actions.
2. Resize through 80 × 24, 100 × 30, 120 × 40 and 160 × 50. Confirm that search stays one line, selection stays legible, the compact detail summary sits below the narrow table, and the wide columns fit. Run `python examples/dashboard_demo.py --no-color` to check monochrome.
3. Confirm that all 11 unresolved observations start collapsed. Press `u`, select an observation, and press Enter for its exact binding. Search for `pid:4` or `port:41000` and check that matching observations appear. Change order with `s`, refresh with `r`, and confirm the relevant selection remains stable while its identity is still observed.
4. Select the synthetic `node` row, open `k` and cancel with Escape. Check that `vmms.exe` displays **Protected**. Clear search if needed, press Ctrl+C, and verify that the prompt, cursor and scrollback return.

The capture evidence uses the real Textual application and identical synthetic records before and after inside native Windows ConPTY with `TERM=xterm-256color`. All four dimensions were reviewed. Color and monochrome runs validated expansion, inspection, impact and alternate-screen restoration after Ctrl+C. Live resizing exercised both the side panel and the compact summary. Long process names can be shortened and the full refresh status can wrap at 80 × 24. Standalone Windows Terminal application acceptance remains pending the owner's check. No hosted workflow ran during Phase G.1.

**GO for owner-authorized hosted CI.** Public release still requires the owner acceptance above and successful hosted checks against the agreed development commit. Implementation commits are `82cbb70` (virtualization safeguards), `afbea24` (dashboard refinement), and `f015a03` (test fixture timing). The stable branch and `v0.1.0` release tag retain their existing commits.
