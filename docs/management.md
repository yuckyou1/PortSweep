# Process management CLI

PortSweep separates process management from its inspection and monitoring commands. `kill` acts on a verified current local owner of a particular port. `cleanup` uses review findings to show candidates and requires an independent selection and authorization.

A grouped or filtered scan is a preview of observed inventory. An observed PID in that view may be unresolved or change between commands. Management collects and verifies its own current identity and affected endpoints before acting.

Development `free` uses the same management plan, pinned handle, protection, confirmation, and outcome path as `kill`. An interactive PID choice is bound to the displayed snapshot; partial Linux management still requires explicit `--pid`. `free` has no unattended authorization or force mode. Read-only address filtering belongs to `check` and `free --suggest`; termination always previews the selected process’s entire visible impact.

## Kill

```text
portsweep kill PORT [--tcp | --udp] [--pid PID] [--timeout SECONDS]
                    [--force] [--dry-run | --yes] [--no-color]
```

Ports must be 1–65535. The default selection includes both protocols. When multiple verified owners match, supply a protocol or an explicit PID. Visible unresolved owners on requested or affected ports block execution. A PID alone cannot select a process. The default timeout is five seconds, with a maximum of 3,600 seconds.

The preview shows the process name, PID, creation time, RSS, uptime, and all visible affected endpoints. It also shows current sampling signals and relevant review findings when available. Another application may depend on an endpoint shown in the preview or on a resource that the socket inventory cannot show.

Synthetic excerpt:

```text
Selected process: demo-dev.exe / PID 18452
Requested: 3000/tcp
Visible affected endpoints:
  TCP 127.0.0.1:3000 / Loopback
  UDP 127.0.0.1:5300 / Loopback
Windows termination is immediate and can lose unsaved data.
Type yes to authorize. Enter cancels [No]:
```

`--dry-run` previews the impact and runs protection checks without sending an action. Interactive authorization requires typing `yes`; Enter is a decline. `--yes` explicitly authorizes the uniquely selected target in non-interactive execution. It cannot bypass protection, ownership, or revalidation.

## Cleanup

```text
portsweep cleanup [--days DAYS] [--non-loopback] [--dry-run] [--no-color]
```

Cleanup accepts the same evidence filters and thresholds as `idle`. It groups current review candidates by verified process instance and totals each process's RSS once. In a terminal, select individual PIDs separated by commas, review the selected targets, then authorize. Enter cancels, and no PID is preselected. A protected target is reported separately and excluded from the final authorization list. Each eligible target is revalidated independently, so a changed target is skipped even if another selected target succeeds. Cleanup has no bulk or unattended mode. Non-interactive and dry-run cleanup stop at the preview.

## Protection and OS behavior

PortSweep blocks its own PID, its ancestors, unresolved targets, and recognized infrastructure such as databases, container managers, and OS service hosts. Known executable basenames cover Hyper-V management and workers, WSL host and service helpers, and Docker Desktop service and backend processes. The name and executable rules supplement Windows system-directory, service registration, session, token, and pinned-identity checks. Missing required evidence blocks the action.

| Platform | Handling |
| --- | --- |
| Windows | PortSweep pins a native process handle. The target must use the same user, a matching nonzero session, and an interactive token. Critical, protected, Windows-directory, service-token and active service-host processes are rejected. Windows invokes `TerminateProcess`, which can lose unsaved data immediately. `--force` has the same behavior. |
| Linux | The guarded backend requires pidfd support, matching non-root real/effective/saved user IDs, matching PID, user, network and mount namespaces, and a verified unmanaged user cgroup scope. It rechecks the current executable against the approved image. Partial inventory requires an explicit verified PID. SIGTERM is the default. `--force` uses SIGKILL and a timeout does not trigger escalation. Phase F verified the refusal in Docker on WSL2. Native Linux signal validation remains pending. |
| macOS and other platforms | Actions are blocked when a stable process backend or sufficient ownership metadata is unavailable. |

Protection checks cover visible service state. Windows can omit services the caller cannot query, so PortSweep also checks session, token, native protection, and executable details. These checks cannot establish that any particular application is safe to stop. See [Windows service enumeration](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-enumservicesstatusexw), [Windows termination semantics](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-terminateprocess), and [Linux pidfd signaling](https://docs.python.org/3/library/signal.html#signal.pidfd_send_signal).

## Revalidation and outcomes

Recognized Docker helper names and installation paths preserve shared-system blocking even when the CLI is absent or no Docker information was requested. Docker mappings and inferred projects never grant termination authorization. The existing native process protections and full-footprint checks still apply.

After authorization, PortSweep checks the still-open handle, repeats the socket inventory, and compares the target's identity, requested owners, and affected footprint. It then repeats the process protection checks before sending the action. The handle or pidfd prevents a reused PID after pinning from redirecting the action to another process. Socket enumeration and execution are separate observations. A process can reopen an indistinguishable socket, change state between checks, or be restarted by another program.

After sending the action, PortSweep waits for exit and takes a fresh socket snapshot. It distinguishes observed release, remaining bindings, apparent restarts, insufficient visibility, and timeouts. Port ownership is a point-in-time observation. PortSweep never probes or binds to a released port as part of verification.

Exit codes are 0 for observed release, preview, or explicit cancellation, 1 for refusals or incomplete verification, 2 for invalid arguments, and 130 for interruption. Process management retains no action log and leaves monitoring history intact.
## Dashboard preview and authorization

The Network view in `top` exposes the existing single-process management engine. The impact worker obtains a fresh plan and checks the real pinned backend briefly, then closes that handle before presenting the dialog. Escape cancels a pending or open preview, and starting a search cancels a pending preview. A preview expires after 35 seconds. A completed refresh revalidates ownership and invalidates changed or missing targets. F5 closes the dialog and refreshes the inventory. The UI keeps automatic refresh paused during confirmation and action.

After an exact `yes` and explicit **Terminate** activation, an action worker pins the previewed identity again and runs the same protection, fresh ownership, impact, termination, and outcome checks as the CLI. A final cancellation and expiry check precedes the signal. The dashboard supplies the default non-forced operation. Search, row clicks, Enter in the input, and the `k` key do not authorize a signal. Quit and interrupt wait for an authorized action's outcome. [Dashboard controls](dashboard.md#preview-a-process-action)
