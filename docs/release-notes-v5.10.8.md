# BeeOffice v5.10.8 Beta 发布说明（Unsigned Community Preview）

- 发布日期：2026-12-16
- 代码基线：`release/5.10`；本次构建版本 **5.10.8**
- 定位：**R2 Beta / Unsigned 社区预览**，不是稳定版/GM/LTS
- 签名状态：未签名（无 Authenticode 证书预算；接受风险，请校验 sha256）

## 本版性质：维护 / 发布收尾版

- 本版**不包含新的功能或缺陷修复**；应用代码与 v5.10.7-beta 相同，仅版本号、
  CI/发布流程、归档文档与发布配置变化。
- v5.10.7-beta 已恢复的 `beecmd` 0.5.0、GUI、安装器与独立 CLI ZIP 在本版继续提供。
  已安装 5.10.7-beta 且不关心发布文档/CI 证据更新的用户可以不升级。
- 本版把 5.10.7 发布后的 CI 与文档收尾纳入正式 tag。

## 本版改动

### CI / 发布验证

- tag 构建独立 `beecmd.exe` 后执行 `--version`/`--help` 启动冒烟，避免把“打包成功”
  当成“可启动”。
- `windows-install-smoke` 增加独立的 `beecmd release asset smoke` job：从发布页下载
  `beecmd` ZIP、校验 SHA-256，运行 `--version`、`--help`、CSV→XLSX、`info` 与
  Markdown→`.beshow`。
- 安装/卸载 smoke 和 beecmd 资产 smoke 在下载前等待发布资产出现（最多 15 分钟），
  修复 release `published` 与资产上传之间的竞态。

### 文档 / 归档

- 远端 `main` 在 v5.8.58 之后的 5.8.59 线归档（归档提交 `28d427c`，保留全部历史；
  归档前 tip `b57d676` 是 `release/5.10` 的祖先），并开启只读保护。
- 早期 v5.2.3 审计线单独保留为 tag `legacy/main-5.2.3-audit`（以及本地分支
  `legacy/main-5.2.3-line`）。
- README、`docs/TAGS.md`、`docs/known-limitations.md`、产品定位与迁移核对等文档已按
  归档后的 `main` / v5.2.3 状态更新。

## 验证

- 本次 5.10.8 本地全量回归（Windows 10 / Python 3.11.9 / PySide6 6.12.0）：
  **1924 passed, 3 skipped**，pytest 退出码 0（343.46s），全仓行覆盖率 68.50%
  （核心模块 100%，下限 65%）。
- 5.10.7-beta 发布后的 `beecmd` 发布资产冒烟、发布线测试、Windows Server 安装/卸载冒烟
  均已通过；本版 tag 由官方 tag-release 流水线重建并再次执行 `release_check`。
- 发布流水线同时检查 zip、安装器、beecmd ZIP、SHA-256、SBOM、Release Notes 与许可文件；
  CI 构建后的校验和见发布页 `SHA256SUMS` / `RELEASE-MANIFEST.txt`。

## 验证豁免 / 未验证项

> 以下资源无法提供，按已知风险接受；本版只能作为 **Unsigned Community
> Preview** 发布，不得称为稳定版/正式版/LTS。

- **未做 Windows 10/11 干净机安装验收**：安装/升级/卸载/回滚未验证。
- **Windows 11 未验证**：本项目以 Windows 10 环境为主。
- **72h soak / 真实网盘/局域网 / 50–100 份真实语料**：无法提供，未验证。
- **外部 Beta（≥20 人）**：尚未完成。
- **Windows Authenticode 签名**：无预算，不做；Unsigned 已接受。
- **独立 beecmd.exe**：本版由 CI 资产冒烟验证；普通 Windows 上的首次人工启动验收仍建议进行。
  其版本号（0.5.0）独立于应用版本（5.10.8）。
- 插件仍无沙箱；Ed25519 签名可选未做。

详见 [验证豁免](validation-waiver-2026-12-01.md) 与
[已知限制](known-limitations.md)。

## 已知限制 / 发布状态

- **本版按 Unsigned 分发**：`BeeOffice-Setup-v5.10.8.exe`、`BeeOffice.exe` 与
  `beecmd.exe` 均为 `NotSigned`。Windows SmartScreen/浏览器可能提示“未知发布者”；
  请用发布页的 `SHA256SUMS` / 各 `.sha256` 校验下载包，并只从可信渠道获取。
- 发布工作流包含 Windows release asset smoke；其结果在 Actions 中留痕。
- 蜜演（QtWebEngine）在受限桌面会话中可能不可用；创建前会子进程探测，失败时提示。
- 插件仍无沙箱；详细边界见 `docs/known-limitations.md`。

## 升级与回滚

- 覆盖安装前先备份设置与文档；本版不改文件格式或产品功能。
- 如启动失败，可回滚到上一版（5.10.7）安装包；设置文件可用备份恢复。
- 发布页同时提供 GUI zip、安装器、beecmd zip、`.sha256`/`SHA256SUMS`、SBOM 与 Release Notes。

## 相关记录

- [安全修复迁移核对](安全修复迁移核对-2026-12-16.md)
- [产品定位](产品定位-2026-12-16.md)
- [已知限制](known-limitations.md)
- [标签与分支规则](TAGS.md)
- [v5.10.7 发布说明](release-notes-v5.10.7.md)
- [独立命令行包](beecmd-独立命令行包.md)
- [beecmd PDF 工具](beecmd-PDF工具.md)
