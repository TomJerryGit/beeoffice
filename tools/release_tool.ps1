#requires -Version 5.1
<#
.SYNOPSIS
  Generic, idempotent GitHub release tool for a git repository.

.DESCRIPTION
  Reads release.config.json (or -Config) and:
    1. validates the worktree, branch, tag and notes;
    2. pushes only refs that differ on origin, with retries;
    3. creates the GitHub release if missing;
    4. uploads missing/changed assets and verifies them.

  It never force-pushes. A remote tag pointing at another commit is an error.
  GitHub access is provided by the gh CLI (keyring or GH_TOKEN); the tool
  never stores a token itself.

.PARAMETER DryRun
  Print the plan; no network calls and no release changes.

.PARAMETER SkipPush
  Do not push; require the tag to already be visible on origin.

.PARAMETER SkipRelease
  Push branch/tag only.

.PARAMETER OnlyAssets
  Upload assets to an existing release; do not push or create it.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\tools\release_tool.ps1 -DryRun

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\tools\release_tool.ps1
#>
[CmdletBinding()]
param(
    [string]$Config = "",
    [string]$Tag = "",
    [string]$Branch = "",
    [switch]$DryRun,
    [switch]$SkipPush,
    [switch]$SkipRelease,
    [switch]$OnlyAssets,
    [switch]$AllowDirty,
    [switch]$UpdateRelease,
    [int]$PushAttempts = 5,
    [int]$UploadAttempts = 6
)

$ErrorActionPreference = "Continue"

function Write-Info([string]$Message) { Write-Host "[release] $Message" -ForegroundColor Cyan }
function Write-Warn([string]$Message) { Write-Host "[warn] $Message" -ForegroundColor Yellow }
function Fail([string]$Message) { Write-Host "[error] $Message" -ForegroundColor Red; exit 1 }

function Invoke-Git([string[]]$Arguments) {
    & git @Arguments
    return $LASTEXITCODE
}

function Get-Remote-Ref([string]$Kind, [string]$Name) {
    $output = & git ls-remote "--$Kind" origin $Name 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    return ($output | Select-Object -First 1)
}

function Push-Ref([string]$Ref) {
    for ($i = 1; $i -le $PushAttempts; $i++) {
        Write-Info "push $Ref (attempt $i/$PushAttempts)"
        & git -c http.version=HTTP/1.1 push origin $Ref
        if ($LASTEXITCODE -eq 0) { Write-Info "pushed $Ref"; return $true }
        if ($i -lt $PushAttempts) {
            $delay = [Math]::Min(30, 5 * $i)
            Write-Warn "push failed; retry in $delay s"
            Start-Sleep -Seconds $delay
        }
    }
    return $false
}

function Get-Release([string]$Repo, [string]$Tag) {
    $json = & gh release view $Tag --repo $Repo --json assets,isDraft,isPrerelease,url 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    try { return ($json | ConvertFrom-Json) } catch { return $null }
}

function New-Release([string]$Repo, [string]$Tag, [string]$Title, [string]$Notes, [bool]$Prerelease, [bool]$Draft) {
    $ghArgs = @(
        "release", "create", $Tag,
        "--repo", $Repo,
        "--verify-tag",
        "--title", $Title,
        "--notes-file", $Notes
    )
    if ($Prerelease) { $ghArgs += "--prerelease" }
    if ($Draft) { $ghArgs += "--draft" }
    & gh @ghArgs
    return $LASTEXITCODE
}

function Update-Release([string]$Repo, [string]$Tag, [string]$Title, [string]$Notes, [bool]$Prerelease) {
    $ghArgs = @("release", "edit", $Tag, "--repo", $Repo, "--title", $Title, "--notes-file", $Notes)
    if ($Prerelease) { $ghArgs += "--prerelease" }
    & gh @ghArgs
    return $LASTEXITCODE
}

function Get-LocalSha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Upload-Asset([string]$Repo, [string]$Tag, [string]$Path) {
    for ($i = 1; $i -le $UploadAttempts; $i++) {
        Write-Info "upload $(Split-Path -Leaf $Path) (attempt $i/$UploadAttempts)"
        & gh release upload $Tag $Path --repo $Repo --clobber
        if ($LASTEXITCODE -eq 0) { return $true }
        if ($i -lt $UploadAttempts) {
            $delay = [Math]::Min(60, 10 * $i)
            Write-Warn "upload failed; retry in $delay s"
            Start-Sleep -Seconds $delay
        }
    }
    return $false
}

$rootOutput = & git rev-parse --show-toplevel 2>$null
if ($LASTEXITCODE -ne 0 -or -not $rootOutput) { Fail "not inside a git worktree" }
$Root = ($rootOutput | Select-Object -First 1).Trim()
Set-Location -LiteralPath $Root

if (-not $Config) { $Config = Join-Path $Root "release.config.json" }
if (-not (Test-Path -LiteralPath $Config -PathType Leaf)) {
    Fail "config not found: $Config (create release.config.json or pass -Config)"
}
try {
    $cfg = Get-Content -LiteralPath $Config -Raw -Encoding UTF8 | ConvertFrom-Json
} catch {
    Fail "invalid JSON config: $Config"
}

$RemoteName = "origin"
if ($cfg.remote) { $RemoteName = [string]$cfg.remote }

if (-not $Branch) {
    if ($cfg.branch) { $Branch = [string]$cfg.branch }
    else { $Branch = (& git rev-parse --abbrev-ref HEAD).Trim() }
}
if (-not $Tag) {
    if ($cfg.tag) { $Tag = [string]$cfg.tag }
    else {
        $Tag = (& git describe --tags --exact-match 2>$null | Select-Object -First 1)
        if (-not $Tag) { Fail "no tag configured and HEAD has no exact tag" }
        $Tag = $Tag.Trim()
    }
}

$Repo = ""
if ($cfg.repo) { $Repo = [string]$cfg.repo }
else {
    $origin = (& git remote get-url $RemoteName 2>$null | Select-Object -First 1)
    if ($origin -and $origin -match 'github\.com[:/](?<owner>[^/]+)/(?<repo>[^/]+?)(?:\.git)?$') {
        $Repo = "$($Matches['owner'])/$($Matches['repo'])"
    } else {
        Fail "cannot derive GitHub repo from $RemoteName; set repo in config"
    }
}

$providersPath = Join-Path $Root "tools\release_providers.ps1"
if (-not (Test-Path -LiteralPath $providersPath -PathType Leaf)) {
    Fail "provider module missing: $providersPath"
}
. $providersPath
$cfg | Add-Member -NotePropertyName repo -NotePropertyValue $Repo -Force
try {
    $provider = New-ReleaseProvider $cfg
} catch {
    Fail $_.Exception.Message
}
Write-Info "provider: $($provider.Name) (resumable=$($provider.Resumable))"
if ($provider.Name -eq "github" -and -not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Fail "gh CLI not found"
}

$Head = (& git rev-parse HEAD).Trim()
$TagCommit = (& git rev-list -n 1 $Tag 2>$null | Select-Object -First 1)
if (-not $TagCommit) { Fail "tag not found locally: $Tag" }
$TagCommit = $TagCommit.Trim()

$Version = $Tag -replace '^v', '' -replace '-.*$', ''
$NotesTemplate = "docs/release-notes-v{version}.md"
if ($cfg.notes) { $NotesTemplate = [string]$cfg.notes }
$Notes = $NotesTemplate.Replace("{version}", $Version).Replace("{tag}", $Tag)
if (-not [System.IO.Path]::IsPathRooted($Notes)) { $Notes = Join-Path $Root $Notes }

$AssetsTemplate = "release-archive/{tag}"
if ($cfg.assetsDir) { $AssetsTemplate = [string]$cfg.assetsDir }
$AssetsDir = $AssetsTemplate.Replace("{version}", $Version).Replace("{tag}", $Tag)
if (-not [System.IO.Path]::IsPathRooted($AssetsDir)) { $AssetsDir = Join-Path $Root $AssetsDir }

$TitleTemplate = "{repo} {version}"
if ($cfg.title) { $TitleTemplate = [string]$cfg.title }
$Title = $TitleTemplate.Replace("{repo}", $Repo).Replace("{version}", $Version).Replace("{tag}", $Tag)

$Prerelease = $true
if ($null -ne $cfg.prerelease) { $Prerelease = [bool]$cfg.prerelease }
$Draft = $false
if ($null -ne $cfg.draft) { $Draft = [bool]$cfg.draft }

$Status = (& git status --porcelain --untracked-files=no)
if ($Status -and -not $AllowDirty) {
    Fail "worktree has uncommitted tracked changes; commit or use -AllowDirty"
}

Write-Info "repo:    $Repo"
Write-Info "branch:  $Branch"
Write-Info "tag:     $Tag ($TagCommit)"
Write-Info "head:    $Head"
Write-Info "notes:   $Notes"
Write-Info "assets:  $AssetsDir"
Write-Info "title:   $Title"

if ($TagCommit -ne $Head) {
    Write-Warn "tag does not point at HEAD; the tag is authoritative"
}

if ($DryRun) {
    Write-Info "dry run: no network calls, no release changes"
    Write-Info "push branch/tag only if remote differs"
    Write-Info "create release if missing; upload missing/changed assets"
    if (-not (Test-Path -LiteralPath $Notes)) { Write-Warn "notes missing: $Notes" }
    if (-not (Test-Path -LiteralPath $AssetsDir)) { Write-Warn "assets dir missing: $AssetsDir" }
    exit 0
}

if (-not $SkipPush) {
    $localBranch = (& git rev-parse $Branch).Trim()
    $remoteBranchLine = Get-Remote-Ref "heads" $Branch
    if (-not $remoteBranchLine) {
        if (-not (Push-Ref $Branch)) { Fail "could not push branch $Branch" }
    } else {
        $remoteBranch = ($remoteBranchLine -split '\s+')[0]
        if ($remoteBranch -ne $localBranch) {
            if (-not (Push-Ref $Branch)) { Fail "could not push branch $Branch" }
        } else {
            Write-Info "branch already up to date"
        }
    }

    $remoteTagLine = Get-Remote-Ref "tags" "$Tag^{}"
    if (-not $remoteTagLine) { $remoteTagLine = Get-Remote-Ref "tags" $Tag }
    if (-not $remoteTagLine) {
        if (-not (Push-Ref $Tag)) { Fail "could not push tag $Tag" }
    } else {
        $remoteTagCommit = ($remoteTagLine -split '\s+')[0]
        if ($remoteTagCommit -ne $TagCommit) {
            Fail "remote tag points at $remoteTagCommit, expected $TagCommit; refusing to force"
        }
        Write-Info "tag already exists on origin"
    }
} else {
    Write-Info "SkipPush: not pushing refs"
}

$finalTagLine = Get-Remote-Ref "tags" $Tag
if (-not $finalTagLine) { Fail "tag $Tag is not visible on origin yet" }

if ($SkipRelease -or $OnlyAssets) {
    Write-Info "SkipRelease/OnlyAssets: release creation skipped"
} else {
    if (-not (Test-Path -LiteralPath $Notes)) { Fail "release notes missing: $Notes" }
    $release = $provider.GetRelease($Tag)
    if (-not $release) {
        Write-Info "creating release $Tag"
        try {
            $provider.CreateRelease($Tag, $Title, $Notes, $Prerelease, $Draft)
        } catch {
            Fail $_.Exception.Message
        }
    } else {
        Write-Info "release exists: $($release.Url)"
        if ($UpdateRelease) {
            try {
                $provider.UpdateRelease($release, $Tag, $Title, $Notes, $Prerelease)
            } catch {
                Fail $_.Exception.Message
            }
        }
    }
}

$release = $provider.GetRelease($Tag)
if (-not $release) { Fail "release not found after create" }

$existing = @{}
foreach ($asset in @($release.assets)) {
    if ($asset -and $asset.name) { $existing[[string]$asset.name] = $asset }
}

if (-not (Test-Path -LiteralPath $AssetsDir -PathType Container)) {
    Fail "assets dir missing: $AssetsDir"
}

$exclude = @()
if ($cfg.exclude) { $exclude = @($cfg.exclude) }
$files = Get-ChildItem -LiteralPath $AssetsDir -File | Where-Object { $exclude -notcontains $_.Name }

# Optional S3/R2/MinIO mirror. Upload assets first, write S3-LINKS.md, then
# let the release provider upload the same files plus the links file.
if ($cfg.s3) {
    $s3 = $cfg.s3
    $endpoint = [string]$s3.endpoint
    if (-not $endpoint) { $endpoint = [Environment]::GetEnvironmentVariable("BEEOFFICE_S3_ENDPOINT") }
    $bucket = [string]$s3.bucket
    $region = [string]$s3.region
    if (-not $region) { $region = "us-east-1" }
    $prefix = [string]$s3.prefix
    if (-not $prefix) { $prefix = "releases/$Tag/" }
    $prefix = $prefix.TrimStart("/")
    if (-not $prefix.EndsWith("/")) { $prefix += "/" }
    $publicBase = [string]$s3.publicBaseUrl
    if (-not $publicBase) { $publicBase = "$($endpoint.TrimEnd('/'))/$bucket/$prefix" }
    $partSize = 16
    if ($s3.partSizeMB) { $partSize = [int]$s3.partSizeMB }
    $python = "python"
    if ($s3.python) { $python = [string]$s3.python }
    if ([Environment]::GetEnvironmentVariable("BEEOFFICE_PYTHON")) {
        $python = [Environment]::GetEnvironmentVariable("BEEOFFICE_PYTHON")
    }
    $s3Helper = Join-Path $Root "tools\s3_multipart.py"
    if (-not $endpoint -or -not $bucket) { Fail "s3 config requires endpoint and bucket" }
    if (-not (Test-Path -LiteralPath $s3Helper -PathType Leaf)) { Fail "s3 helper missing: $s3Helper" }
    $stateDir = Join-Path $Root ("release-archive\.s3-state\{0}" -f $Tag)
    New-Item -ItemType Directory -Force -Path $stateDir | Out-Null
    $linkLines = @("# S3 mirror for $Tag", "")
    $mirrored = @()
    foreach ($file in $files) {
        if ($file.Name -in @("upload-assets.ps1", "S3-LINKS.md")) { continue }
        $key = $prefix + $file.Name
        $state = Join-Path $stateDir ($file.Name + ".json")
        Write-Info "s3 upload $($file.Name)"
        & $python $s3Helper `
            --endpoint $endpoint --region $region `
            upload --file $file.FullName --bucket $bucket --key $key `
            --state $state --part-size-mb $partSize
        if ($LASTEXITCODE -ne 0) { Fail "s3 upload failed: $($file.Name)" }
        $url = $publicBase.TrimEnd("/") + "/" + [Uri]::EscapeDataString($file.Name)
        $linkLines += "- [$($file.Name)]($url)"
        $mirrored += $file.Name
    }
    $linkPath = Join-Path $AssetsDir "S3-LINKS.md"
    Set-Content -LiteralPath $linkPath -Value ($linkLines -join "`n") -Encoding UTF8
    Write-Info "s3 mirror complete: $($mirrored.Count) file(s)"
    if ($s3.replaceReleaseAssets) {
        $files = Get-ChildItem -LiteralPath $AssetsDir -File |
            Where-Object { $exclude -notcontains $_.Name -and $mirrored -notcontains $_.Name }
    } else {
        $files = Get-ChildItem -LiteralPath $AssetsDir -File |
            Where-Object { $exclude -notcontains $_.Name }
    }
}

$missing = 0
foreach ($file in $files) {
    $asset = $existing[$file.Name]
    if ($asset) {
        $same = $false
        if ($asset.digest -and $asset.digest -match '^sha256:(?<hash>[0-9a-fA-F]+)$') {
            $local = Get-LocalSha256 $file.FullName
            $same = ($local -eq $Matches['hash'].ToLowerInvariant())
        } else {
            $same = ([int64]$asset.size -eq $file.Length)
        }
        if ($same) {
            Write-Info "asset up to date: $($file.Name)"
            continue
        }
        Write-Warn "asset changed, re-uploading: $($file.Name)"
        try { $provider.DeleteAsset($release, $asset) } catch { Write-Warn "delete old asset failed: $($_.Exception.Message)" }
    }
    $ok = $false
    for ($i = 1; $i -le $UploadAttempts; $i++) {
        Write-Info "upload $($file.Name) (attempt $i/$UploadAttempts)"
        try {
            $provider.UploadAsset($release, $file.FullName)
            $ok = $true
            break
        } catch {
            if ($i -lt $UploadAttempts) {
                $delay = [Math]::Min(60, 10 * $i)
                Write-Warn "upload failed; retry in $delay s"
                Start-Sleep -Seconds $delay
            }
        }
    }
    if (-not $ok) {
        Write-Warn "upload failed: $($file.Name)"
        $missing++
    }
}

if ($missing -gt 0) { Fail "$missing asset(s) failed to upload; rerun to resume" }

$final = $provider.GetRelease($Tag)
$present = @{}
foreach ($asset in @($final.assets)) { if ($asset.name) { $present[[string]$asset.name] = $true } }
$absent = @($files | Where-Object { -not $present.ContainsKey($_.Name) } | ForEach-Object { $_.Name })
if ($absent.Count -gt 0) { Fail "assets missing after upload: $($absent -join ', ')" }

Write-Info "release complete: $($final.url)"
exit 0
