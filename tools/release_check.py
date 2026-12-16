"""本地/CI 发布前检查（M1A 零成本门禁）。

检查内容：
  - 版本号与 CHANGELOG / Release Notes 一致
  - ZIP / 安装包存在，SHA-256 文件与实际一致
  - ZIP 可解压，包含 BeeOffice/BeeOffice.exe、LICENSE、THIRD_PARTY_NOTICES.md、
    licenses/ 下的 LGPL/GPL/Qt 文本，且不含 PyMuPDF（AGPL，仅测试依赖）
  - 独立 beecmd ZIP 存在、哈希一致、包含 exe/README/许可文件且不含 PyMuPDF
  - 安全扫描无 high 项
  - 可选：coverage.json 通过核心 100% 门槛
  - Release Notes 包含未签名/无干净机验收/Win11 未验证披露

用法：
    python tools/release_check.py
    python tools/release_check.py --skip-coverage
    python tools/release_check.py --require-signed
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZIP_TEMPLATE = "BeeOffice-v{version}-windows.zip"
SETUP_TEMPLATE = "BeeOffice-Setup-v{version}.exe"
CLI_ZIP_TEMPLATE = "BeeOffice-beecmd-v{version}-windows.zip"
CLI_DIST = ROOT / "_ptmp" / "dist_cli"
REQUIRED_NOTES = (
    "未做 Windows 10/11 干净机安装验收",
    "Windows 11 未验证",
)
REQUIRED_ZIP_LICENSES = (
    "BeeOffice/LICENSE",
    "BeeOffice/THIRD_PARTY_NOTICES.md",
    "BeeOffice/licenses/LGPL-3.0.txt",
    "BeeOffice/licenses/GPL-3.0.txt",
    "BeeOffice/licenses/Qt-NOTICE.txt",
)
REQUIRED_CLI_ENTRIES = (
    "beecmd.exe",
    "README-beecmd.txt",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "PRIVACY.md",
    "licenses/LGPL-3.0.txt",
    "licenses/GPL-3.0.txt",
    "licenses/Qt-NOTICE.txt",
)


def _is_pymupdf_entry(name: str) -> bool:
    """判断 ZIP 条目是否属于 PyMuPDF（AGPL，只允许出现在测试环境）。"""
    parts = name.lower().replace("\\", "/").split("/")
    return any(
        part in ("fitz", "pymupdf", "pymupdf4llm")
        or part.startswith(("fitz.", "pymupdf.", "pymupdf4llm."))
        for part in parts
    )


def read_version() -> str:
    text = (ROOT / "beeoffice" / "__version__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if not match:
        raise SystemExit("无法读取版本号")
    return match.group(1)


def read_cli_version() -> str:
    text = (ROOT / "beeoffice" / "beecmd.py").read_text(encoding="utf-8")
    match = re.search(
        r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE
    )
    if not match:
        raise SystemExit("无法读取 beecmd 版本号")
    return match.group(1)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_hash_file(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"缺少文件: {path}"]
    sum_file = Path(str(path) + ".sha256")
    if not sum_file.is_file():
        return [f"缺少校验文件: {sum_file}"]
    expected = ((sum_file.read_text(encoding="ascii", errors="ignore").strip().split() or [""])[0]).lower()
    actual = sha256(path).lower()
    if expected != actual:
        errors.append(f"SHA256 不一致: {path.name} expected={expected} actual={actual}")
    return errors


def check_installer_freshness(setup_path: Path) -> list[str]:
    """安装器必须晚于当前 dist exe；否则是把旧安装器配新包。"""
    exe = ROOT / "dist" / "BeeOffice" / "BeeOffice.exe"
    if not exe.is_file() or not setup_path.is_file():
        return []
    if setup_path.stat().st_mtime + 2 < exe.stat().st_mtime:
        return [
            "安装器早于 dist/BeeOffice/BeeOffice.exe，需重新构建安装器"
        ]
    return []


def check_zip(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"缺少 ZIP: {path}"]
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            if bad is not None:
                errors.append(f"ZIP 损坏，首个错误文件: {bad}")
            names = set(z.namelist())
            if "BeeOffice/BeeOffice.exe" not in names:
                errors.append("ZIP 缺少 BeeOffice/BeeOffice.exe")
            for required in REQUIRED_ZIP_LICENSES:
                if required not in names:
                    errors.append(f"ZIP 缺少许可文件: {required}")
            forbidden = sorted(n for n in names if _is_pymupdf_entry(n))
            if forbidden:
                errors.append(
                    "ZIP 含 PyMuPDF（AGPL，仅测试依赖）: "
                    + ", ".join(forbidden[:3])
                )
    except Exception as e:
        errors.append(f"ZIP 打开失败: {e}")
    return errors


def check_cli_zip(path: Path) -> list[str]:
    errors = check_hash_file(path)
    if not path.is_file():
        return errors
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            if bad is not None:
                errors.append(f"beecmd ZIP 损坏，首个错误文件: {bad}")
            names = set(z.namelist())
            for required in REQUIRED_CLI_ENTRIES:
                if required not in names:
                    errors.append(f"beecmd ZIP 缺少文件: {required}")
            forbidden = sorted(n for n in names if _is_pymupdf_entry(n))
            if forbidden:
                errors.append(
                    "beecmd ZIP 含 PyMuPDF（AGPL，仅测试依赖）: "
                    + ", ".join(forbidden[:3])
                )
    except Exception as e:
        errors.append(f"beecmd ZIP 打开失败: {e}")
    return errors


def check_signature(path: Path) -> str:
    if os.name != "nt":
        return "Unknown"
    safe = str(path).replace("'", "''")
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-AuthenticodeSignature -LiteralPath '{safe}').Status"],
            text=True, timeout=30,
        )
        return out.strip() or "Unknown"
    except Exception:
        return "Unknown"


def check_notes(version: str, require_signed: bool = False) -> list[str]:
    path = ROOT / "docs" / f"release-notes-v{version}.md"
    if not path.is_file():
        return [f"缺少 Release Notes: {path}"]
    text = path.read_text(encoding="utf-8")
    errors = [f"Release Notes 缺少披露: {phrase}" for phrase in REQUIRED_NOTES if phrase not in text]
    signature_phrase = "签名状态：已签名" if require_signed else "签名状态：未签名"
    if signature_phrase not in text:
        errors.append(f"Release Notes 缺少签名状态披露: {signature_phrase}")
    return errors


def check_changelog(version: str) -> list[str]:
    path = ROOT / "CHANGELOG.md"
    text = path.read_text(encoding="utf-8")
    if not re.search(rf"^## \[{re.escape(version)}\]", text, re.MULTILINE):
        return [f"CHANGELOG 缺少版本段落: {version}"]
    return []


def check_security() -> list[str]:
    try:
        out = subprocess.check_output(
            [sys.executable, str(ROOT / "tools" / "security_scan.py"), "--json"],
            cwd=str(ROOT), text=True, timeout=60,
        )
        findings = json.loads(out)
    except Exception as e:
        return [f"安全扫描执行失败: {e}"]
    high = [f for f in findings if f.get("severity") == "high"]
    if high:
        return [f"安全扫描存在 high: {f.get('path')}:{f.get('line')} {f.get('kind')}" for f in high]
    guarded = [f for f in findings if f.get("severity") == "guarded"]
    for f in guarded:
        print(f"[WARN] guarded {f.get('kind')} {f.get('path')}:{f.get('line')}")
    return []


def check_coverage() -> list[str]:
    cov = ROOT / "coverage.json"
    if not cov.is_file():
        return ["缺少 coverage.json（先运行 pytest --cov ... --cov-report=json）"]
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "coverage_gate.py"), str(cov)],
            cwd=str(ROOT), text=True, timeout=60,
        )
    except Exception as e:
        return [f"覆盖率门槛执行失败: {e}"]
    return [] if result.returncode == 0 else ["核心覆盖率门槛未通过"]


def check_corpus(strict: bool = False, manifest=None) -> list[str]:
    """语料门禁：已验证样本不得损坏；strict 时还要求无缺失。"""
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        from corpus_check import check_manifest
        path = Path(manifest) if manifest else ROOT / "tests" / "corpus" / "manifest.json"
        if not path.is_file():
            return [f"缺少语料清单: {path}"]
        result = check_manifest(path, strict=strict)
        print(
            f"语料检查: total={result['total']} ready={result['ready']} "
            f"missing={result['missing']} failed={result['failed']}"
        )
        if result["failed"]:
            return [f"语料校验失败 {result['failed']} 项"]
        if strict and result["missing"]:
            return [f"语料缺失 {result['missing']} 项（strict）"]
        return []
    except Exception as exc:
        return [f"语料检查异常: {exc}"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="BeeOffice 发布前检查")
    parser.add_argument("--skip-coverage", action="store_true")
    parser.add_argument("--skip-security", action="store_true")
    parser.add_argument("--require-signed", action="store_true")
    parser.add_argument("--with-corpus", action="store_true", help="执行语料完整性门禁")
    parser.add_argument("--corpus-strict", action="store_true", help="语料缺失也视为失败")
    args = parser.parse_args(argv)

    version = read_version()
    zip_path = ROOT / ZIP_TEMPLATE.format(version=version)
    setup_path = ROOT / "release-archive" / SETUP_TEMPLATE.format(version=version)
    cli_version = read_cli_version()
    cli_zip = CLI_DIST / CLI_ZIP_TEMPLATE.format(version=cli_version)

    errors: list[str] = []
    errors += check_changelog(version)
    errors += check_notes(version, require_signed=args.require_signed)
    errors += check_hash_file(zip_path)
    errors += check_hash_file(setup_path)
    errors += check_zip(zip_path)
    errors += check_cli_zip(cli_zip)
    errors += check_installer_freshness(setup_path)

    sig = check_signature(setup_path)
    print(f"安装包签名状态: {sig}")
    if args.require_signed and sig != "Valid":
        errors.append(f"要求签名，但安装包状态为 {sig}")

    if not args.skip_security:
        errors += check_security()
    if not args.skip_coverage:
        errors += check_coverage()
    if args.with_corpus:
        errors += check_corpus(strict=args.corpus_strict)

    if errors:
        print("\n发布检查失败：")
        for e in errors:
            print(f"  - {e}")
        return 1

    print(f"\n发布检查通过：v{version}")
    print(f"  ZIP:   {zip_path.name}")
    print(f"  Setup: {setup_path.name}")
    print(f"  CLI:   {cli_zip.name} (beecmd v{cli_version})")
    if sig != "Valid":
        print("  [WARN] 安装包未签名；只能按 Beta/Unsigned 发布")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
