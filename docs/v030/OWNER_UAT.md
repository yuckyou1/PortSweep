# Standalone Windows Terminal acceptance

The owner launched `0.3.0rc1` in standalone Windows Terminal and requested visual refinements. The instructions on this page reproduce the RC1 session. Use the [RC2 checklist](RC2_VISUAL_UAT.md) to review the current candidate. For RC1, compare `reports/v030-phase-g/candidate.json`, the wheel and `SHA256SUMS` with the historical handoff.

```powershell
$wheel = (Resolve-Path 'reports/v030-phase-g/dist/portsweep-0.3.0rc1-py3-none-any.whl').Path
$hash = (Get-FileHash -LiteralPath $wheel -Algorithm SHA256).Hash.ToLowerInvariant()
if ((Get-Content 'reports/v030-phase-g/dist/SHA256SUMS') -notcontains "$hash  portsweep-0.3.0rc1-py3-none-any.whl") { throw 'Wheel checksum mismatch' }
$ownerEnv = Join-Path (Resolve-Path 'reports/v030-phase-g').Path ('owner-uat-' + [guid]::NewGuid())
& .venv/Scripts/python.exe -m venv $ownerEnv
if ($LASTEXITCODE) { throw 'Owner test environment creation failed' }
$ownerPython = Join-Path $ownerEnv 'Scripts/python.exe'
& $ownerPython -m pip install --no-index --find-links reports/v020-phase-f/wheelhouse "${wheel}[tui]"
if ($LASTEXITCODE) { throw 'Candidate installation failed' }
& $ownerPython -I -m portsweep --version
& $ownerPython -I -m portsweep top
```

1. Verify the version reads `0.3.0rc1` and `top` opens on Overview. Review CPU, available memory, filesystem usage, and source coverage. Visit Network (`1`), Projects (`2`), Docker (`3`), History / Changes (`4`), Storage (`5`), Processes (`6`), and Diagnostics (`7`). Return with `0`.
2. In Network search by name, PID, and port. Sort with `s`, change grouping with `g`, and inspect with Enter. Resize at approximately 80×24, 120×40, and 160×50, and verify focus, selection, and labels. Pause with `p`, request a manual refresh with `r`, and resume.
3. Check Docker loading and the resulting provider status. Use `5`, then `d`, for an explicit storage request. Press `7`, then `d`, switch views during collection, return, and press `x`. Observe cancellation or a completed result if it finished first.
4. Repeat startup with `top --no-color`. Quit once with `q` and once with Ctrl+C. Check that the prompt and cursor return and the next launch works.
5. In the same terminal, run the disposable listener example twice. First decline the interactive confirmation with Enter. Then review the displayed port and PID and explicitly approve the task-owned listener with `yes`. Observe the outcome. The example creates and scopes every management command to its own child and cleans it up.

```powershell
& $ownerPython -I -m portsweep top --no-color
& $ownerPython examples/owner_loopback.py
& $ownerPython examples/owner_loopback.py
```

For deterministic missing-Docker and synthetic Network impact evidence, use the separate demo. The unavailable demo uses a fixture without stopping Docker. The ordinary demo disables signals. `1`, `/`, `port:3000`, Enter, and `k` open a synthetic impact preview that can be cancelled with Escape.

```powershell
& $ownerPython -c "import sys; sys.path.insert(0, 'examples'); from dashboard_demo import DemoDashboard, install_fixtures; install_fixtures()['docker_unavailable'] = True; DemoDashboard(None).run()"
& $ownerPython examples/dashboard_demo.py
```

Record the candidate SHA and wheel hash, Windows Terminal version, and any rejected checklist item or supported capability gap. Share explicit acceptance after completing the checklist. Close your test terminals before removing only the disposable environment you created.
