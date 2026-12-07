# BeeOffice v5.10.6 Beta 发布说明（Unsigned Community Preview）

- 发布日期：2026-12-07
- 代码基线：`release/5.10`；本次构建版本 **5.10.6**
- 定位：**R2 Beta / Unsigned 社区预览**，不是稳定版/GM/LTS
- 签名状态：未签名（无 Authenticode 证书预算；接受风险，请校验 sha256）

## R2 本版新增

- **局域网手机查看**：帮助菜单新增「🌐 局域网手机查看」和「⏹ 停止手机查看服务」；
  开启前必须二次确认，同一局域网设备可访问当前打开的文档。
- **Cookie 会话**：首次带 `?t=` 打开首页时，令牌换成
  `HttpOnly; SameSite=Strict; Path=/` Cookie，并 303 到无令牌 URL；
  `/app.js` 与 `/api/*` 改用 Cookie 鉴权，兼容旧 `?t=`/Bearer。
- **Host / Origin / Fetch-Site**：
  - Host 白名单精确匹配 `host:port`，局域网模式包含本机所有地址；
  - Origin 必须精确同源，拒绝 `null`/跨站；
  - `Sec-Fetch-Site` 只接受 `same-origin`/`none`；
  - 拒绝 HEAD/POST/OPTIONS；统一 `nosniff`、`DENY`、`no-referrer`、
    `no-store`、`frame-ancestors 'none'`。
- **蜜演同步**：HTTP 观众页与 WebSocket 握手均校验 Host/Origin/Fetch-Site；
  Host 白名单同时包含 HTTP/WS 端口；WS 仍需 `?t=` 令牌。
- **蜜演同步 LAN 观众 UI**：工具栏新增「🌐 观众」；二次确认后以
  `0.0.0.0` 启动 HTTP/WS，观众 URL 使用本机局域网 IP；「📱 同步」默认仍回环。
- **WebDAV https 强制**：远程 WebDAV 必须 `https://`；仅
  `127.0.0.1`/`localhost`/`::1` 允许 http；拒绝 URL 内嵌凭据/fragment/非 http(s)
  协议；保存、连接测试、worker 和 CloudStorage 四层校验。
- **5.10.6 稳定性与表格修复**：修复启动 banner 的 GBK 崩溃、打印预览
  `QPrinter.A4` 崩溃；Excel 复制改为 TSV/HTML 可编辑表格；新增蜜算
  「复制为表格」「Ctrl+C 复制表格」；改善 Word 表格插入、列宽、行高、
  删除和分页画布切换。
- **5.10.5 发布工程补丁**：无应用运行时功能变更；补齐 tag 触发 CI、
  GitHub/Gitea provider、S3/R2/MinIO 分片续传和发布工具。
- **OAuth Token UI**：OneDrive/Google Drive Token 改为密码遮罩；提示仅存本机
  DPAPI；401/403 显示“需要重新授权”，不再只报通用失败。
- **i18n 治理**：补齐代码使用但 en_US 缺失的 73 个键；新增 used-key 完整性测试；
  冻结 `auto.*` 基线，禁止新增；修正 release_check 的 `zh_missing` 误导指标。
- 保留 5.9.1/5.9.2 修复：蜜写工具栏固定、蜜演创建前 QtWebEngine 子进程探测。

## 验证

- 干净室全量 `pytest tests`：**1807 passed, 2 skipped**。
- 表格定向：**13 passed**（RichTextEditor 11 + BeeWrite 集成 2）。
- 蜜算复制/粘贴定向：**12 passed**。
- 产物哈希由 CI `SHA256SUMS` 生成，本文件不预填。
- `verify_release` / `release_check`：通过（Unsigned；安装器新鲜度通过）。
- 打包 exe 启动：约 **3.4 s**，加载 4 个插件，无 crash 日志。

## 验证豁免 / 未验证项

> 以下资源**无法提供**，按已知风险接受；本版只能作为 **Unsigned Community
> Preview** 发布，不得称为稳定版/正式版/LTS。

- **干净机安装/升级/卸载/回滚**：无法提供，未验证。
- **Windows 11 实机**：无法提供，未验证。
- **72h soak / 真实网盘/局域网 / 50–100 份真实语料**：无法提供，未验证。
- **Windows Authenticode 签名**：无预算，不做；Unsigned 已接受。
- 蜜演「📱 同步」默认回环；「🌐 观众」需二次确认后开放局域网。
- 插件 Ed25519 签名仍可选未做；manifest/SHA-256/用户目录已完成。

详见 [验证豁免](验证豁免-2026-12-01.md)。

## 已知限制 / 发布状态

- **本版按 Unsigned 分发**：`BeeOffice-Setup-v5.10.6.exe` 与 `BeeOffice.exe`
  为 `NotSigned`。Windows SmartScreen/浏览器可能提示“未知发布者”；请用发布页的
  `.sha256` 校验下载包，并只从可信渠道获取。团队不声称已签名/已认证发布者。
- **安装器由 CI 构建**：`release-archive/BeeOffice-Setup-v5.10.6.exe` 由 tag 触发的
  GitHub Actions 构建并上传。
- **未做 Windows 10/11 干净机安装验收**：安装/升级/卸载/回滚未验证。
- **Windows 11 未验证**：本项目以 Windows 10 环境为主。
- **蜜演（QtWebEngine）在受限桌面会话中可能不可用**：创建前会子进程探测；
  失败时提示并阻止本次创建，不再带走主应用；本版**没有**默认关闭沙箱。
- 插件仍无沙箱；Ed25519 签名可选未做。
- 蜜演同步 LAN 观众已提供「🌐 观众」入口；仍需显式确认，默认「📱 同步」回环。

## 升级与回滚

- 覆盖安装前先备份设置与文档；本版不改文件格式。
- 如启动失败，可回滚到上一版安装包；设置文件可用备份恢复。
- 发布页必须同时提供 zip、installer、`.sha256` 与 SBOM。

## 相关记录

- [s4 尽调报告](s4-尽调报告-2026-12-01.md)
- [s4 R1 修复记录](s4-R1修复记录-2026-12-01.md)
- [插件 manifest 与用户目录](plugin-manifest.md)
- [R2 局域网安全说明](r2-lan-security.md)
- [验证豁免](验证豁免-2026-12-01.md)
- [整改与发布路线图](整改路线图-2026-12-01.md)
