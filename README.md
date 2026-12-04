# PortSweep

Find the services you forgot were running.

PortSweep is a planned local-first CLI for developers who want to audit listening ports and review services they may have left running. Windows is the first validation target.

This repository currently contains the Phase 0 design and a CLI scaffold with help and version output. Socket inspection, monitoring, history and exports are planned.

## Development

Use Python 3.11 or newer. From the repository root on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\portsweep.exe --help
.\.venv\Scripts\python.exe -m pytest
```

On Linux and macOS, use `.venv/bin/python` and `.venv/bin/portsweep`.

- [Competitive research and product requirements](docs/product.md)
- [Architecture, CLI, platform coverage and data handling](docs/architecture.md)
- [Roadmap, acceptance criteria and release strategy](docs/delivery.md)

MIT licensed. See [contributing](CONTRIBUTING.md) and [security reporting](SECURITY.md).
