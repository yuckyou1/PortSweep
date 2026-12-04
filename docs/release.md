# v0.1.0 release checklist

## Prepare the artifacts

Use a clean checkout of the reviewed commit and a current security-patched CPython 3.11–3.14. Record the commit, OS, Python patch version, and tool versions. The Windows reference build uses Python 3.12 and these build tool versions.

```powershell
python -m venv .release-venv
$python = '.\.release-venv\Scripts\python.exe'
& $python -m pip install --upgrade pip==26.3
& $python -m pip install setuptools==84.2.1 build==1.6.1 twine==7.0.0 packaging==26.4 pyproject-hooks==1.3.0
$env:SOURCE_DATE_EPOCH = git show -s --format=%ct HEAD
& $python -m build --no-isolation
& $python tools/normalize_sdist.py
& $python -m twine check --strict "dist/*"
& $python tools/smoke_wheel.py
Get-FileHash dist/portsweep-0.1.0*
```

On Unix, substitute `.release-venv/bin/python` and set `SOURCE_DATE_EPOCH` from the same commit. Use a clean staging checkout with the same line endings, OS, and toolchain for each comparison. The source archive normalization removes variable tar and gzip metadata while preserving file contents. Record and compare hashes of the exact archives that will be published.

Review both archives for unexpected files and confirm that the wheel declares only psutil and Rich at runtime. Audit both the build environment and an installed wheel environment with [pip-audit](https://github.com/pypa/pip-audit). Verify both entry points from outside the checkout.

## Public gates

- Confirm the hosted Windows, Ubuntu, and macOS matrix completed successfully for the release commit.
- Recheck the exact PyPI project JSON and simple-index endpoints immediately before publication. On December 4, 2026, both returned HTTP 404. That shows no visible listing at check time. Registry restrictions or later claims remain possible. [PyPI project API](https://pypi.org/pypi/portsweep/json) · [PyPI simple index](https://pypi.org/simple/portsweep/)
- Confirm publisher identity and naming with the owner. [Official repository](https://github.com/yuckyou1/PortSweep) · [Unrelated namesake](https://github.com/fragsh3ll/PortSweep). These checks do not establish trademark clearance.
- Get explicit owner approval for the final commit, hashes, version, and publication. Enable private security reporting and configure PyPI Trusted Publishing with a reviewed, environment-scoped publish job. [Trusted Publishing](https://docs.pypi.org/trusted-publishers/)
- After approval, create the matching `v0.1.0` tag and GitHub release, publish the verified artifacts, and repeat the clean install smoke against PyPI.

After publication, verify both `pipx install portsweep` and `python -m pip install portsweep` in isolated environments. Use `pipx uninstall portsweep` for a pipx installation. The current source, wheel, pip uninstallation, and history removal instructions are in the [README](../README.md). A standalone executable is deferred because a wheel covers the supported Python environments without bundling a second interpreter or its update burden.
