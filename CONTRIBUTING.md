# Contributing

Follow the [source setup](README.md#install-from-source), then install `-e ".[dev]"` in that environment. Run these checks with the virtual environment's Python:

```text
python -m ruff check .
python -m ruff format --check .
python -m pytest
python -m build
python -m twine check --strict "dist/*"
python tools/smoke_wheel.py
```

For collector changes, include the OS, backend and privilege level used to verify behavior. Use synthetic observations and loopback fixtures with ephemeral ports. Tests that use real sockets need permission to read the local socket table. On Windows, run those tests with a standard user token outside execution sandboxes that block kernel table queries. Document coverage gaps and permission behavior when they affect a command's output.

Use [security reporting](SECURITY.md) for vulnerabilities.

Review the [platform validation](docs/platforms.md) before changing support claims. Management tests must operate only on dedicated disposable children. Keep checks for authorization, identity revalidation, and post-action verification intact when optimizing.
