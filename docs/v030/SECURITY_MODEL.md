# Security and privacy model

PortSweep observes local workstation resources with the caller's ordinary privileges. Trust boundaries include OS collectors, filesystem metadata, process identity, Docker transport, terminal rendering, persisted evidence and exported JSON. A valid observation can support an explanation. Existing management authorization remains separate and requires the present pinned-target workflow. [Existing management model](../management.md) · [Prior security audit](../security-audit.md)

## Threats and controls

| Threat | Proposed control and verification |
| --- | --- |
| PID reuse and process identity races | Use `(pid, creation time)` within one capture, with fresh reads around sensitive fields. Validate parent identity and chronology. Discard fields on disagreement or disappearance, keep ambiguous ownership explicit, and use native handles only where the existing management engine requires them. Test reuse before, during and after metadata fetch. |
| Untrusted project metadata | Start from approved roots and a bounded verified CWD walk. Exclude broad home/profile and infrastructure roots as automatic project evidence. Read at most a fixed byte count from approved ordinary files. Extract recognized marker or dependency names only. Keep manifest values, scripts, URLs and arbitrary labels out of project evidence. |
| Malicious filenames, symlinks and junctions | Reuse `LocalFilesystem` and platform-specific fixed-drive and mount checks. Reject symlinks, junctions, reparse points and unsafe path classes. Verify object type and identity at read time. Use named synthetic sentinels outside allowed roots to prove traversal refusal. |
| Manipulated Docker metadata | Treat container names, labels and reported numbers as untrusted. Validate ID shape, row count, numeric ranges, units and label key allowlists. Keep Compose membership separate from verified host identity. Evidence collisions and malformed input produce explicit limits. |
| Remote Docker context or command substitution | Resolve the approved local Unix socket or named pipe before a daemon-facing invocation. Use the verified executable, fixed argument arrays, allowlisted actions, isolated Docker configuration and environment, and no shell. Reject remote, ambiguous and unverified endpoints. |
| Oversized responses and resource exhaustion | Share an operation-level monotonic deadline, limit output and error bytes before buffering, cap records and fan-out, and close pipes and owned subprocesses on timeout or cancellation. Keep one in-flight source job. Avoid recursive scans and unbounded `inspect` or streaming stats. If a call cannot be cancelled safely on a platform, isolate it or report the capability unavailable. |
| Sensitive process and Docker data | Collect only bounded fields required for evidence. Process environment, credentials, token values and unrestricted commands are outside the data model. Keep daemon responses field-minimized. Use lifecycle sources that preserve that boundary. If a field is obtainable only by widening sensitive input, mark it unavailable. |
| Terminal escape and markup injection | Sanitize all external display strings and keep markup disabled for untrusted text. Test escape sequences, control characters, bidi text and long names. Declared JSON strings are serialized as data and never sent through Rich formatting. |
| JSON or persistence leakage | Redact resource and local identities by default. Use per-capture opaque join keys, no persistent correlation identifiers, and no new resource persistence in v0.3.0. Retain existing redaction, SQLite private path, snapshot caps and schema checks. Test output for raw identifiers and secret-like synthetic sentinels. |
| Unsafe cleanup or false duplicate recommendations | Use stable, evidence-backed findings with provenance, confidence and uncertainty. Present manual investigation suggestions only. Keep Docker read-only and reuse existing authorization for supported socket targets. A candidate duplicate, stopped container or unreferenced volume has no deletion authority. |

## Explicit residual limits

Process inspection and socket enumeration cannot be atomic. A process can exit or change role after a read. Host and container resource accounts can overlap, and filesystem size is distinct from daemon usage and potential reclamation. Docker may move or change storage between queries. Even local daemon data can be wrong or unauthenticated at the metadata level. Attribute evidence to its provider and timestamp, show stale results separately, and expose partial visibility. Permission denials are ordinary diagnostic states. Privilege escalation is outside runtime operation.

## Review gates

Review field allowlists, platform refusals, path and identity races, redaction and failure paths before enabling each new source. Test with bounded adversarial fixtures and disposable owned processes. Inspect the released wheel and source files for private data, verify reproducible digests, and retain the separate GitHub environment and PyPI approval controls. [Docker Engine API reference](https://docs.docker.com/reference/api/engine/) · [Release checklist](../release.md)
