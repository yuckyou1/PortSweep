# v0.2.0 Phase A · Inventory

Phase A starts from the released v0.1.0 behavior on local branch `develop/v0.2.0`. The development package is `0.2.0.dev0`. The synchronized `main` baseline was `9d197db`. GitHub returned zero issues and zero discussions when checked. The workflow priorities came from reproducible developer scenarios in the brief.

## Implementation

The collector takes one passive local inventory. The selection model applies filters to that inventory, and presentation uses verified process instances for grouping and RSS accounting. Unresolved endpoints remain separate, including when their numeric PIDs match. Endpoint mode remains the default. Process groups limit the binding and port previews and offer a fresh PID-filtered scan for expansion.

Development hints require verified runtime evidence and a conventional TCP bind. They are useful for triage and carry no assumption of project ownership, runtime environment, or management eligibility. See the [scan reference](cli.md#scan-inventory) for filter semantics and limits.

## Security review

- The scan path reads the existing OS socket and process tables. It adds no socket probes, command-line or environment reads, persistence, or dependencies.
- Process names and addresses pass through terminal escaping. Service classification uses known labels, and grouping never grants management authority.
- Coverage, unresolved owners, and matched counts remain visible in compact output. RSS counts verified process instances once and can include shared pages.
- No high-severity issue was identified in the Phase A changes. Report redaction, pinned process authorization, storage schemas, and OS management restrictions retain their existing behavior.

## Validation

| Check | Result |
| --- | --- |
| Stable Windows baseline | 230 passed, 1 skipped for POSIX file modes |
| Phase A Windows regression | 246 passed, 1 skipped for POSIX file modes |
| Phase A Linux container regression | 237 passed, 10 Windows-specific skips |
| Package | Wheel and source distribution built from implementation commit `f1a53b3`, strict Twine passed |
| Installed CLI | Clean Windows wheel smoke passed. The offline Linux wheel passed dependency checks, both entry points, and the regression suite. |

The Linux run used the existing Docker Desktop WSL2 kernel `5.15.167.4-microsoft-standard-WSL2`, a cached Python 3.12.16 image, UID 1000, and no external network. Native Linux and macOS were outside this Phase A test run. The existing platform restrictions are documented in the [platform matrix](platforms.md). Ruff lint and formatting checks passed. The stable tag and the approved v0.1.0 wheel and source hashes were verified unchanged.

## Measurements

Windows 11 build 26300, Python 3.12.3, psutil 7.2.2, 16 logical CPUs, standard user. The stable and development runs each started with 152 observed endpoints. CLI and collector times are medians of nine trials. CLI subprocess output went to a null sink. The watch test used the default two-second interval for eight seconds, with recording disabled. Sampled CPU and peak RSS include the Windows launcher and Python child.

| Live workload | v0.1.0 | Phase A |
| --- | ---: | ---: |
| Fresh module CLI `--version` | 775 ms | 1,003 ms |
| Default scan including startup | 1,801 ms | 1,842 ms |
| Grouped compact scan including startup | — | 1,593 ms |
| Raw socket table enumeration | 2.6 ms | 2.8 ms |
| Full collector with detailed metadata | 328 ms | 373 ms |
| Collector using name and RSS metadata | 322 ms | 312 ms |
| Watch CPU, percent of one logical core | 23.8% | 22.4% |
| Watch peak sampled RSS | 33.18 MiB | 33.53 MiB |
| Watch usable / failed / skipped | 4 / 0 / 0 | 4 / 0 / 0 |

Synthetic inventories used 20 endpoints per verified process and a 100-column in-memory Rich console. Rendering times are medians of three trials. Selection, port ordering, and grouping times are medians of 15 trials matching 75% of the fixture.

| Endpoints | v0.1.0 endpoint render | Phase A endpoint render | Phase A compact group render | Phase A select, order, group | Phase A endpoint → group lines |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 71 ms | 79 ms | 7.4 ms | 0.09 ms | 111 → 36 |
| 500 | 360 ms | 375 ms | 30 ms | 0.69 ms | 511 → 136 |
| 1,000 | 720 ms | 874 ms | 77 ms | 1.06 ms | 1,011 → 261 |
| 5,000 | 4,111 ms | 3,843 ms | 275 ms | 6.96 ms | 5,011 → 1,261 |

Detailed process metadata dominates raw socket enumeration on this host. At high endpoint counts, output rendering dominates selection and grouping. Grouped compact output cuts the synthetic 5,000-endpoint display by about 75% in lines and about 93% in render time compared with Phase A endpoint mode. These numbers describe the specified repeat-owner workload.

The sequential startup run showed a higher development median. Eight alternating stable and development pairs measured medians of 986 ms and 929 ms respectively, with ranges of 825–1,364 ms and 660–1,364 ms. A single development import trace attributed 9.5 ms cumulative to `inventory_view`. The overlapping ranges and reversed ordering do not establish a sustained startup regression or improvement. The two-second watch default remains appropriate for this short workload.

## Next phase

**GO for Phase B development.** Implement a passive `check` command with explicit coverage and conflict exit states. Build `free` on the existing management authorization path and use a separate preview and fresh verification for any action. Project and container attribution, snapshots, and the dashboard stay in their later phases.
