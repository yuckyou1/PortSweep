# v0.2.0 Phase B · Port conflict resolution

Phase B builds on approved Phase A at `1f139f8` on `develop/v0.2.0`. The development package remains `0.2.0.dev0`.

## Developer workflow

`check` assesses up to 256 requested ports with one passive socket enumeration. TCP is the default, and a numeric address can narrow the overlap assessment. JSON v1 redacts observed addresses, names, and PIDs by default. It distinguishes observed binds, ambiguous overlap, insufficient visibility, unsupported assessment, and an observed absence. Exit precedence is operational error (2), observed conflict (1), uncertain (3), and no observed conflict on an available view (0).

`free` uses the existing management snapshot and presents read-only inspection, candidate ports, or a termination preview. Multiple owners require a PID choice, and a read-only result never authorizes a later action. The same pinned confirmation path as `kill` retains the originally reviewed identity and footprint through the action. `free --suggest` uses bounded passive candidates without adding a separate command.

This Windows terminal excerpt comes from the development CLI using a disposable HTTP listener. The PID and port values are aliases.

```text
3000/tcp: Observed binding (potential conflict)
Selected process: python.exe / PID 4204
Visible affected endpoints:
TCP 127.0.0.1:3000 / Loopback
UDP 127.0.0.1:53530 / Loopback
Type yes to authorize. Enter cancels [No]: yes
Termination requested for PID 4204. Verifying outcome.
Original process exited. The requested bindings are no longer observed.
Affected protocol/port pairs no longer observed: 3000/tcp, 53530/udp
```

A real npm `predev` hook refused the occupied port with exit 1 and ran its disposable development script after verified release with exit 0. The examples cover Next.js, Python, multi-service stacks, and shell JSON consumers. [Developer examples](../examples/port-conflicts.md) · [CLI and JSON schema](cli.md#port-preflight)

## Safety and limitations

- Checks and suggestions use the local socket table and no active network probe. A missing observation leaves bind success unproven. Candidate results are unreserved and do not inspect OS port exclusions or socket reuse options.
- TCP assessment covers listeners. A bound non-listening socket or a transient TCP state can still affect a later bind. The Windows test retained a bound non-listening socket while checking its port.
- Direct observed evidence can support a positive result on a partial view. Cross-family wildcard overlap and uncertain IPv6 zones can remain ambiguous.
- Unresolved owners and recognized shared services remain protected. Docker backends receive container-management guidance. Any permitted action still uses the existing complete visible-footprint comparison, pinned handles, fresh verification, protection checks, and post-action snapshot.
- No account or executable metadata appears in default or opted-in check JSON. Opting in includes only observed addresses, PIDs, and verified names in addition to the default fields. No new runtime dependencies, persistent state, or networking are introduced.

## Validation

| Check | Observed result |
| --- | --- |
| Phase A baseline, Windows | 246 passed, one POSIX-only skip |
| Final Phase B, Windows | 310 passed, one POSIX-only skip |
| Final Phase B, Linux container | 299 passed, 12 Windows-only skips |
| Packaging | Exact implementation commit `c9e82c8` built a wheel and a source distribution. Both passed strict Twine and sensitive-content inspection. |
| Installation | Clean Windows wheel smoke passed. Offline Linux installation passed dependency checks, both CLI entry points, and the regression suite. |

The Linux environment was Docker Desktop on WSL2 kernel `5.15.167.4-microsoft-standard-WSL2`, Python 3.12.16, UID 1000, with the network disabled. The Windows run used the standard-user pinned handle backend against disposable children. Native Linux management and macOS were outside this validation. Ruff lint and formatting passed. Official `main`, the annotated v0.1.0 tag, and both approved stable artifact hashes matched their original values.

## Performance

Windows 11 standard-user run on Python 3.12.3, with 163 initially visible endpoints, a disposable HTTP listener, and a held TCP socket that was bound without listening. Each live CLI number is the median of five fresh module invocations with output redirected. The multi-port request checked the HTTP port, the bound but unobserved TCP port, and the HTTP worker’s UDP port as TCP.

| Live CLI workload | Median |
| --- | ---: |
| Fresh `check --help` startup | 1,034 ms |
| One occupied port, text | 1,526 ms |
| Three ports, text | 896 ms |
| Three ports, JSON | 894 ms |
| Candidate suggestions, final implementation | 769 ms |
| Guided dry-run with a pinned disposable owner | 1,697 ms |
| Default scan | 1,972 ms |

The groups ran sequentially on a shared workstation. Their timing differences do not establish that a batch is inherently faster than a single-port check. Batch checks enumerate once and resolve only owners associated with the requested ports. The earlier Phase A scan median was 1,842 ms on a different socket-table sample. These short runs do not establish a sustained scan regression.

The suggestion path originally resolved process names and RSS even though it only compares binds. On one nine-trial recheck, the collector took 284 ms with name and RSS lookups and 4.8 ms without owner lookups. After removing those lookups for suggestions, the fresh suggestion CLI measured 769 ms compared with 1,364 ms in the earlier run. Management actions retain their separate fresh owner verification.

Synthetic data used 20 TCP endpoints per verified process. Index timings include the address-aware index and the requested assessments. Serialization and bounded candidate lookup reuse that index. Times are medians in milliseconds across 21 or 101 iterations.

| Observed endpoints | Index + one port | Index + three ports | Payload and JSON | Candidate lookup |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 2.91 | 2.89 | 0.160 | 0.050 |
| 500 | 6.43 | 4.47 | 0.038 | 0.039 |
| 1,000 | 12.60 | 7.09 | 0.154 | 0.077 |
| 5,000 | 45.59 | 49.07 | 0.053 | 0.095 |

## Phase C scope

**GO for Phase C development.**

Start with opt-in, bounded project attribution from verified working-directory evidence and nearby project markers. Keep private paths out of default exports and prefer an explicit unknown result when evidence is weak. Add optional, read-only Docker mapping for a verified local context. Refuse remote contexts before any daemon query and present published mappings separately from socket ownership. Keep the Phase B management engine authoritative and use only disposable processes or containers in validation.
