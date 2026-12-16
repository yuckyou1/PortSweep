# PortSweep RC2 visual acceptance

RC1 launched successfully in the owner's standalone Windows Terminal. Review RC2 in the same terminal and font. The paired captures and locally rebuilt archives are in `reports/v030-rc2`.

From the checkout, use a fresh environment and compare the wheel with the full SHA-256 in the handoff.

```powershell
$candidate = Get-Content -Raw 'reports/v030-rc2/candidate.json' | ConvertFrom-Json
$wheelName = 'portsweep-0.3.0rc2-py3-none-any.whl'
$wheel = (Resolve-Path (Join-Path 'reports/v030-rc2/dist' $wheelName)).Path
$digest = (Get-FileHash -LiteralPath $wheel -Algorithm SHA256).Hash.ToLowerInvariant()
if ($digest -ne $candidate.sha256.$wheelName) { throw 'Wheel checksum mismatch' }
$visualEnv = Join-Path (Resolve-Path 'reports/v030-rc2').Path ('owner-' + [guid]::NewGuid())
& .venv/Scripts/python.exe -m venv $visualEnv
if ($LASTEXITCODE) { throw 'Could not create the visual review environment' }
$visualPython = Join-Path $visualEnv 'Scripts/python.exe'
& $visualPython -m pip install --no-index --find-links reports/v020-phase-f/wheelhouse ($wheel + '[tui]')
if ($LASTEXITCODE) { throw 'Could not install the verified dashboard wheel' }
& $visualPython -I -m portsweep --version
& $visualPython -I -m portsweep top --refresh 2
```

- Resize through approximately 60×20, 80×24, 120×40 and 160×50. Check the Overview reading order, aligned metrics, utilization bars, and the one-line shortcut footer.
- Allow at least two successful host observations. Check that CPU and memory trends appear. Pause with `p`, verify that the footer offers Resume, then resume. Press `r` for a fresh observation.
- Open Diagnostics with `7` and run Quick with `r`. Return with `0` and check the findings on Overview. In a quiet workstation session the latest result may contain zero findings.
- Visit all eight numbered views and compare keyboard navigation, focus, search, inspection and the Help sheet. Repeat the visual checks with `top --no-color`. Check that the prompts and cursor return after exit.

For a repeatable warning scenario, launch `examples/dashboard_demo.py` with the same candidate interpreter, use `7` then `r` for synthetic findings, and return with `0`. The demo leaves workstation state intact.

Record the candidate SHA, terminal version, and any unacceptable rendering or navigation behavior before approving the visual acceptance gate.
