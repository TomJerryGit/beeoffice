# 🐝 蜜蜂办公 BeeOffice

> 百花寻觅，酿得甜蜜。

本地优先的中文文档工具：写作、表格、演示和 PDF 在一个桌面应用里，基于 PySide6 构建。

[![Python](https://img.shields.io/badge/Python-3.11-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010-0078D4.svg)](docs/known-limitations.md)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Version](https://img.shields.io/badge/Version-5.10.7-orange.svg)](CHANGELOG.md)
[![Status](https://img.shields.io/badge/Status-Unsigned%20Beta-red.svg)](docs/validation-waiver-2026-12-01.md)

---

## 🎯 项目定位与当前状态

**BeeOffice 是面向中文个人用户与技术型小团队的本地优先文档工具，不是 WPS / Microsoft Office 的替代品。**

- **为谁做**：个人知识工作者、开发者、教师，以及希望文档默认不出本机的小团队。
- **不做什么**：不做 Office 全量功能对标、企业协同、VBA/COM 生态，也不承诺“全格式兼容”。
- **当前发布**：`release/5.10` 是唯一发布线；当前版本 v5.10.7-beta，Unsigned Beta。
  远端 `main`（5.8.59）已归档为 legacy 线；v5.2.3 审计线另存为 tag
  `legacy/main-5.2.3-audit`，均不再发布，参见 [docs/TAGS.md](docs/TAGS.md)。
- **验证环境**：Windows 10 + Python 3.11；Windows 11 未验证。macOS/Linux 未验证，不承诺支持。
- **验证缺口**：干净机安装/升级/卸载、Win11、72 小时稳定性、真实网盘/局域网、
  50–100 份真实语料和外部 Beta 仍未完成，按
  [docs/validation-waiver-2026-12-01.md](docs/validation-waiver-2026-12-01.md) 披露。
- **命令行自动化**：`beecmd` 0.5.0 已回归 `release/5.10`；独立 `beecmd.exe` 作为单独附件发布，
  源码、命令与限制见下面的“命令行 beecmd”一节。
- **完整说明**：[docs/产品定位-2026-12-16.md](docs/产品定位-2026-12-16.md)、
  [docs/known-limitations.md](docs/known-limitations.md)、[PRIVACY.md](PRIVACY.md)。

---

## 📖 目录

- [项目定位与当前状态](#-项目定位与当前状态)
- [功能特性](#-功能特性)
- [命令行 beecmd](#-命令行-beecmd)
- [快速开始](#-快速开始)
- [测试与质量门禁](#-测试与质量门禁)
- [打包发布](#-打包发布)
- [许可证与第三方组件](#-许可证与第三方组件)
- [贡献与反馈](#-贡献与反馈)

---

## ✨ 功能特性

> 以下是能力概览，不代表每一项都已在所有环境验收。逐项边界、未验证项与规避方式
> 以 [docs/known-limitations.md](docs/known-limitations.md) 为准。

### 📝 蜜写 BeeWrite

- Markdown 编辑与实时预览
- 支持表格、代码块、任务列表等扩展语法
- 目录（TOC）自动生成
- 导出 DOCX / PDF / HTML
- 从 Word 文档导入
- **图片往返保留**：富文本 ↔ Markdown 往返时图片不丢失
  - 富文本图片自动转为 `![](path)` Markdown 语法
  - Markdown 里的 `![](path)` 切回富文本时自动重新加载
  - 从 DOCX 导入时提取内嵌图片到 `<name>_media/` 目录
  - 粘贴 / 插入的图片保存到文档同目录的 `media/`
- AI 辅助写作（续写、润色、总结、关键词提取）
- 所见即所得模式：段落格式、字符底纹、多级列表、表格可视化编辑
- 批注 / 书签 / 修订模式
- 超链接 / 交叉引用 / 数学公式 / 文本框
- 页眉页脚 / 水印 / 页码 / 页面设置
- 数据变量绑定（`{{ 数据源.字段 }}` 实时替换）

### 📊 蜜算 BeeSheet

- CSV / Excel 数据导入导出
- 公式引擎：SUM、AVERAGE、IF、VLOOKUP、SUMIFS 等常用函数
- 自然语言生成公式（如“求和 A1 到 A10”生成 `=SUM(A1:A10)`）
- 图表生成：折线图、柱状图、饼图、散点图、面积图、雷达图
- 大文件分块加载（支持取消）
- 数据清洗（去重、空值处理、分列）
- 数据透视表
- 条件格式（数据条 / 色阶 / 图标集）
- 公式审计（追踪引用 / 从属）
- 冻结窗格 / 筛选 / 排序 / 数据验证 / 名称管理器
- 宏录制与回放

### 🎥 蜜演 BeeShow

- 幻灯片编辑与全屏播放
- 7 种主题 + 自定义背景
- 4 种切换动画：淡入、滑入、缩放
- 演讲者视图（备注 + 下一页预览 + 进度条）
- 排练计时
- 导出 PPTX / PDF / HTML / PNG 图片序列 / GIF
- 拖拽排序幻灯片
- 激光笔 / 画笔（与投屏联动）

### 📄 PDF

- 打开 PDF 进行批注、高亮、下划线、删除线、文字注释
- 支持撤销（区分页码）
- 保存为 `.beeanno` 文件（旁挂）或烧录到 PDF
- PDF 工具箱：合并 / 拆分 / 提取 / 删除页面 / 加密 / 水印 / 文本与图片
- 多窗口管理

### ☁️ 云同步

- WebDAV（远程地址要求 https）、OneDrive、Google Drive
- 手动同步与自动同步
- 文档级双向同步：按内容哈希与远端签名判断变化
- 冲突时保留本地并另存远端副本，不自动覆盖任何一方
- 不删除远端文件，不做远端删除同步
- 同步范围、真实网盘验收边界见已知限制

### 📱 移动端访问

- 内置 HTTP 只读查看，默认只监听回环地址；局域网访问需显式开启并确认
- 手机浏览器可查看文档列表与预览

### 🔌 插件系统

- 动态发现与加载插件，符合 `Plugin` 基类接口规范
- **本地**插件管理：从 ZIP/目录安装、启停、卸载（不是在线插件商店）
- 插件 manifest 校验；发布版默认拒绝未签名插件
- 插件是受信任的 Python 代码，没有沙箱

### 🎨 界面与体验

- 明暗双主题
- 4 种强调色（琥珀、海洋、森林、日落）
- 中英文界面（语言包覆盖不全，缺少翻译时回退默认文案）
- 命令面板（Ctrl+Shift+P）
- 标签页拖拽合并
- 未保存状态标记
- 自动保存（每 5 分钟）
- 文件监视（外部修改提示）

---

## 🖥️ 命令行 beecmd

`beecmd` 是 BeeOffice 的无界面命令行入口，当前独立版本 **0.5.0**，随 `release/5.10` 回归；
源码运行：

```powershell
python -m beeoffice.beecmd --help
```

主要命令（完整用法见 `beecmd --help`）：

- **表格**：`convert`（xlsx/xls/csv/json/md/html 互转）、`merge` 多表汇总、
  `verify` 逐格对比、`clean` 表格清洗、`info` 检查工作表
- **演示**：Markdown / PPTX → `.beshow`（PPTX 导入会报告损失清单）
- **AI**：`ai summarize|polish|keywords|continue|extract|outline`（OpenAI 兼容端点；本地 Ollama 无需 Key）
- **PDF**：`pdf-merge`、`pdf-split`、`pdf-extract`、`pdf-delete`、`pdf-encrypt`、
  `pdf-watermark`、`pdf-text`、`pdf-images`（运行时使用 pypdf 栈）
- **批量**：`batch jobs.json --audit audit.jsonl`（审计流水自动脱敏）

独立 `beecmd.exe` 用 `python tools/build_cli.py` 构建，产物在
`_ptmp/dist_cli/BeeOffice-beecmd-v0.5.0-windows.zip`。它**显式排除 Qt**，因此不支持
`md → docx/pdf`；源码运行 `md → docx` 需要 PySide6，`md → pdf` 还需要可选依赖 WeasyPrint。
PDF 工具、表格/AI/批处理路径不依赖 Qt。

文档：[独立命令行包](docs/beecmd-独立命令行包.md)、[PDF 工具](docs/beecmd-PDF工具.md)、
[批量流水线示例](docs/示例-beecmd批量流水线.md)。

---

## 🚀 快速开始

### 环境要求

- Windows 10（已验证）；Windows 11 未验证
- Python 3.11（已验证；requirements 中的 3.9+ 是历史下限，3.9/3.10 未验证）

### 从源码启动

```powershell
# main 是归档的 5.8.x legacy 线；发布线请用 release/5.10
git clone -b release/5.10 https://github.com/TomJerryGit/beeoffice.git
cd beeoffice

python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 使用已锁定的运行时依赖（带 hash）
python -m pip install --require-hashes -r requirements.lock

python -m beeoffice.main
```

开发/测试/打包依赖见 `requirements-dev.lock`（`pip install --require-hashes -r requirements-dev.lock`）。

### 命令行示例

```powershell
python -m beeoffice.beecmd info 表.xlsx
python -m beeoffice.beecmd convert 表.xlsx --to csv -o 表.csv
python -m beeoffice.beecmd merge 1月.xlsx 2月.xlsx -o 汇总.xlsx
python -m beeoffice.beecmd clean 脏数据.csv -o 清洗后.xlsx --plan plan.json
```

---

## ✅ 测试与质量门禁

发布线 CI 定义在 [.github/workflows/test.yml](.github/workflows/test.yml)：

```powershell
# 全量测试（Windows + Python 3.11，Qt 使用 offscreen）
python -m pytest tests -q --timeout=120

# 覆盖率 + 核心模块门槛
python -m pytest tests -q --cov=beeoffice --cov-report=json:coverage.json --cov-report=term
python tools/coverage_gate.py coverage.json

# 语法、安全扫描与版本号一致性
python tools/check_syntax.py
python tools/security_scan.py
python tools/sync_version.py
```

- 测试通过时进程必须以 **0** 退出；退出码非 0 或测试摘要缺失即视为失败。
- 2026-12-16 基线（Windows 10 / Python 3.11.9 / PySide6 6.12.0）：
  `1924 passed, 3 skipped`，pytest 退出码 0，全仓行覆盖率 68.46%。以 CI 最近一次结果为准。
- 当前只对 Windows runner 做正式门禁；测试进程退出时的 QtWebEngine 析构由
  `tests/conftest.py` 以 `pytest` 的退出状态结束进程，不改变通过/失败结论。
- 核心逻辑模块要求 100% 行覆盖；全仓行覆盖率下限为 65%（2026-12-16 基线 68.46%），低于下限即失败。

---

## 📦 打包发布

发布只能从 `release/5.10` 出，并且必须通过测试、覆盖率门禁与发布检查
（`tools/release_check.py`、`tools/verify_release.py`）。产物为 **Unsigned Beta**，
发布页须附 zip/安装器、beecmd ZIP、`.sha256`、SBOM 与 Release Notes；不得称稳定版、LTS、GA 或“已签名”。

- 完整版：包含蜜演（QtWebEngine）。
- 精简版：不打包 QtWebEngine，其余模块保持可用（`BEEOFFICE_LITE=1`）。

构建入口：`python beeoffice/build_release.py`；安装器：`python tools/build_installer.py`。
命令行附件：`python tools/build_cli.py`（生成 `BeeOffice-beecmd-v0.5.0-windows.zip`，
内含许可证与第三方声明，和 GUI 包一起作为独立资产发布）。

---

## 📄 许可证与第三方组件

BeeOffice 自身源代码以 [MIT](LICENSE) 发布。打包运行时包含第三方组件，分发二进制前请阅读
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)，并按各组件的许可证要求随包附带许可证文本。
发布构建会把 `LICENSE`、`THIRD_PARTY_NOTICES.md`、`PRIVACY.md` 与 `licenses/` 复制进包。

当前运行时 PDF 后端为 **pypdf + pypdfium2 + reportlab**（运行时不再导入 PyMuPDF）。
**PyMuPDF 仅作为开发/测试依赖**用于生成和校验样本，不在运行时导入，也不应打包进产物；
如果自行把它打包分发，请自行评估其 AGPL / 商业许可义务。

---

## 🤝 贡献与反馈

当前是 Beta 阶段、以质量与真实场景验证为先，**不以功能数量作为贡献指标**。欢迎：

- 提供可复现的失败样本（注意脱敏）与 Windows/Python 环境信息；
- 帮助完成干净机安装、真实网盘/局域网、真实语料与外部 Beta 验证；
- 报告数据丢失、崩溃、格式保真问题，并附最小复现。

仓库：<https://github.com/TomJerryGit/beeoffice>（发布线 `release/5.10`）
