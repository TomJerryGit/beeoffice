#requires -Version 5.1
<#
.SYNOPSIS
  Push the current committed branch/tag, then optionally create/update the GitHub release.

.DESCRIPTION
  - Refuses to run on a dirty worktree unless -AllowDirty is supplied.
  - Pushes only when the remote ref is missing or different.
  - Never force-pushes; a remote tag pointing elsewhere is an error.
  - Retries transient network failures.
  - -Release creates the release (if missing) and runs the release upload script.
  - -DryRun only prints the plan; it performs no network calls and no release changes.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\tools\push_release.ps1 -DryRun

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\tools\push_release.ps1 -Release
#>
[CmdletBinding()]
param(
    [string]$Tag = "",
    [string]$Branch = "",
    [string]$Repo = "",
    [switch]$Release,
    [switch]$DryRun,
    [switch]$AllowDirty,
    [int]$Attempts = 5
)

$ErrorActionPreference = "Continue"

function Write-Info([string]$Message) {
    Write-Host "[push] $Message" -ForegroundColor Cyan
}

function Write-Warn([string]$Message) {
    Write-Host "[warn] $Message" -ForegroundColor Yellow
}

function Fail([string]$Message) {
    Write-Host "[error] $Message" -ForegroundColor Red
    exit 1
}

function Run-Git([string[]]$Arguments, [switch]$AllowFailure) {
    & git @Arguments
    if ($LASTEXITCODE -ne 0 -and -not $AllowFailure) {
        throw "git $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
    }
    return $LASTEXITCODE
}

function Get-Remote-Ref([string]$Kind, [string]$Name) {
    $output = & git ls-remote "--$Kind" origin $Name 2>$null
    if ($LASTEXITCODE -ne 0) {
        return $null
    }
    return ($output | Select-Object -First 1)
}

function Push-Ref([string]$Ref) {
    for ($i = 1; $i -le $Attempts; $i++) {
        Write-Info "pushing $Ref (attempt $i/$Attempts)"
        & git -c http.version=HTTP/1.1 push origin $Ref
        if ($LASTEXITCODE -eq 0) {
            Write-Info "pushed $Ref"
            return $true
        }
        if ($i -lt $Attempts) {
            $delay = [Math]::Min(30, 5 * $i)
            Write-Warn "push failed; retrying in $delay s"
            Start-Sleep -Seconds $delay
        }
    }
    return $false
}

$rootOutput = & git rev-parse --show-toplevel 2>$null
if ($LASTEXITCODE -ne 0 -or -not $rootOutput) {
    Fail "not inside a git worktree"
}
$Root = ($rootOutput | Select-Object -First 1).Trim()
Set-Location -LiteralPath $Root

if (-not $Branch) {
    $Branch = (& git rev-parse --abbrev-ref HEAD).Trim()
}
if (-not $Tag) {
    $Tag = (& git describe --tags --exact-match 2>$null | Select-Object -First 1)
    if (-not $Tag) {
        Fail "HEAD has no exact tag; pass -Tag vX.Y.Z-beta"
    }
    $Tag = $Tag.Trim()
}

if (-not $Repo) {
    $origin = (& git remote get-url origin 2>$null | Select-Object -First 1)
    if (-not $origin) {
        Fail "origin remote is not configured"
    }
    $origin = $origin.Trim()
    if ($origin -match 'github\.com[:/](?<owner>[^/]+)/(?<repo>[^/]+?)(?:\.git)?$') {
        $Repo = "$($Matches['owner'])/$($Matches['repo'])"
    } else {
        Fail "cannot derive GitHub repo from origin: $origin"
    }
}

$Head = (& git rev-parse HEAD).Trim()
$TagCommit = (& git rev-list -n 1 $Tag 2>$null | Select-Object -First 1)
if (-not $TagCommit) {
    Fail "tag not found locally: $Tag"
}
$TagCommit = $TagCommit.Trim()
if ($TagCommit -ne $Head) {
    Write-Warn "tag $Tag points to $TagCommit, HEAD is $Head; the tag, not HEAD, will be pushed"
}

$Status = (& git status --porcelain --untracked-files=no)
if ($Status -and -not $AllowDirty) {
    Fail "worktree has uncommitted changes; commit or use -AllowDirty (uncommitted files are not pushed)"
}
if ($Status) {
    Write-Warn "worktree is dirty; continuing because -AllowDirty was supplied"
}

$Version = $Tag -replace '^v', '' -replace '-.*$', ''
$Notes = Join-Path $Root ("docs\release-notes-v{0}.md" -f $Version)
$AssetDir = Join-Path $Root ("release-archive\{0}" -f $Tag)
$UploadScript = Join-Path $AssetDir "upload-assets.ps1"

Write-Info "repo:   $Repo"
Write-Info "branch: $Branch"
Write-Info "tag:    $Tag"
Write-Info "commit: $Head"
Write-Info "notes:  $Notes"

if ($DryRun) {
    Write-Info "dry run: no network calls and no release changes"
    Write-Info "would push branch only if remote differs"
    Write-Info "would push tag only if remote tag is missing"
    if ($Release) {
        Write-Info "would create release $Tag if missing"
        if (Test-Path -LiteralPath $Notes) {
            Write-Info "release notes found"
        } else {
            Write-Warn "release notes missing: $Notes"
        }
        if (Test-Path -LiteralPath $UploadScript) {
            Write-Info "would run $UploadScript"
        } else {
            Write-Warn "upload script missing: $UploadScript"
        }
    }
    exit 0
}

# ---- branch ----
$localBranch = (& git rev-parse $Branch).Trim()
$remoteBranchLine = Get-Remote-Ref "heads" $Branch
if (-not $remoteBranchLine) {
    if (-not (Push-Ref $Branch)) {
        Fail "could not push branch $Branch"
    }
} else {
    $remoteBranch = ($remoteBranchLine -split '\s+')[0]
    if ($remoteBranch -ne $localBranch) {
        if (-not (Push-Ref $Branch)) {
            Fail "could not push branch $Branch"
        }
    } else {
        Write-Info "branch already up to date on origin"
    }
}

# ---- tag ----
$remoteTagLine = Get-Remote-Ref "tags" "$Tag^{}"
if (-not $remoteTagLine) {
    $remoteTagLine = Get-Remote-Ref "tags" $Tag
}
if (-not $remoteTagLine) {
    if (-not (Push-Ref $Tag)) {
        Fail "could not push tag $Tag"
    }
} else {
    $remoteTagCommit = ($remoteTagLine -split '\s+')[0]
    if ($remoteTagCommit -ne $TagCommit) {
        Fail "remote tag $Tag points to $remoteTagCommit, expected $TagCommit; refusing to force"
    }
    Write-Info "tag already exists on origin"
}

# Verify the tag is really visible remotely before creating a release.
$finalTagLine = Get-Remote-Ref "tags" $Tag
if (-not $finalTagLine) {
    Fail "tag $Tag is not visible on origin yet; not creating a release"
}

if (-not $Release) {
    Write-Info "done (branch/tag only)"
    exit 0
}

# ---- release ----
$gh = Get-Command gh -ErrorAction SilentlyContinue
if (-not $gh) {
    Fail "gh CLI not found; install it or use -Release only when gh is available"
}
if (-not (Test-Path -LiteralPath $Notes)) {
    Fail "release notes missing: $Notes"
}

$releaseJson = & gh release view $Tag --repo $Repo --json isDraft,isPrerelease 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Info "creating release $Tag"
    & gh release create $Tag `
        --repo $Repo `
        --verify-tag `
        --title "BeeOffice $Version R2 Beta (Unsigned)" `
        --notes-file $Notes `
        --prerelease
    if ($LASTEXITCODE -ne 0) {
        Fail "gh release create failed"
    }
} else {
    Write-Info "release already exists"
}

if (-not (Test-Path -LiteralPath $UploadScript)) {
    Fail "upload script missing: $UploadScript"
}
Write-Info "uploading release assets"
& powershell -NoProfile -ExecutionPolicy Bypass -File $UploadScript
if ($LASTEXITCODE -ne 0) {
    Fail "asset upload failed; rerun the command to resume"
}

Write-Info "all done"
exit 0
