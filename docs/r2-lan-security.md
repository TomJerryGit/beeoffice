# R2 局域网查看与 Host/Origin 收口

## 1. 局域网手机查看

菜单：**帮助 → 🌐 局域网手机查看**

- 默认仍是 `127.0.0.1`，只允许本机；
- 选择局域网模式时会先弹风险确认：
  - 同一局域网设备可访问当前打开的文档；
  - 仅建议可信网络；
  - 查看结束应立即停止服务。
- 新增 **⏹ 停止手机查看服务**，避免长期暴露；
- 从回环模式切到局域网模式会先停止旧服务，重新绑定。

## 2. Cookie

`MobileServer` 首次打开带 `?t=` 的首页时：

1. 校验一次性令牌；
2. 下发 `HttpOnly; SameSite=Strict; Path=/` 会话 Cookie；
3. `303` 到无令牌的 `/`；
4. `/app.js` 与 `/api/*` 使用 Cookie 鉴权，不再把令牌放在 API 请求里。

兼容：`?t=` 与 `Authorization: Bearer` 仍可用于已有链接/测试；新页面不再依赖 URL 里的令牌。

## 3. Host / Origin / Fetch-Site

- Host 白名单：
  - 回环：`127.0.0.1`、`localhost`；
  - 局域网：本机所有地址 + 实际 advertised IP；
  - 精确匹配 `host:port`，拒绝 `evil.example`、`127.0.0.1.evil`。
- 有 `Origin` 时必须精确同源（`http://host:port`），拒绝 `null` 和跨站 Origin。
- `Sec-Fetch-Site` 只接受 `same-origin`、`none` 或缺失；拒绝 `cross-site`。
- 响应统一加：
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: no-referrer`
  - `Cache-Control: no-store`
- HEAD/POST/OPTIONS 显式拒绝，避免绕过鉴权或枚举。
- CSP 增加 `frame-ancestors 'none'`。

## 4. 蜜演同步服务器

- HTTP 观众页与 WebSocket 握手都校验 Host / Origin / Fetch-Site；
- Host 白名单同时包含 HTTP 端口和 WebSocket 端口；
- WebSocket 仍需 `?t=` 令牌；
- 默认仍只监听回环；
- 工具栏新增 **🌐 观众**：二次确认后以 `0.0.0.0` 启动 HTTP/WS，观众 URL 使用本机局域网 IP；
- 原 **📱 同步** 仍只开回环；停止同步后回到回环语义。

## 5. 验证

- `tests/unit/test_lan_security.py`：Host/Origin/Fetch-Site/Cookie 单元测试；
- `tests/unit/test_mobile_api.py`：bootstrap、Cookie、跨站/跨 Host 拒绝、无令牌 403；
- `tests/unit/test_beeshow_sync_server.py`：WS 握手 Host/Origin；
- `tests/qt/test_app.py`：局域网查看必须二次确认；
- `tests/qt/test_beeshow_sync_mixin.py`：局域网观众二次确认、`host=0.0.0.0`；
- `tests/qt/test_app_dispatch.py`：原有回环启动路径兼容。
