# Local inventory examples

Review bindings outside loopback and check who owns a port:

```console
portsweep scan --non-loopback
portsweep inspect 5432
portsweep inspect 5432/tcp
```

Investigate an empty or partial view:

```console
portsweep doctor
```

For a local transcript, use the ignored `scan-results/` or `reports/` directory. Redact account names, addresses, paths, and other workstation details before sharing.
