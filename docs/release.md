# PortSweep v0.2.0 release checklist

This is the historical v0.2.0 process. For the active candidate and future v0.3.0 promotion, use the [v0.3.0 runbook](v030/RELEASE_RUNBOOK.md).

## Build and verify the artifacts

Use a clean source archive from the exact reviewed commit and a security-patched CPython 3.11–3.14. Record the commit, platform, Python patch version, and tool versions. The Windows reference build uses Python 3.12 and these tools.

```powershell
python -m venv .release-venv
$builder = '.\.release-venv\Scripts\python.exe'
& $builder -m pip install --upgrade pip==26.3
& $builder -m pip install setuptools==84.2.1 build==1.6.1 twine==7.0.0 packaging==26.4 pyproject-hooks==1.3.0
$env:SOURCE_DATE_EPOCH = git show -s --format=%ct HEAD
& $builder -m build --no-isolation
& $builder tools/normalize_sdist.py
& $builder -m twine check --strict 'dist/*'
& $builder tools/smoke_wheel.py
& $builder tools/smoke_wheel.py --tui
Get-FileHash -Algorithm SHA256 dist/portsweep-0.2.0*
```

For a repeat build, use a separate clean source directory with the same line endings, Python patch version, toolchain, and epoch. Compare both archives byte for byte. Inspect their contents for private material and verify that the wheel declares only Rich and psutil as required dependencies. Audit the exact resolved environments with [pip-audit](https://github.com/pypa/pip-audit). Verify the migration from the published v0.1.0 wheel in isolated storage using `tools/verify_upgrade.py`.

## Owner acceptance

Open standalone Windows Terminal in the reviewed source checkout. Use the exact wheel path from the handoff and verify the printed hash against the approved SHA-256 before installation.

```powershell
$releaseWheel = (Resolve-Path 'reports/v020-phase-g3/dist/portsweep-0.2.0-py3-none-any.whl').Path
Get-FileHash -LiteralPath $releaseWheel -Algorithm SHA256
$acceptanceDir = Join-Path ([IO.Path]::GetTempPath()) ('portsweep-owner-' + [guid]::NewGuid())
python -m venv $acceptanceDir
$acceptancePython = Join-Path $acceptanceDir 'Scripts/python.exe'
& $acceptancePython -m pip install "${releaseWheel}[tui]"
& $acceptancePython -m portsweep --version
& $acceptancePython examples/dashboard_demo.py
```

1. In Processes, use `/` search, `s` sorting, `f` filters, `u` unresolved observations, and Enter inspection. Check that typing `k` into search leaves it in the input.
2. Visit Projects, Docker, and Changes with `2`, `3`, and `4`. Inspect a row in each and return to Processes with `1`.
3. Resize through 80 × 24, 100 × 30, 120 × 40, and 160 × 50. Run the demo again with `--no-color` and verify the layout and focus remain legible.
4. Select synthetic `node`, open the impact preview with `k`, and cancel with Escape. Check that `vmms.exe` shows Protected. Press Ctrl+C and verify that the prompt, cursor, and scrollback return.

The example uses synthetic observations and disables process actions. Record owner acceptance explicitly before public release. Before the first schema 3 write, back up the closed schema 2 database if downgrade to v0.1.0 may be required. [Storage migration](storage.md#schema-and-migration)

## Publication gates

- Confirm standalone owner acceptance, a successful development-branch run for the exact source, the two SHA-256 hashes, and explicit owner approval to integrate and publish.
- Confirm that the `portsweep` project has no `0.2.0` files, the new Git tag and GitHub release do not exist, and the existing Trusted Publisher names owner `yuckyou1`, repository `PortSweep`, workflow `publish.yml`, and environment `pypi`. [PyPI project API](https://pypi.org/pypi/portsweep/json) · [Trusted Publisher documentation](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
- Confirm the owner-approved required reviewer and self-review policy, disabled administrator bypass, and a deployment restriction for exactly `v0.2.0`. The review approval during publication remains a separate step.

## Publication commands after approval

Use the literal `Commit`, `WheelHash`, `SourceHash`, and artifact paths from the final handoff. Integrate the reviewed source via an authorized fast-forward so the verified SHA can be tagged. If branch protection requires a different commit, review that exact result, rerun CI, rebuild the artifacts from it, and obtain approval for its hashes before tagging.

```powershell
git fetch origin main develop/v0.2.0
git switch main
git merge --ff-only origin/main
git merge --ff-only $Commit
git push origin refs/heads/main:refs/heads/main
gh run list --repo yuckyou1/PortSweep --workflow ci.yml --branch main --commit $Commit --event push
gh run watch $MainRunId --repo yuckyou1/PortSweep --exit-status
```

After the exact `main` run succeeds, verify that the current main SHA is `$Commit` and that `v0.2.0` is still unused. Verify the local hashes again. Create the tag and release only with owner authorization.

```powershell
git tag -a v0.2.0 $Commit -m 'PortSweep v0.2.0'
git push origin refs/tags/v0.2.0
gh release create v0.2.0 $Wheel $Source $Checksums --repo yuckyou1/PortSweep --verify-tag --title 'PortSweep v0.2.0' --notes-file docs/release-notes-v0.2.0.md
gh release download v0.2.0 --repo yuckyou1/PortSweep --pattern 'portsweep-0.2.0*' --dir $ReleaseDownloads
Get-ChildItem -LiteralPath $ReleaseDownloads -File | Get-FileHash -Algorithm SHA256
```

After comparing both downloaded hashes with the approval, dispatch the protected workflow using the tag. Verify that `verify` passes and the `pypi` deployment waits for its authorized reviewer. After the owner approves, wait for publication and compare the downloadable PyPI files with the approved hashes.

```powershell
gh workflow run publish.yml --repo yuckyou1/PortSweep --ref v0.2.0 --field "commit=$Commit" --field "wheel_sha256=$WheelHash" --field "sdist_sha256=$SourceHash"
gh run list --repo yuckyou1/PortSweep --workflow publish.yml --branch v0.2.0 --event workflow_dispatch
gh run watch $PublishRunId --repo yuckyou1/PortSweep --exit-status
```

Verify `portsweep==0.2.0` in fresh pip and pipx environments, including the optional extra, and confirm public links. Retain the existing `v0.1.0` tag and files.
