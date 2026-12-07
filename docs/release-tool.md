# 通用 Git 发布工具

脚本：`tools/release_tool.ps1`  
配置：`release.config.json`

## 能力

- 读取配置后自动：
  - 校验工作区、分支、tag、release notes；
  - 只推送远端缺失或不同的 ref，不 force；
  - 远端 tag 指向别的 commit 时拒绝；
  - 创建 GitHub Release（不存在时）；
  - 按 SHA-256/size 对比资产，只补传缺失或变化的文件；
  - 上传重试、失败后重跑可续传；
  - 全部完成后再次查询 Release，确认资产齐全。
- 支持 `-DryRun`、`-SkipPush`、`-SkipRelease`、`-OnlyAssets`、`-UpdateRelease`、`-AllowDirty`。

## Provider

### GitHub

```json
{
  "provider": "github",
  "repo": "owner/repo"
}
```

依赖 `gh auth status` 或 `GH_TOKEN`。

### Gitea

```json
{
  "provider": "gitea",
  "apiUrl": "https://gitea.example.com/api/v1",
  "repo": "owner/repo",
  "tokenEnv": "BEEOFFICE_GITEA_TOKEN"
}
```

```powershell
$env:BEEOFFICE_GITEA_TOKEN = "your-token"
```

Gitea 的 HTTP/多部分上传由 `tools/gitea_release.py` 完成（PowerShell 5.1
没有 `-Form`）；`BEEOFFICE_PYTHON` 可指定 Python 解释器，默认 `python`。

### 能力

当前两个 provider 都是 **whole-file upload**：

- GitHub / Gitea 的 release API 不支持按字节断点续传；
- 上传失败只能整文件重试；
- 真正续传需要 S3/R2 multipart 或 tus。

## S3/R2/MinIO 镜像

在配置里加 `s3` 后，工具会先把资产分片上传到对象存储，生成
`S3-LINKS.md`，再交给 Release provider。

```json
{
  "provider": "github",
  "repo": "owner/repo",
  "s3": {
    "endpoint": "http://127.0.0.1:9000",
    "bucket": "beeoffice-release-test",
    "region": "us-east-1",
    "prefix": "releases/{tag}/",
    "partSizeMB": 5,
    "publicBaseUrl": "http://127.0.0.1:9000/beeoffice-release-test/releases/v5.10.4/",
    "replaceReleaseAssets": false
  }
}
```

- 默认 **镜像模式**：S3 和 Release 都保留资产；
- `replaceReleaseAssets: true`：S3 已上传的大文件不再传给 Release，
  只上传 `S3-LINKS.md` 和其余小文件；
- 状态文件在 `release-archive/.s3-state/<tag>/`，支持断点续传；
- 需要 `pip install boto3` 和 S3 凭据：
  `BEEOFFICE_S3_ACCESS_KEY` / `BEEOFFICE_S3_SECRET_KEY`。

## 配置

```json
{
  "repo": "TomJerryGit/beeoffice",
  "remote": "origin",
  "branch": "release/5.10",
  "tag": "v5.10.4-beta",
  "title": "BeeOffice {version} R2 Beta (Unsigned)",
  "notes": "docs/release-notes-v{version}.md",
  "assetsDir": "release-archive/{tag}",
  "prerelease": true,
  "exclude": ["upload-assets.ps1"]
}
```

可用占位符：`{version}`、`{tag}`、`{repo}`。  
`repo` 可省略，脚本会从 `origin` 推导 GitHub 仓库。  
`tag` 可省略，默认取 HEAD 上的精确 tag。

## 用法

```powershell
# 只看计划，不访问网络
powershell -ExecutionPolicy Bypass -File .\tools\release_tool.ps1 -DryRun

# 推送分支/tag + 创建 Release + 补传资产
powershell -ExecutionPolicy Bypass -File .\tools\release_tool.ps1

# 只补资产
powershell -ExecutionPolicy Bypass -File .\tools\release_tool.ps1 -OnlyAssets

# 只推送，不建 Release
powershell -ExecutionPolicy Bypass -File .\tools\release_tool.ps1 -SkipRelease

# 更新已有 Release 的标题/说明
powershell -ExecutionPolicy Bypass -File .\tools\release_tool.ps1 -UpdateRelease
```

## 前置

- 已安装 `gh` 并 `gh auth status` 成功；
- 当前提交已打 tag，或配置里写死 `tag`；
- Release notes 和资产目录存在；
- 资产文件名不要重复；`exclude` 里的文件不会上传。

## 边界

- 目前只支持 **GitHub**；GitLab/Gitea 需要另加 provider。
- 不能绕过代理、DNS、TLS 或 GitHub 限速。
- 大文件仍是单次 API 上传，失败后靠重试/续传；不支持分片上传。
- 不要在配置里写 token；使用 `gh` keyring 或 `GH_TOKEN`。
