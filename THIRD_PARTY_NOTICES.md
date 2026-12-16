# 第三方组件许可说明

BeeOffice 自身源代码以 **MIT** 发布（见 [LICENSE](LICENSE)）。
打包运行时包含第三方组件，分发二进制（ZIP、安装器或单文件包）之前，
请阅读本说明并随包附带对应许可证文本。

> **发布状态（2026-12-16）**：已发布的 v5.10.6-beta 及更早资产未随包附带 Qt 的
> LGPL/GPL 许可证文本；新的发布流程会把 `LICENSE`、本文件和 `licenses/` 目录
> 打进 `dist/BeeOffice/`（ZIP 与安装器都会带上），并在 `tools/release_check.py`
> 中检查。继续分发旧资产时请手动补附，或重新构建。

---

## 1. 运行时 PDF 组件

| 组件 | 用途 | 许可证 |
|---|---|---|
| [pypdf](https://pypi.org/project/pypdf/) | PDF 页面结构、加密、书签 | BSD-3-Clause |
| [pypdfium2](https://pypi.org/project/pypdfium2/) | 页面渲染、文本/图片提取 | BSD-3-Clause / Apache-2.0（含 PDFium，BSD-3-Clause） |
| [reportlab](https://pypi.org/project/reportlab/) | 水印、签名叠加层 | ReportLab BSD 风格许可证 |

运行时**不导入 PyMuPDF**（`fitz`）。PyMuPDF 只出现在 `requirements-dev.txt` /
`requirements-dev.lock` 中，用于生成/校验测试样本，**不应进入发布产物**。
如自行把 PyMuPDF 打包分发，需遵守其 AGPL-3.0 或 Artifex 商业许可。

---

## 2. 安装包许可文本

以下文件随新的构建进入 `dist/BeeOffice/`（以及 ZIP / 安装器）：

- `LICENSE`：本项目 MIT 许可证；
- `THIRD_PARTY_NOTICES.md`：本说明；
- `licenses/LGPL-3.0.txt`、`licenses/GPL-3.0.txt`：LGPL-3.0 及其引用的 GPL-3.0 文本
  （GNU 官方文本，取自 <https://www.gnu.org/licenses/lgpl-3.0.txt> 与
  <https://www.gnu.org/licenses/gpl-3.0.txt>）；
- `licenses/Qt-NOTICE.txt`：Qt/PySide6 归属与许可证说明。

其他依赖的许可证文件由 PyInstaller 的包元数据收集进入 `_internal/`；若某个包没有随附
许可证文件，请以其发行包自带文件为准。

---

## 3. 其他主要运行时依赖

| 组件 | 用途 | 许可证 |
|---|---|---|
| PySide6 / Qt 6 | GUI 框架、WebEngine | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| pandas | 表格数据 | BSD-3-Clause |
| numpy | 数值计算 | BSD-3-Clause 等（见发行包） |
| matplotlib | 图表 | PSF-based / BSD 兼容 |
| python-docx | DOCX 读写 | MIT |
| python-pptx | PPTX 读写 | MIT |
| openpyxl | XLSX 读写 | MIT |
| python-calamine | 快速读取 Excel | MIT |
| beautifulsoup4 | HTML 解析 | MIT |
| lxml | XML/HTML 解析后端 | BSD-3-Clause |
| markdown | Markdown 渲染 | BSD-3-Clause |
| Pygments | 代码高亮 | BSD-2-Clause |
| Pillow | 图像处理 | MIT-CMU |
| requests | HTTP | Apache-2.0 |
| webdavclient3 | WebDAV 适配器 | MIT |
| psutil | 系统资源监控 | BSD-3-Clause |
| fonttools | 字体子集化 | MIT |
| qrcode | 投屏二维码 | BSD |
| xlrd | 旧版 .xls 读取 | BSD |
| chardet | 编码检测 | 0BSD（锁定版本 7.x） |
| python-dateutil | 日期解析 | Apache-2.0 或 BSD-3-Clause（双许可） |

具体版本以 `requirements.lock` / `requirements-dev.lock` 为准。各组件完整许可证
以其发行包内的 LICENSE 文件为准。

---

## 4. Qt / PySide6 的特别说明

Qt 6 以 **LGPL-3.0** 方式使用（PySide6 元数据：LGPL-3.0-only OR GPL-2.0-only OR
GPL-3.0-only；本项目的发布选择 LGPL-3.0）：

- 保留 Qt 的版权声明与许可证文本（见 `licenses/`）；
- 允许用户替换 Qt 库：当前 PyInstaller 产物以独立动态库形式包含 Qt DLL，
  不做静态链接；
- 若修改了 Qt 源码，需公开修改部分（本项目未修改 Qt）。

Qt 是 The Qt Company Ltd. 的商标。归属与来源链接见 `licenses/Qt-NOTICE.txt`。

---

## 5. 开发 / 测试依赖

`requirements-dev.lock` 中的工具（PyMuPDF、pytest、coverage、PyInstaller、ruff、Playwright 等）
只用于开发、测试和构建，不随运行时产物分发。发布门禁应确认 PyMuPDF 没有被带进
`dist/BeeOffice`。开发工具各自的许可证见其发行包。
