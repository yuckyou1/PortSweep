# Terminal demonstrations

[Compare snapshots during a development stack lifecycle](network-changes.md) · [Inspect project and Docker context](project-and-docker.md)

With PortSweep installed, run `python examples/demo.py` to render synthetic
IPv4 TCP and IPv6 UDP inventory on any platform.

Install the development checkout with `python -m pip install ".[tui]"` and run
`python examples/dashboard_demo.py --capture-dir reports/dashboard-demo` to try
the eight workspace views with synthetic evidence. F12 exports the rendered
frame. The demo disables process termination. [Dashboard guide](../docs/dashboard.md)

In an interactive standard-user Windows session, run the full walkthrough:

```console
python examples/demo_windows.py --terminate
```

The script creates its own loopback listener and client and uses temporary
history. It verifies discovery, process inspection, a recorded TCP match,
historical review, the termination preview, and the post-action result. The
`--terminate` flag authorizes PortSweep to stop the child created by the demo.
Omit it to finish at the preview and close the child normally. Output is
condensed to verified lines with placeholders for the port and PID.

## Local inventory examples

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
