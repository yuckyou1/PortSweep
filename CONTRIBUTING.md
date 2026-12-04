# Contributing

Follow the [development setup](README.md#development). Run these checks with the virtual environment's Python:

```text
python -m ruff check .
python -m ruff format --check .
python -m pytest
python -m build
```

For collector changes, include the OS, backend and privilege level used to verify the behavior. Use synthetic observations and loopback fixtures with ephemeral ports in tests. Document coverage gaps and permission behavior when they affect a command's output contract.

Use [security reporting](SECURITY.md) for vulnerabilities.
