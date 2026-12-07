#requires -Version 5.1
<#
Release provider abstraction for tools/release_tool.ps1.

Interface:
  GetRelease(Tag) -> normalized release or $null
  CreateRelease(Tag, Title, NotesPath, Prerelease, Draft)
  UpdateRelease(Release, Tag, Title, NotesPath, Prerelease)
  UploadAsset(Release, Path)
  DeleteAsset(Release, Asset)

Normalized release: Id, Tag, Url, Assets; asset: Name, Size, Digest, Id.
Providers advertise Resumable=$false because GitHub/Gitea release APIs
only accept whole-file uploads.
#>

class GitHubReleaseProvider {
    [string]$Name = "github"
    [string]$Repo
    [bool]$Resumable = $false

    GitHubReleaseProvider([string]$repo) {
        $this.Repo = $repo
    }

    [object] GetRelease([string]$Tag) {
        $json = & gh release view $Tag --repo $this.Repo --json assets,url,isDraft,isPrerelease 2>$null
        if ($LASTEXITCODE -ne 0) { return $null }
        $raw = $json | ConvertFrom-Json
        $assets = @()
        foreach ($a in @($raw.assets)) {
            if (-not $a) { continue }
            $assets += [pscustomobject]@{
                Name   = [string]$a.name
                Size   = [int64]$a.size
                Digest = [string]$a.digest
                Id     = [string]$a.id
            }
        }
        return [pscustomobject]@{
            Id           = $null
            Tag          = $Tag
            Url          = [string]$raw.url
            IsDraft      = [bool]$raw.isDraft
            IsPrerelease = [bool]$raw.isPrerelease
            Assets       = $assets
        }
    }

    [void] CreateRelease([string]$Tag, [string]$Title, [string]$NotesPath, [bool]$Prerelease, [bool]$Draft) {
        $ghArgs = @("release", "create", $Tag, "--repo", $this.Repo, "--verify-tag", "--title", $Title, "--notes-file", $NotesPath)
        if ($Prerelease) { $ghArgs += "--prerelease" }
        if ($Draft) { $ghArgs += "--draft" }
        & gh @ghArgs
        if ($LASTEXITCODE -ne 0) { throw "gh release create failed" }
    }

    [void] UpdateRelease([object]$Release, [string]$Tag, [string]$Title, [string]$NotesPath, [bool]$Prerelease) {
        $ghArgs = @("release", "edit", $Tag, "--repo", $this.Repo, "--title", $Title, "--notes-file", $NotesPath)
        if ($Prerelease) { $ghArgs += "--prerelease" }
        & gh @ghArgs
        if ($LASTEXITCODE -ne 0) { throw "gh release edit failed" }
    }

    [void] UploadAsset([object]$Release, [string]$Path) {
        & gh release upload $Release.Tag $Path --repo $this.Repo --clobber
        if ($LASTEXITCODE -ne 0) { throw "gh release upload failed: $Path" }
    }

    [void] DeleteAsset([object]$Release, [object]$Asset) {
        # gh has no per-asset delete command; --clobber replaces on upload.
    }
}

class GiteaReleaseProvider {
    [string]$Name = "gitea"
    [string]$ApiUrl
    [string]$Repo
    [string]$TokenEnv
    [string]$Python
    [string]$Helper
    [bool]$Resumable = $false

    GiteaReleaseProvider([string]$apiUrl, [string]$repo, [string]$tokenEnv, [string]$python, [string]$helper) {
        $this.ApiUrl = $apiUrl.TrimEnd("/")
        $this.Repo = $repo
        $this.TokenEnv = $tokenEnv
        $this.Python = $python
        $this.Helper = $helper
    }

    hidden [string] InvokeHelper([string[]]$Arguments) {
        $env:BEEOFFICE_GITEA_API = $this.ApiUrl
        $env:BEEOFFICE_GITEA_REPO = $this.Repo
        $env:BEEOFFICE_GITEA_TOKEN = [Environment]::GetEnvironmentVariable($this.TokenEnv)
        $output = & $this.Python $this.Helper @Arguments 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "gitea helper failed: $($Arguments -join ' ')"
        }
        return ($output -join "`n")
    }

    [object] GetRelease([string]$Tag) {
        $json = $this.InvokeHelper(@("get", "--tag", $Tag))
        if (-not $json -or $json.Trim() -eq "null") { return $null }
        return ($json | ConvertFrom-Json)
    }

    [void] CreateRelease([string]$Tag, [string]$Title, [string]$NotesPath, [bool]$Prerelease, [bool]$Draft) {
        $a = @("create", "--tag", $Tag, "--title", $Title, "--notes", $NotesPath)
        if ($Prerelease) { $a += "--prerelease" }
        if ($Draft) { $a += "--draft" }
        $this.InvokeHelper($a) | Out-Null
    }

    [void] UpdateRelease([object]$Release, [string]$Tag, [string]$Title, [string]$NotesPath, [bool]$Prerelease) {
        $a = @("update", "--id", [string]$Release.Id, "--title", $Title, "--notes", $NotesPath)
        if ($Prerelease) { $a += "--prerelease" }
        $this.InvokeHelper($a) | Out-Null
    }

    [void] UploadAsset([object]$Release, [string]$Path) {
        $this.InvokeHelper(@("upload", "--id", [string]$Release.Id, "--path", $Path)) | Out-Null
    }

    [void] DeleteAsset([object]$Release, [object]$Asset) {
        if (-not $Release.Id -or -not $Asset.Id) { return }
        $this.InvokeHelper(@("delete", "--id", [string]$Release.Id, "--asset-id", [string]$Asset.Id)) | Out-Null
    }
}

function New-ReleaseProvider([object]$Config) {
    $provider = "github"
    if ($Config.provider) { $provider = ([string]$Config.provider).ToLowerInvariant() }

    if ($provider -eq "github") {
        $repo = [string]$Config.repo
        if (-not $repo) { throw "github provider requires repo" }
        return [GitHubReleaseProvider]::new($repo)
    }

    if ($provider -eq "gitea") {
        $apiUrl = [string]$Config.apiUrl
        $repo = [string]$Config.repo
        if (-not $apiUrl) { throw "gitea provider requires apiUrl (e.g. https://host/api/v1)" }
        if (-not $repo) { throw "gitea provider requires repo (owner/name)" }
        $tokenEnv = "BEEOFFICE_GITEA_TOKEN"
        if ($Config.tokenEnv) { $tokenEnv = [string]$Config.tokenEnv }
        if (-not [Environment]::GetEnvironmentVariable($tokenEnv)) {
            throw "gitea token env is empty: $tokenEnv"
        }
        $python = "python"
        if ([Environment]::GetEnvironmentVariable("BEEOFFICE_PYTHON")) {
            $python = [Environment]::GetEnvironmentVariable("BEEOFFICE_PYTHON")
        }
        $helper = Join-Path $PSScriptRoot "gitea_release.py"
        if (-not (Test-Path -LiteralPath $helper -PathType Leaf)) {
            throw "gitea helper missing: $helper"
        }
        return [GiteaReleaseProvider]::new($apiUrl, $repo, $tokenEnv, $python, $helper)
    }

    throw "unsupported provider: $provider (expected github or gitea)"
}
