# BeeOffice v5.10.7 Beta 发布说明（Unsigned Community Preview）

- 发布日期：2026-12-16
- 代码基线：`release/5.10`；本次构建版本 **5.10.7**
- 定位：**R2 Beta / Unsigned 社区预览**，不是稳定版/GM/LTS
- 签名状态：未签名（无 Authenticode 证书预算；接受风险，请校验 sha256）

## 本版重点

### 1. 恢复 `beecmd` 命令行（独立版本 0.5.0）

源码入口：`python -m beeoffice.beecmd`；同时提供独立 `beecmd.exe` 附件
`BeeOffice-beecmd-v0.5.0-windows.zip`。

- 表格：`convert`（xlsx/xls/csv/json/md/html 互转）、`merge` 多表汇总、
  `verify` 逐格对比、`clean` 表格清洗、`info`
- 演示：Markdown / PPTX → `.beshow`（PPTX 导入会报告损失清单）
- AI：`ai summarize|polish|keywords|continue|extract|outline`（OpenAI 兼容端点；
  本地 Ollama 无需 Key）
- PDF：`pdf-merge`、`pdf-split`、`pdf-extract`、`pdf-delete`、`pdf-encrypt`、
  `pdf-watermark`、`pdf-text`、`pdf-images`（运行时 pypdf 栈）
- 批量：`batch jobs.json --audit audit.jsonl`；审计流水对 API Key/密码/token 脱敏

**边界**：独立 `beecmd.exe` 显式排除 PySide6，因此不包含 `md → docx/pdf`；
源码环境可用 `md → docx`（需 PySide6）和 `md → pdf`（还需可选依赖 WeasyPrint）。
PDF 工具、表格、批处理、`.beshow` 与 AI 路径不依赖 Qt。

### 2. 质量整改

- 测试工作流只对唯一发布线 `release/5.10` 的 push 运行；GitHub-hosted 安装改为
  `requirements-dev.lock`（`--require-hashes`）；full job 失败即阻塞。
- 覆盖率门槛：核心模块 100% + 全仓行覆盖率下限 65%；全量测试进程退出码作为崩溃门禁
  （本轮退出码 0）。
- 修复 WebDAV `modified` 的 RFC 1123 HTTP 日期解析，避免同步把 mtime 恒当成 0 而漏检
  同尺寸远端变化；补带时区/无时区回归测试。
- 补齐权限收紧失败、覆盖率门槛等测试；核心模块 100% 门槛恢复通过。
- 发布构建将 `LICENSE`、`THIRD_PARTY_NOTICES.md`、`PRIVACY.md` 与 `licenses/`
  （LGPL-3.0 / GPL-3.0 / Qt-NOTICE）复制进包；`release_check` 校验许可文件并拒绝
  含 PyMuPDF（AGPL，仅测试依赖）的 ZIP。
- README 版本徽章 **5.4.2 → 5.10.7**；修正“运行时依赖 PyMuPDF/AGPL”的过期说明，
  明确运行时 PDF 为 pypdf + pypdfium2 + reportlab。
- 修复 `tools/build_cli.py` 作为独立脚本执行时的导入路径：启动时把仓库根加入
  `sys.path`，使 tag 触发的 CI 可以直接构建独立 `beecmd.exe`；PyInstaller 仍显式使用
  `--paths ROOT`。

### 3. 文档与定位

- README 与 `docs/产品定位-2026-12-16.md` 明确：BeeOffice 是本地优先的个人与小团队
  文档工具，不是 WPS / Microsoft Office 的替代品。
- 新增/更新 `docs/known-limitations.md`、`docs/TAGS.md`、
  `docs/安全修复迁移核对-2026-12-16.md` 与 CLI 文档。
- `main`（v5.2.3）保持冻结为 legacy 审计线（归档 tag `legacy/main-5.2.3-audit`）；
  `release/5.10` 是唯一发布线。

## 验证

- 本地全量回归（Windows 10 / Python 3.11.9 / PySide6 6.12.0）：
  **1924 passed, 3 skipped**，pytest 进程退出码 **0**（339.04s）；
  全仓行覆盖率 68.46%（核心模块 100%，门槛下限 65%）。
- 跳过项：boto3 未安装（S3 测试）、weasyprint 未安装（`md → pdf` 测试）、
  Windows 上跳过 POSIX mode 检查。
- 完整性验证结果与发布资产哈希由 CI `SHA256SUMS` 生成，本文件不预填。
- `check_syntax.py`、`security_scan.py`、`sync_version.py` 通过；
- `release_check.py` 与 `verify_release.py` 在本地 5.10.7 构建通过（Unsigned；
  安装器新鲜度、ZIP 内容与压缩包时间戳通过）；正式 tag 资产由 CI 重建并再次执行
  `release_check.py`。
- 独立 `beecmd.exe` 的 ZIP 内容、许可文件、SHA-256 与 README 已校验；源码 CLI 的
  全部自动化测试通过。
- 本机 DSH 沙箱无法运行 PyInstaller onefile 产物：解压临时目录被拒绝访问，同一沙箱
  下的最小 hello onefile 也同样失败。因此**本轮未完成独立 exe 的启动冒烟**；
  首次启动验收需在普通 Windows 环境或 CI 中完成。

## 验证豁免 / 未验证项

> 以下资源**无法提供**，按已知风险接受；本版只能作为 **Unsigned Community
> Preview** 发布，不得称为稳定版/正式版/LTS。

- **未做 Windows 10/11 干净机安装验收**：安装/升级/卸载/回滚未验证。
- **Windows 11 未验证**：本项目以 Windows 10 环境为主。
- **72h soak / 真实网盘/局域网 / 50–100 份真实语料**：无法提供，未验证。
- **外部 Beta（≥20 人）**：尚未完成。
- **Windows Authenticode 签名**：无预算，不做；Unsigned 已接受。
- **独立 beecmd.exe**：未在无 Python 的干净机器上做外部验收；其版本号独立于应用版本。
- **独立 beecmd.exe 启动冒烟**：受本机沙箱对 PyInstaller onefile 解压的限制，本轮未完成；
  ZIP/哈希/许可与源码测试已通过。
- 插件仍无沙箱；Ed25519 签名可选未做。

详见 [验证豁免](validation-waiver-2026-12-01.md) 与
[已知限制](known-limitations.md)。

## 已知限制 / 发布状态

- **本版按 Unsigned 分发**：`BeeOffice-Setup-v5.10.7.exe`、`BeeOffice.exe` 与
  `beecmd.exe` 均为 `NotSigned`。Windows SmartScreen/浏览器可能提示“未知发布者”；
  请用发布页的 `SHA256SUMS` / 各 `.sha256` 校验下载包，并只从可信渠道获取。
- **安装器由 CI 构建**：`release-archive/v5.10.7-beta/BeeOffice-Setup-v5.10.7.exe`
  由 tag 触发的 GitHub Actions 构建并上传；独立 CLI ZIP 同批构建。
- 蜜演（QtWebEngine）在受限桌面会话中可能不可用；创建前会子进程探测，失败时提示。
- 插件仍无沙箱；详细边界见 `docs/known-limitations.md`。

## 升级与回滚

- 覆盖安装前先备份设置与文档；本版不改文件格式。
- 如启动失败，可回滚到上一版（5.10.6）安装包；设置文件可用备份恢复。
- 发布页必须同时提供 GUI zip、安装器、beecmd zip、`.sha256`/`SHA256SUMS`、SBOM 与
  Release Notes。

## 相关记录

- [安全修复迁移核对](安全修复迁移核对-2026-12-16.md)
- [产品定位](产品定位-2026-12-16.md)
- [已知限制](known-limitations.md)
- [标签与分支规则](TAGS.md)
- [独立命令行包](beecmd-独立命令行包.md)
- [beecmd PDF 工具](beecmd-PDF工具.md)
