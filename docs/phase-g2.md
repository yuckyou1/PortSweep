# PortSweep 0.2.0 release candidate

The development branch moved to `0.2.0rc1` after hosted CI passed for the reviewed Phase G.1 checkpoint `066eba118e27142129fc5a751610efe3858392e1`. The existing v0.1.0 release remains the stable PyPI installation. [Checkpoint CI](https://github.com/yuckyou1/PortSweep/actions/runs/47466207218)

## Owner acceptance

In standalone Windows Terminal, start a PowerShell profile and install the exact reviewed wheel in a fresh temporary environment. Substitute its absolute path and check its SHA-256 against the candidate handoff before installation. Use the example from the same source commit.

```powershell
$candidateWheel = (Resolve-Path 'dist/portsweep-0.2.0rc1-py3-none-any.whl').Path
Get-FileHash -LiteralPath $candidateWheel -Algorithm SHA256
$acceptanceDir = Join-Path ([IO.Path]::GetTempPath()) ('portsweep-owner-' + [guid]::NewGuid())
python -m venv $acceptanceDir
$candidatePython = Join-Path $acceptanceDir 'Scripts/python.exe'
& $candidatePython -m pip install "${candidateWheel}[tui]"
& $candidatePython -m portsweep --version
& $candidatePython examples/dashboard_demo.py
```

1. In Processes, verify `/` search by `port:41000` or `pid:4`, `s` sorting, `f` protocol and scope filters, `u` unresolved observations, and Enter detail. Type `k` while search has focus and verify it stays in the input.
2. Visit Projects, Docker and Changes with `2`, `3` and `4`. Check that each view renders its synthetic context and can be inspected with Enter. Return with `1`.
3. Resize through 80 × 24, 100 × 30, 120 × 40 and 160 × 50. Verify the selection summary, columns, and key controls. Run the demo again with `--no-color` and check that focus and selection are legible.
4. Select the synthetic `node` row, press `k`, and cancel with Escape. Verify that `vmms.exe` shows Protected. Press Ctrl+C and confirm that the PowerShell prompt, cursor and scrollback return normally.

The synthetic demo disables process actions. For downgrade, stop active watches and back up the closed schema 2 database before a recording or snapshot upgrades it to schema 3. v0.1.0 rejects schema 3. [Storage migration and backup](storage.md#schema-and-migration)

## Final release execution plan

1. Confirm the owner terminal check and review the exact candidate evidence. Under a separate release authorization, update the version to `0.2.0`, review the version-specific verification in `publish.yml`, and complete hosted CI on the final source commit that will be tagged. The existing publishing workflow verifies a successful push CI run on `main`. Any eventual integration into `main` needs explicit approval.
2. Build reproducible final artifacts from that commit. Verify strict package metadata, inspect archive contents, repeat clean installs, and record the final wheel and source hashes. Confirm the existing `portsweep` project and Trusted Publisher for `yuckyou1/PortSweep`, `publish.yml`, and environment `pypi`.
3. Verify the owner-approved review settings and administrator bypass setting. Restrict deployment to the new final tag. With explicit owner approval, create the annotated `v0.2.0` tag at the approved SHA, publish the reviewed GitHub notes, and attach the exact two artifacts and checksum manifest.
4. Dispatch only the protected OIDC publication workflow with the exact SHA and hashes. Verify the pre-publish job, let the owner approve the protected deployment, and monitor completion. Compare the PyPI downloads and metadata with the approved files and run fresh pip and pipx smoke tests from PyPI. Update published-install guidance and links after success.

Phase G.2 covers the development branch and non-publishing CI only. The `v0.1.0` tag and artifacts remain available.
