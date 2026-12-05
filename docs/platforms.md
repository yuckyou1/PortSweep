# Platform validation

The development branch supports verified local project paths on Windows fixed drives and approved Linux filesystem types. It supports Docker Desktop named pipes on Windows and verified Unix sockets on Linux. [Phase C validation and restrictions](phase-c.md#validation)

| Area | Windows 11 | Linux in Docker Desktop on WSL2 | macOS |
| --- | --- | --- | --- |
| Inventory, watch, history, review, reports | Tested with a standard user and disposable IPv4/IPv6 endpoints. | Tested in a non-root Debian Python container, with no network and private temporary storage. Socket coverage is partial. | No local runtime available. Applicable hosted CI is prepared. |
| Project context | Tested with disposable listeners on a local fixed drive. | Tested with disposable listeners in the container’s local temporary filesystem. | Local path verification unsupported. |
| Docker context | Tested with Docker Desktop’s local Linux Engine named pipe. | Local Unix-socket verification tested in isolation. Native Linux daemon integration unverified. | Local Docker integration unsupported. |
| Named snapshots and diffs | Tested with disposable TCP and passive UDP bindings, native creation timestamps, migration fixtures, and access qualifiers. | Tested with restricted socket visibility and native process start ticks in the non-root container. Missing bindings remain inconclusive. | No runtime tested. Named snapshot commands fail closed because local storage path verification is unavailable. |
| Interactive dashboard | Textual interaction and standard-user process-action tests with disposable targets. Native ConPTY verified resizing, monochrome, and Ctrl+C. The standalone Windows Terminal app still requires an owner check. | Installed-wheel headless tests and a real PTY in non-root Docker on WSL2. Partial visibility and existing management restrictions apply. | Optional dashboard CI is prepared. No local macOS runtime was available. Unsupported management and named snapshot paths retain their existing guards. |
| Management | Live tests use pinned Windows handles on disposable children. Both Windows modes use immediate termination. | Kernel PID descriptors and both signals tested on disposable children. PortSweep itself refused management in the container cgroup. Native Linux user-scope actions remain unverified. | Management blocked. The psutil system-wide socket backend normally denies unprivileged enumeration. |
| Installation | Clean wheel verified outside the source directory. | Offline wheel installation verified inside the container. | Clean-wheel smoke test prepared in CI for either inventory or a permitted denial. |

The Windows reference run used Python 3.12.3. The Linux check used Python 3.12.16 and the WSL2 kernel `5.15.167.4-microsoft-standard-WSL2` under Docker Engine 29.9.3. The Docker result is container validation, not native Linux or an interactive Linux user-scope management sign-off. No Windows features were enabled and no system configuration was changed.

The hosted matrix covers Windows, Ubuntu, and macOS with Python 3.11, 3.12, 3.13, and 3.14. Windows action tests require an interactive, non-service token. Hosted service-only sessions skip those live cases explicitly while retaining the synthetic management checks. macOS inventory tests recognize the documented unprivileged denial. Check the workflow results for the specific commit under review. [Hosted CI runs](https://github.com/yuckyou1/PortSweep/actions/workflows/ci.yml)

The v0.2.0 Phase A inventory was checked locally on Windows and against an installed wheel in non-root, network-isolated Docker on WSL2. The new grouped scan integration covered owned TCP and UDP sockets in both environments. See the [Phase A results](phase-a.md#validation).
