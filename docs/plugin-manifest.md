# 插件 manifest 与用户目录（R2）

## 1. 目录

用户插件安装到：

```
%USERPROFILE%\.beeoffice_plugins\<id>\
```

不再写入 `beeoffice/plugins/`（应用安装目录）。测试可用环境变量
`BEEOFFICE_USER_PLUGIN_DIR` 隔离。

## 2. 包格式

目录或 ZIP 根目录必须包含 `beeoffice-plugin.json`：

```json
{
  "id": "demo",
  "name": "Demo Plugin",
  "version": "1.0.0",
  "entry": "demo_plugin.py",
  "author": "you",
  "description": "what it does",
  "files": [
    {"path": "demo_plugin.py", "sha256": "<64 hex>"}
  ]
}
```

规则：

- `id`：字母/数字/`_.-`，1–64 字符，作为用户目录名；
- `entry`：包内相对 `.py` 路径；
- 所有 `.py` 文件都必须列在 `files` 中并通过 SHA-256 校验；
- 拒绝绝对路径、`..`、符号链接、超过 300 文件/100 MB 的包；
- manifest 本身不做自引用校验；安装后整体位于用户目录。

## 3. 生成 hash

```powershell
python -c "import hashlib,pathlib; p=pathlib.Path('demo_plugin.py'); print(hashlib.sha256(p.read_bytes()).hexdigest())"
```

## 4. 安装

插件市场 → 安装插件 → 选择 ZIP/目录。R1 默认仍禁止未签名安装；
需要受控测试时设置 `BEEOFFICE_ALLOW_UNSIGNED_PLUGINS=1` 并二次确认。

安装是**目录级替换**：先复制到 staging，校验后再替换 `<id>` 目录；
失败不会留下半安装状态。

## 5. 加载与卸载

- 启动时 `PluginManager` 枚举用户目录，逐个校验 manifest 后导入 entry；
- 重名插件跳过并记录日志；
- 卸载只允许删除用户目录内 `<id>` 目录；内置插件只能禁用。

## 6. 安全边界

- manifest/hash 只保证**完整性**，不等于发布者签名；
- 插件仍是完整 Python 代码，可读文档/联网/写文件；
- 默认禁止安装未签名插件（R1 策略）；Ed25519 签名可选（R2），不是
  Windows Authenticode；
- 不在沙箱中运行，不要安装不可信插件。

## 7. 兼容性

旧版插件市场安装的、位于 `beeoffice/plugins/` 且带
`# BEEOFFICE_USER_PLUGIN` 标记的文件仍可加载/卸载；新安装不再写该目录。
