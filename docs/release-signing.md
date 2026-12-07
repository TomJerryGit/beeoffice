# BeeOffice 发布签名与校验（可选，当前不做）

> **决策（2026-12-01）**：没有 Authenticode 证书预算，**不再做 Windows 代码签名**。
> R1 按 **Unsigned 社区预览**分发，签名不是门禁；发布以 zip/installer、
> `.sha256`、SBOM、Release Notes 为准。
>
> 本文件保留为未来可选方案；当前 CI 已移除签名步骤，`sign_windows.py` /
> `sign_release.ps1` 仅作工具保留。仓库里的 `CN=BeeOffice Local Test` 只用于
> 本地验证脚本，不能用于发布。

---

## 1. 为什么不能签 ZIP

Authenticode 只作用于 PE/安装器（`.exe/.dll/.pyd/.msi`）。
ZIP 是容器，`signtool sign BeeOffice.zip` 会失败；如果将来恢复签名，正确顺序是：

1. 构建 `dist/BeeOffice`；
2. 签 `dist/BeeOffice/BeeOffice.exe`（及需要签的 DLL/插件）；
3. 重新从 `dist/BeeOffice` 生成 ZIP + `.sha256`；
4. 签 `release-archive/BeeOffice-Setup-v*.exe`；
5. `release_check.py --require-signed` 校验安装包状态；
6. attest/上传。

`tools/sign_windows.py` 现在会拒绝 ZIP，并给出“签名后重打包”的提示。

---

## 2. 本地/CI 签名（仅未来可选）

> 当前不执行；以下命令保留，便于将来有证书时恢复。

### 2.1 PFX（推荐 CI）

```powershell
$env:BEEOFFICE_SIGN_PFX = "D:\secure\beeoffice.pfx"
$env:BEEOFFICE_SIGN_PASSWORD = "<password>"
python tools/sign_windows.py dist\BeeOffice\BeeOffice.exe release-archive\BeeOffice-Setup-v5.10.5.exe
```

### 2.2 证书指纹（本机证书库）

```powershell
$env:BEEOFFICE_SIGN_CERT_SHA1 = "<thumbprint>"
python tools/sign_windows.py dist\BeeOffice\BeeOffice.exe release-archive\BeeOffice-Setup-v5.10.5.exe
```

时间戳默认 `http://timestamp.digicert.com`，可用 `BEEOFFICE_SIGN_TIMESTAMP` 覆盖。

### 2.3 本地测试证书

```powershell
# 只用于验证脚本，不用于发布
powershell -File tools\sign_release.ps1 -AllowTestCert `
  -Files dist\BeeOffice\BeeOffice.exe
```

> 本地测试证书签出的文件在当前机器可能显示 `Valid`，但其他机器没有该根证书，
> 不能当作正式签名。不要把测试证书或私钥提交到仓库。

---

## 3. CI 配置（当前未启用）

`.github/workflows/release-windows.yml` 当前只做 Unsigned 构建/检查，不读取证书
secret、不执行签名。若将来恢复，可使用：

- `secrets.WINDOWS_CERT_PFX_BASE64`
- `secrets.WINDOWS_CERT_PASSWORD`

流程（未来）：

`build → installer → sign exe/setup → rebuild zip → release_check --require-signed → attest → upload`

未配置证书时：

- 产出 Beta/Unsigned，这是当前 R1 的正式选择；
- `release_check` 会通过但打印 `[WARN] 安装包未签名`；
- 不得称为稳定签名版；发布页要明确“Unsigned”并附 `.sha256`。

---

## 4. 校验命令

```powershell
# 当前 Unsigned 发布：通过，但会打印未签名警告
python tools/release_check.py --skip-coverage

# 仅未来有证书时：安装包必须 Valid
python tools/release_check.py --skip-coverage --require-signed

# ZIP 内容/哈希/locale/时间戳
python tools/verify_release.py BeeOffice-v5.10.5-windows.zip
```

`verify_release.py` 的 SHA 比较大小写不敏感（兼容 `sha256sum` 大写输出）。
`release_check.py` 按签名目标检查 Release Notes 的签名披露：
未签名发布要求出现“签名状态：未签名”，`--require-signed` 要求出现
“签名状态：已签名”。

---

## 5. 发布前检查清单（当前 Unsigned）

- [x] Windows Authenticode：**不做**（无预算；接受 SmartScreen 警告）
- [ ] zip/setup 的 `.sha256` 与文件一致
- [ ] `docs/release-notes-v5.10.5.md` 存在且披露未做干净机验收/Win11 未验证
- [ ] Release Notes 写“签名状态：未签名”
- [ ] `release_check`（不带 `--require-signed`）通过
- [ ] SBOM 随发布资产
- [ ] 干净机安装/升级/卸载/回滚通过

> 若将来获得证书：再按 §1/§2 签名、重打包，并把 Release Notes 改为
> “签名状态：已签名”，最后用 `--require-signed`。
