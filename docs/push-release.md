# 发布推送工具

脚本：`tools/push_release.ps1`

## 用法

```powershell
# 只检查计划，不发网络请求
powershell -ExecutionPolicy Bypass -File .\tools\push_release.ps1 -DryRun -Release

# 推送分支 + tag
powershell -ExecutionPolicy Bypass -File .\tools\push_release.ps1

# 推送分支 + tag，并在 tag 可见后创建 Release、上传附件
powershell -ExecutionPolicy Bypass -File .\tools\push_release.ps1 -Release
```

## 行为

- 拒绝脏工作区（`-AllowDirty` 可覆盖）；
- 只推 remote 缺失或不同的 ref，不 force；
- remote tag 指向其他 commit 时直接失败；
- 网络失败自动重试（默认 5 次，递增等待）；
- `-Release` 会先确认 tag 在远端可见，再：
  - `gh release create --verify-tag --prerelease`（若 Release 不存在）；
  - 调用 `release-archive/<tag>/upload-assets.ps1` 补传缺失资产；
- `-DryRun` 不访问网络、不修改 Release。

## 前置

- `gh auth status` 已登录（keyring 或 `GH_TOKEN`）；
- 当前提交已打 tag；或显式传 `-Tag vX.Y.Z-beta`；
- `docs/release-notes-v<version>.md` 和 `release-archive/<tag>/upload-assets.ps1` 存在（`-Release` 时）。

## 示例：5.10.3

```powershell
cd D:\beeofficeV\_ptmp\s4
powershell -ExecutionPolicy Bypass -File .\tools\push_release.ps1 `
  -Tag v5.10.3-beta -Release
```
