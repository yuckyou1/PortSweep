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
- Get explicit owner approval for the final commit, hashes, version, and publication. Verify private security reporting and configure PyPI Trusted Publishing as described below.
- After approval, create the matching `v0.1.0` tag on the verified commit and publish a GitHub release with the exact reviewed wheel and source distribution attached. Verify both uploaded asset hashes. Dispatch the publish workflow and repeat the clean install smoke against PyPI.

## Trusted Publishing setup

1. In GitHub, create the `pypi` environment under the official repository's **Settings → Environments**. Require an authorized reviewer, enable prevention of self-review, and restrict deployments to the `v0.1.0` tag. Confirm that a separate reviewer can approve. Verify these settings before adding the PyPI publisher.
2. For the first upload of a new PyPI project, the owner signs in to PyPI and creates a pending publisher for project `portsweep`, with owner `yuckyou1`, repository `PortSweep`, workflow filename `publish.yml`, and environment `pypi`. If the project already exists, verify who controls it before any publisher setup. Use the project's Trusted Publishers settings for a subsequent publisher. [PyPI pending publishers](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
3. After the owner approves publication and the GitHub release exists with the verified assets, dispatch `publish.yml` using the tag and the approved commit and hashes:

   ```sh
   gh workflow run publish.yml --repo yuckyou1/PortSweep --ref v0.1.0 \
     --field commit="$COMMIT" --field wheel_sha256="$WHEEL_SHA256" \
     --field sdist_sha256="$SDIST_SHA256"
   ```

   The verification job requires a successful `main` push CI run for that commit and checks both release assets against the supplied hashes. The protected publishing job uses GitHub OIDC and requires no stored API token. The reviewer should check the run ref, commit, and hashes against the approval before allowing publication. [PyPI publishing workflow requirements](https://docs.pypi.org/trusted-publishers/using-a-publisher/)

After publication, verify both `pipx install portsweep` and `python -m pip install portsweep` in isolated environments. Use `pipx uninstall portsweep` for a pipx installation. The current source, wheel, pip uninstallation, and history removal instructions are in the [README](../README.md). A standalone executable is deferred because a wheel covers the supported Python environments without bundling a second interpreter or its update burden.

## Proposed GitHub release notes

**PortSweep v0.1.0** is the first release of a local-first CLI for finding
forgotten background services. Inspect IPv4 and IPv6 TCP listeners and UDP
bindings, record opt-in SQLite history, review sampled TCP evidence, and
export redacted JSON or CSV. On validated Windows systems, preview the
impact of stopping a process, explicitly authorize the action, and verify
what remains visible afterward.

Windows termination can lose unsaved data. Native Linux user-scope
management remains unverified, and macOS management is blocked. Socket
visibility depends on OS permissions. Short TCP connections can be missed,
and UDP activity is unmeasured. See the [platform matrix](platforms.md),
[management safeguards](management.md), and [changelog](../CHANGELOG.md).
