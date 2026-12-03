# BeeOffice v5.9.2 发布说明（Unsigned Community Preview）

- 发布日期：2026-12-03
- 代码基线：`work/s4-2026-11-05`（原 v5.8.59）；本次构建版本 **5.9.2**
- 定位：**Unsigned 社区预览**，不是稳定版/LTS，不声称已签名
- 签名状态：未签名（无 Authenticode 证书预算；接受风险，请校验 sha256）

## 本版安全修复

- **移动端查看**：默认只监听 `127.0.0.1`；一次性令牌改为 128-bit；增加 Host 校验、
  拒绝 HEAD、CSP `script-src 'self'`、外置脚本；手机/局域网访问需要显式开启（R2 UI）。
- **演示同步**：默认回环；观众令牌 128-bit；token 比较改为常量时间；回环时观众 URL
  使用 `127.0.0.1`。局域网观众模式与 Origin 校验在 R2 完成。
- **文档预览/导出**：新增 HTML 白名单净化；蜜演、蜜写预览、HTML/PDF 导出均接入；
  导出标题做 HTML 转义。
- **插件安装**：默认禁止安装未签名插件；显式
  `BEEOFFICE_ALLOW_UNSIGNED_PLUGINS=1` 并二次确认后才允许。安装前强制校验
  `beeoffice-plugin.json` 与所有 `.py` 的 SHA-256，安装到
  `~/.beeoffice_plugins/<id>/`，不再写应用目录；内置插件只可禁用，不能删源文件。
  旧版带标记插件仍兼容；Ed25519 签名可选（R2），不属于 Windows Authenticode。
- **设置文件权限**：POSIX 下写入后 `chmod 0600`；Windows 继续使用 DPAPI。
- **蜜写 Ribbon**：旧的格式/插入 `QToolBar` 不再浮动成独立窗口；“收起”改为
  折叠 Ribbon 功能区，不再弹出 toolbar2。
- **蜜演崩溃防护**：创建蜜演前在子进程探测 QtWebEngine；探测失败时提示并
  阻止本次创建，主应用不再被 native abort 带走。

## 验证

- 宿主机全量 `pytest tests`（插件 manifest 改动前）：**1755 passed, 1 skipped**。
- **干净室**（`requirements-dev.lock`，PySide6 6.12.0）：unit **862 passed, 1 skipped**；
  全量 **1769 passed, 1 skipped**，exit 0（含插件 manifest 7 项；QtWebEngine 退出兜底）。
- 干净室构建：`BeeOffice-v5.9.2-windows.zip` **273.8 MB**，
  SHA-256 `cfcc5c72d381d0739d8dbac2ce55388ed72d30c8b448a7d93384fe2ab3df37b3`。
- 干净室安装器：`BeeOffice-Setup-v5.9.2.exe` **197.1 MB**，
  SHA-256 `272a609869f8b5a23c7a6a7b489788c20455fa9f2e82752b12f800b74a2d4ef7`。
- `verify_release` / `release_check`：通过（Unsigned；安装器新鲜度通过）。
- 打包 exe 启动：约 **3.5 s**，加载 4 个插件，无 crash 日志。

## 验证豁免 / 未验证项

> 以下资源**无法提供**，按已知风险接受；本版只能作为 **Unsigned Community
> Preview** 发布，不得称为稳定版/正式版/LTS。

- **干净机安装/升级/卸载/回滚**：无法提供，未验证；发布页必须明示。
- **Windows 11 实机**：无法提供，未验证。
- **72h soak / 真实网盘/局域网 / 50–100 份真实语料**：无法提供，未验证；
  不承诺长期稳定或“全场景/全兼容”。
- **Windows Authenticode 签名**：无预算，不做；Unsigned 已接受。
- 插件 manifest/用户目录已完成；Ed25519 签名可选未做，不影响本预览。

详见 [验证豁免](验证豁免-2026-12-01.md)。

## 已知限制 / 发布状态

- **本版按 Unsigned 分发**：`BeeOffice-Setup-v5.9.2.exe` 与 `BeeOffice.exe`
  为 `NotSigned`。Windows SmartScreen/浏览器可能提示“未知发布者”；请用发布页的
  `.sha256` 校验下载包，并只从可信渠道获取。团队不声称已签名/已认证发布者。
- **安装器已重建**：`release-archive/BeeOffice-Setup-v5.9.2.exe` 从当前 `dist`
  重建，sha256 已更新；`release_check` 安装器新鲜度通过。
- **未做 Windows 10/11 干净机安装验收**（该验证资源无法提供）：当前只在开发机
  验证了构建、启动和打包冒烟；安装/升级/卸载/回滚未验证。
- **Windows 11 未验证**（无实机）：本项目以 Windows 10 环境为主，Windows 11
  兼容性未验证。
- 未做 72h soak、真实网盘/局域网、50–100 份真实语料保真测试。
- **蜜演（QtWebEngine）在受限桌面会话中可能不可用**：Chromium 沙箱/GPU
  初始化失败时是 native abort，无法用 Python 捕获。本版创建蜜演前会做子进程
  探测，失败时提示并阻止本次创建，不再带走主应用；本版**没有**默认关闭沙箱。
- 插件：默认禁止未签名安装；manifest/SHA-256 + 用户目录安装/卸载已完成。
  仍无沙箱；Ed25519 签名（无证书费用）为可选未做，不属于 Windows Authenticode。
- 移动端/投屏默认回环后，手机/观众访问功能在 R2 的 LAN 开关完成前不可用。

## 升级与回滚

- 覆盖安装前先备份设置与文档；本版不改文件格式。
- 如启动失败，可回滚到上一版安装包；设置文件可用备份恢复。
- 发布页必须同时提供 zip、installer、`.sha256` 与 SBOM。

## 相关记录

- [s4 尽调报告](s4-尽调报告-2026-12-01.md)
- [s4 R1 修复记录](s4-R1修复记录-2026-12-01.md)
- [插件 manifest 与用户目录](plugin-manifest.md)
- [验证豁免](验证豁免-2026-12-01.md)
- [整改与发布路线图](整改路线图-2026-12-01.md)
