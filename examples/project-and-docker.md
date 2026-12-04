# Identify projects and Docker mappings

Use the `develop/v0.2.0` source install. Ports and project names here are synthetic.

## Two services on the same runtime

```console
portsweep projects --compact --process python
portsweep projects --path ./workspace --sort memory
portsweep inspect 3000/tcp --project
portsweep free 3000 --dry-run
```

Two listeners launched from separate directories containing `pyproject.toml` can have different project hints even if both runtime names are Python. `--show-paths` includes an inferred root in terminal output. When multiple roots are plausible, use the verified PID and socket details to investigate before acting.

## Compare resource use

```console
portsweep projects --sort memory
portsweep scan --group process --sort memory
```

Sort projects by known RSS for their verified listener processes, then use the grouped scan to inspect individual processes. The project total counts each verified listener process once. Workers without visible listeners can fall outside it.

## Docker port conflict

```console
portsweep check 5432 --docker
portsweep docker --port 5432
portsweep docker --project example-stack
portsweep inspect 5432/tcp --docker
portsweep free 5432 --docker --suggest
```

A row such as `127.0.0.1:5432 -> 5432/tcp / Loopback / exact host bind visible` shows a Docker mapping and a matching host observation. Use the Compose labels to locate the container in Docker tooling. Keep shared backends running when investigating a single port. Candidates stay unreserved.
