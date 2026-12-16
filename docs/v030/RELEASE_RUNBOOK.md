# PortSweep v0.3.0 release runbook

This runbook stages a locally reviewed candidate, a separately approved stable build, and a protected publication. Keep an explicit owner decision for each gate. From the repository root in PowerShell, set `$Repo = 'yuckyou1/PortSweep'`. Commands below assume `git`, `gh`, and Python are available. Check each command's exit status before continuing.

## Candidate approval and hosted CI

1. Compare the local candidate commit, wheel and source archive with the release handoff. Complete [RC2 visual acceptance in standalone Windows Terminal](RC2_VISUAL_UAT.md).
2. Obtain explicit owner approval to push the candidate branch and run hosted CI. The push triggers CI. The expected matrix is 12 core jobs, 12 dashboard jobs, dependency audit, and secret scan.
3. Confirm the remote result has the full candidate SHA, `event=push`, branch `develop/v0.3.0`, and a successful conclusion. Review skips and job summaries. Work through failures on development and ask for acceptance again if source changes.

```powershell
$Repo = 'yuckyou1/PortSweep'
$Candidate = (Get-Content -Raw reports/v030-rc2/candidate.json | ConvertFrom-Json).commit
if ((git rev-parse refs/heads/develop/v0.3.0) -ne $Candidate) { throw 'Candidate branch moved' }
git push origin refs/heads/develop/v0.3.0:refs/heads/develop/v0.3.0
gh run list --repo $Repo --workflow ci.yml --branch develop/v0.3.0 --commit $Candidate --event push --json databaseId,headSha,status,conclusion,url
gh run watch $CandidateRunId --repo $Repo --exit-status
```

Use the returned candidate CI run ID as `$CandidateRunId` once it appears. Resolve an existing run record before proceeding. The push provides the invocation. The candidate receives neither a tag nor a PyPI upload.

For each candidate, stable development, and main CI run, inspect the run and its jobs using the reviewed run ID.

```powershell
gh run view $CiRunId --repo $Repo --json event,headBranch,headSha,conclusion,jobs,url
```

Confirm the full expected SHA, branch, push event, successful conclusion, and 26 successful jobs. Inspect platform-specific skips in the test output.

## Stable source and main verification

1. Obtain permission to promote the accepted candidate. On development, change the metadata version in `pyproject.toml` from `0.3.0rc2` to `0.3.0`, update the changelog heading, and review the install copy. Until the package is public, pin local install examples to the appropriate file and keep the published-channel statement accurate. Commit the exact stable source.
2. Build twice from a clean archive using the same locked build tools and Git commit epoch. Inspect archives, run Gitleaks and the dependency audit, verify wheel and sdist installations and checksums, then run hosted CI on the exact stable development commit after approval. Candidate checksums are specific to the candidate.
3. Obtain explicit approval to move `main`. Fetch and compare public `main` to the approved baseline. A fast-forward preserves the reviewed SHA. If the remote moved or branch protection requires a different commit, review and validate the actual resulting source and its own artifacts before tagging.

```powershell
$Stable = (git rev-parse HEAD).Trim()
python -m pip install setuptools==84.2.1 build==1.6.1 packaging==26.4 pyproject-hooks==1.3.3 twine==7.0.0
python tools/build_release.py --commit $Stable --outdir reports/v030-stable/local-dist
python tools/smoke_wheel.py --wheel reports/v030-stable/local-dist/portsweep-0.3.0-py3-none-any.whl
python tools/smoke_wheel.py --tui --wheel reports/v030-stable/local-dist/portsweep-0.3.0-py3-none-any.whl
git push origin "${Stable}:refs/heads/develop/v0.3.0"
gh run list --repo $Repo --workflow ci.yml --branch develop/v0.3.0 --commit $Stable --event push --json databaseId,headSha,conclusion,url
gh run watch $StableDevRunId --repo $Repo --exit-status
```

Use an isolated build environment. Compare a new stable CI run by selecting its run ID as `$StableDevRunId`. After owner approval of `main`, repeat the exact-source check.

```powershell
git fetch origin main
$ApprovedMain = '07f114a8a2310e7f9f0933bb6a9f9d85f3dd0097'
if ((git rev-parse origin/main) -ne $ApprovedMain) { throw 'Public main differs from the reviewed baseline' }
git merge-base --is-ancestor $ApprovedMain $Stable
if ($LASTEXITCODE) { throw 'The stable source is not a fast-forward' }
git push origin "${Stable}:refs/heads/main"
gh run list --repo $Repo --workflow ci.yml --branch main --commit $Stable --event push --json databaseId,headSha,conclusion,url
gh run watch $MainRunId --repo $Repo --exit-status
```

Use the successful exact-SHA main CI run ID as `$MainRunId`. The Ubuntu/Python 3.12 push job produces the canonical reviewed distributions twice from the same commit. Different build hosts can produce different bytes. Download that run's files, inspect and install those exact bytes, audit them, compare both hashes with `SHA256SUMS`, and obtain explicit owner approval of the run, SHA and hashes. The publisher requires the original CI artifact while it is retained. If it expires, obtain approval to rerun exact-source main CI and repeat artifact review and approval. [Downloading workflow artifacts](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)

```powershell
$Canonical = 'reports/v030-stable/canonical'
if (Test-Path -LiteralPath $Canonical) { throw 'Choose a fresh canonical download directory' }
gh run download $MainRunId --repo $Repo --name "portsweep-distributions-$Stable" --dir $Canonical
$Wheel = Join-Path $Canonical 'portsweep-0.3.0-py3-none-any.whl'
$Source = Join-Path $Canonical 'portsweep-0.3.0.tar.gz'
$Manifest = Join-Path $Canonical 'SHA256SUMS'
Get-Content -LiteralPath $Manifest
$WheelHash = (Get-FileHash -LiteralPath $Wheel -Algorithm SHA256).Hash.ToLowerInvariant()
$SourceHash = (Get-FileHash -LiteralPath $Source -Algorithm SHA256).Hash.ToLowerInvariant()
if ((Get-Content -LiteralPath $Manifest) -notcontains "$WheelHash  portsweep-0.3.0-py3-none-any.whl" -or
    (Get-Content -LiteralPath $Manifest) -notcontains "$SourceHash  portsweep-0.3.0.tar.gz") {
    throw 'Canonical artifact checksum mismatch'
}
```

## Owner-only environment configuration

Before tagging, verify `can_admins_bypass: false`, the required reviewer and approved solo-maintainer self-review policy, and the exact deployment tag rules. The Phase G baseline listed `v0.1.0` and `v0.2.0`. In GitHub, open **Settings → Environments → pypi → Deployment branches and tags → Add deployment branch or tag rule**. Choose **Tag**, enter exactly `v0.3.0`, save, and verify the three exact tag rules. Keep the reviewer and administrator settings in place. A matching branch rule is insufficient. [GitHub environment configuration](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)

On PyPI, use **Your projects → PortSweep → Manage → Publishing** to verify the existing GitHub Trusted Publisher tuple `yuckyou1 / PortSweep / publish.yml / pypi`. There is an existing project, so check its registered publisher. GitHub's environment rule and PyPI's publisher configuration are independently required. [PyPI Trusted Publishers](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)

```powershell
gh api "repos/$Repo/environments/pypi" --jq '{can_admins_bypass,deployment_branch_policy,protection_rules}'
gh api "repos/$Repo/environments/pypi/deployment-branch-policies" --jq '.branch_policies[] | {type,name}'
```

## Tag and protected publishing

Require explicit authorization for the tag and public registry publication. Immediately recheck the current main SHA, the CI run, the approved hashes, that the local and remote tag and GitHub release are unused, and that PyPI has no v0.3.0 files. An existing tag or publication is a blocker. Use the verified canonical files and stable SHA. The publisher verifies the successful main CI run and exact artifact bytes before requesting owner review. [PyPI project metadata](https://pypi.org/pypi/portsweep/json)

```powershell
$RemoteRefs = git ls-remote origin refs/heads/main refs/tags/v0.3.0 'refs/tags/v0.3.0^{}'
if ($LASTEXITCODE) { throw 'Could not read release refs' }
if ($RemoteRefs -notcontains ($Stable + [char]9 + 'refs/heads/main')) { throw 'Public main differs from the approved release source' }
if ($RemoteRefs -match 'refs/tags/v0\.3\.0' -or (git tag --list v0.3.0)) { throw 'Release tag already exists' }
$Registry = Invoke-RestMethod 'https://pypi.org/pypi/portsweep/json'
if ($Registry.releases.PSObject.Properties.Name -contains '0.3.0') { throw 'Version already exists on PyPI' }
git tag -a v0.3.0 $Stable -m 'PortSweep v0.3.0'
git push origin refs/tags/v0.3.0:refs/tags/v0.3.0
git ls-remote origin refs/tags/v0.3.0 'refs/tags/v0.3.0^{}'
gh workflow run publish.yml --repo $Repo --ref v0.3.0 --field "main_ci_run=$MainRunId" --field "commit=$Stable" --field "wheel_sha256=$WheelHash" --field "sdist_sha256=$SourceHash"
gh run list --repo $Repo --workflow publish.yml --branch v0.3.0 --event workflow_dispatch --json databaseId,headSha,status,conclusion,url
```

Pause when the verifier passes and the publish job is waiting for review. Share the actual run URL with `yuckyou1`. The owner selects **Review deployments → pypi → Approve and deploy**. After confirmation, use `gh run watch $PublishRunId --repo $Repo --exit-status`. The protected job uses OIDC Trusted Publishing. [GitHub deployment review](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments)

## Verify PyPI, then publish GitHub release

Check `https://pypi.org/pypi/portsweep/0.3.0/json`. Confirm the expected version, Python requirement, and exactly the two approved unyanked distributions. Download each reported file from `files.pythonhosted.org` into a new directory and compare its bytes with both the approved and advertised SHA-256 values.

```powershell
$Metadata = Invoke-RestMethod 'https://pypi.org/pypi/portsweep/0.3.0/json'
$Expected = @{ 'portsweep-0.3.0-py3-none-any.whl'=$WheelHash; 'portsweep-0.3.0.tar.gz'=$SourceHash }
if ($Metadata.info.version -ne '0.3.0' -or $Metadata.info.requires_python -ne '>=3.11' -or $Metadata.urls.Count -ne 2) {
    throw 'Unexpected published metadata'
}
$Downloaded = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ("portsweep-public-" + [guid]::NewGuid()))
foreach ($File in $Metadata.urls) {
    $Url = [uri]$File.url
    if (!$Expected.ContainsKey($File.filename) -or $File.yanked -or
        $Url.Host -ne 'files.pythonhosted.org' -or $Url.Scheme -ne 'https' -or
        $File.digests.sha256 -ne $Expected[$File.filename]) { throw 'Unexpected PyPI distribution metadata' }
    $Local = Join-Path $Downloaded $File.filename
    Invoke-WebRequest -Uri $Url -OutFile $Local
    if ((Get-FileHash -LiteralPath $Local -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Expected[$File.filename]) {
        throw 'Downloaded distribution differs from approval'
    }
}
gh release create v0.3.0 $Wheel $Source $Manifest --repo $Repo --verify-tag --title 'PortSweep v0.3.0' --notes-file docs/release-notes-v0.3.0.md
gh release view v0.3.0 --repo $Repo --json tagName,isDraft,isPrerelease,url,assets
gh release download v0.3.0 --repo $Repo --dir reports/v030-stable/github-downloads --pattern 'portsweep-0.3.0*' --pattern SHA256SUMS
Get-ChildItem -LiteralPath reports/v030-stable/github-downloads -File | Get-FileHash -Algorithm SHA256
```

Verify download hashes, GitHub tag's peeled SHA, and public links. Test public installations in fresh isolated core and TUI virtual environments. Run the CLI smoke battery against a disposable loopback listener, and check that unsupported platform sources report their limitations. Run a fresh pipx installation with a temporary `PIPX_HOME` and `PIPX_BIN_DIR` if pipx is available.

```powershell
$Core = Join-Path ([IO.Path]::GetTempPath()) ("portsweep-core-" + [guid]::NewGuid())
$Tui = Join-Path ([IO.Path]::GetTempPath()) ("portsweep-tui-" + [guid]::NewGuid())
python -m venv $Core
python -m venv $Tui
& "$Core/Scripts/python.exe" -m pip --isolated install --index-url https://pypi.org/simple 'portsweep==0.3.0'
& "$Tui/Scripts/python.exe" -m pip --isolated install --index-url https://pypi.org/simple 'portsweep[tui]==0.3.0'
& "$Core/Scripts/portsweep.exe" --version
& "$Core/Scripts/portsweep.exe" doctor
& "$Core/Scripts/portsweep.exe" system --memory --json
& "$Tui/Scripts/portsweep.exe" --version
& "$Tui/Scripts/portsweep.exe" top --help
python tools/smoke_wheel.py --wheel (Join-Path $Downloaded 'portsweep-0.3.0-py3-none-any.whl')
python tools/smoke_wheel.py --tui --wheel (Join-Path $Downloaded 'portsweep-0.3.0-py3-none-any.whl')
```

On Linux or macOS use `bin/python` and `bin/portsweep` inside the temporary virtual environments. After the smoke checks, remove only the disposable environments and directories you created. Verify v0.1.0 and v0.2.0 remain available at their original tags and PyPI checksums. Update published-channel documentation in a separately approved follow-up without changing the release tag.

## Incident response

Stop the pending deployment if any approval, source, CI, or hash check fails. If publication has started, check GitHub job state and the PyPI JSON endpoint for a partial upload. Save the exact run link, approved and observed hashes, tag and source SHA privately. Contact the owner, use [the security policy](../../SECURITY.md) for sensitive findings, and leave the original release refs available for investigation. Get owner approval before yanking a faulty release or deploying a corrected new version. A published filename remains reserved. Never force a replacement tag or try to overwrite the defective version. [PyPI yanking](https://docs.pypi.org/project-management/yanking/)
