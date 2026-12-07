# Tag 触发的 GitHub Release

工作流：`.github/workflows/release-tag.yml`

## 触发

```text
push tag v*  → 构建 → 检查 → 发布 GitHub Release
```

示例：

```powershell
git tag -a v5.10.5-beta -m "BeeOffice 5.10.5"
git push origin v5.10.5-beta
```

## 前置条件

- tag 与 `beeoffice/__version__.py` 完全一致；
- 存在 `docs/release-notes-v<version>.md`；
- 依赖锁 `requirements-dev.lock` 可安装；
- `release_check.py` 通过；
- 仓库允许 Actions 创建 Release。

## 流程

1. Windows runner、Python 3.11；
2. 安装锁定依赖；
3. 校验 tag/版本/说明；
4. 快速回归 + 语法检查；
5. `beeoffice/build_release.py`；
6. 安装 Inno Setup，构建安装器；
7. `release_check.py`；
8. 组装 `release-archive/<tag>/`：
   - zip + sha
   - setup + sha
   - notes
   - SBOM
   - validation waiver
   - SHA256SUMS
   - RELEASE-MANIFEST
9. attest build provenance；
10. 创建/编辑 GitHub Release；
11. 上传全部资产。

## 产物

```text
release-archive/v5.10.5-beta/
  BeeOffice-v5.10.5-windows.zip
  BeeOffice-v5.10.5-windows.zip.sha256
  BeeOffice-Setup-v5.10.5.exe
  BeeOffice-Setup-v5.10.5.exe.sha256
  release-notes-v5.10.5.md
  cyclonedx-bom.json
  validation-waiver-2026-12-01.md
  SHA256SUMS
  RELEASE-MANIFEST.txt
```

## 限制

- 工作流只跑快速回归；全量测试仍由 `test.yml` 负责；
- 产物仍未签名（Unsigned）；
- 不执行安装/卸载/72h 验收；
- 不能替代人工确认 Release Notes；
- 重跑会编辑已有 Release 并补传资产。
