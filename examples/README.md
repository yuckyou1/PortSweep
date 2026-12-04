# Planned workflow

These examples describe the MVP design. The Phase 0 executable supports help and version output.

```console
portsweep scan --non-loopback
portsweep inspect 8000/tcp
portsweep watch --interval 2 --duration 300 --record
portsweep history --since 24h
portsweep report --source history --since 24h --format json --redact
```
