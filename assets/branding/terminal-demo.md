# PortSweep v0.1.0 terminal demo

This transcript excerpts a published CLI session against a disposable Windows
loopback process. The port and PID are aliases. Other workstation rows and
owner metadata have been omitted.

```console
$ portsweep scan --tcp
PortSweep / Local inventory
Proto  Local endpoint        PID  Process                  Binding
TCP    127.0.0.1:54321     4204  python.exe               Loopback

$ portsweep inspect 54321/tcp
PortSweep / Port 54321/tcp
TCP  127.0.0.1:54321
Binding: Loopback
PID: 4204
Process association: Verified
Process: python.exe

$ portsweep kill 54321 --tcp --pid 4204 --dry-run
Selected process: python.exe / PID 4204
Visible affected endpoints:
TCP 127.0.0.1:54321 / Loopback
UDP 127.0.0.1:54321 / Loopback
Dry run. No termination attempted.

$ portsweep kill 54321 --tcp --pid 4204
Selected process: python.exe / PID 4204
Visible affected endpoints:
TCP 127.0.0.1:54321 / Loopback
UDP 127.0.0.1:54321 / Loopback

Type yes to authorize. Enter cancels [No]: yes
Termination requested for PID 4204. Verifying outcome.
Original process exited. The requested bindings are no longer observed.
Affected protocol/port pairs no longer observed: 54321/tcp, 54321/udp

$ portsweep inspect 54321/tcp
PortSweep / Port 54321/tcp
No visible endpoints match.
```
