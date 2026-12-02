# beeoffice/plugin_manifest.py
"""用户插件的 manifest 校验、用户目录安装与枚举（R2）。

插件包格式（目录或 ZIP 根目录）::

    beoffice-plugin.json
    my_plugin.py
    ... 可选数据文件

manifest 示例::

    {
      "id": "demo",
      "name": "Demo",
      "version": "1.0.0",
      "entry": "my_plugin.py",
      "author": "...",
      "description": "...",
      "files": [
        {"path": "my_plugin.py", "sha256": "<64 hex>"}
      ]
    }

安全边界：
  - 安装到用户目录，不写应用安装目录；
  - 拒绝绝对路径、`..`、符号链接、超大包；
  - 所有 `.py` 文件必须在 manifest 的 files 中且 hash 匹配；
  - manifest 本身不做自校验（无法自引用），但安装后整体位于用户目录。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

MANIFEST_NAME = "beeoffice-plugin.json"
USER_PLUGIN_DIR_NAME = ".beeoffice_plugins"
MAX_FILES = 300
MAX_TOTAL_BYTES = 100 * 1024 * 1024
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class PluginManifestError(ValueError):
    """manifest/包不合法；调用方应显示为安装失败，不执行代码。"""


@dataclass(frozen=True)
class UserPlugin:
    plugin_id: str
    name: str
    version: str
    entry: Path
    package_root: Path
    manifest: dict

    @property
    def path(self) -> str:
        return str(self.package_root)


def user_plugin_dir() -> Path:
    """用户插件目录；测试可用 BEEOFFICE_USER_PLUGIN_DIR 隔离。"""
    override = os.environ.get("BEEOFFICE_USER_PLUGIN_DIR", "").strip()
    if override:
        return Path(override)
    return Path.home() / USER_PLUGIN_DIR_NAME


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_rel(value: str) -> str:
    raw = str(value).replace("\\", "/").strip()
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise PluginManifestError(f"非法相对路径: {value!r}")
    parts = raw.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise PluginManifestError(f"路径不能包含 . / ..: {value!r}")
    return "/".join(parts)


def _within(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def _quote(value) -> str:
    return str(value).strip()


def _validate_manifest_data(data, package_root: Path) -> dict:
    if not isinstance(data, dict):
        raise PluginManifestError("manifest 必须是 JSON 对象")
    plugin_id = _quote(data.get("id", ""))
    if not ID_RE.fullmatch(plugin_id):
        raise PluginManifestError("id 只能包含字母/数字/_.-，长度 1–64")
    name = _quote(data.get("name", "")) or plugin_id
    version = _quote(data.get("version", ""))
    if not version:
        raise PluginManifestError("缺少 version")
    entry_rel = _safe_rel(_quote(data.get("entry", "")))
    if not entry_rel.endswith(".py"):
        raise PluginManifestError("entry 必须是 .py 文件")

    files_raw = data.get("files")
    if isinstance(files_raw, dict):
        files = {_safe_rel(k): _quote(v) for k, v in files_raw.items()}
    elif isinstance(files_raw, list):
        files = {}
        for item in files_raw:
            if not isinstance(item, dict):
                raise PluginManifestError("files 项必须是对象")
            path = _safe_rel(_quote(item.get("path", "")))
            files[path] = _quote(item.get("sha256", ""))
    else:
        raise PluginManifestError("缺少 files（list 或 dict）")

    entry_path = package_root / entry_rel
    if not entry_path.is_file() or entry_path.is_symlink():
        raise PluginManifestError(f"entry 不存在或不可读: {entry_rel}")
    if not _within(package_root, entry_path):
        raise PluginManifestError("entry 越出插件目录")
    if entry_rel not in files:
        raise PluginManifestError("entry 必须出现在 files 中")

    # 所有 Python 文件都必须声明并校验，避免夹带未声明代码。
    for py in package_root.rglob("*.py"):
        if "__pycache__" in py.parts or py.is_symlink():
            continue
        rel = py.relative_to(package_root).as_posix()
        if rel not in files:
            raise PluginManifestError(f"未声明的 Python 文件: {rel}")

    for rel, expected in files.items():
        if not SHA256_RE.fullmatch(expected):
            raise PluginManifestError(f"非法 sha256: {rel}")
        path = package_root / rel
        if not path.is_file() or path.is_symlink():
            raise PluginManifestError(f"文件不存在或为链接: {rel}")
        if not _within(package_root, path):
            raise PluginManifestError(f"文件越出插件目录: {rel}")
        actual = _sha256(path)
        if actual.lower() != expected.lower():
            raise PluginManifestError(
                f"sha256 不匹配: {rel} expected={expected[:16]}… actual={actual[:16]}…"
            )

    normalized = dict(data)
    normalized["id"] = plugin_id
    normalized["name"] = name
    normalized["version"] = version
    normalized["entry"] = entry_rel
    normalized["files"] = files
    return normalized


def load_manifest(package_root: Path) -> UserPlugin:
    """读取并校验目录中的 manifest；不执行插件代码。"""
    package_root = Path(package_root)
    manifest_path = package_root / MANIFEST_NAME
    if not manifest_path.is_file():
        raise PluginManifestError(f"缺少 {MANIFEST_NAME}")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise PluginManifestError(f"manifest JSON 无效: {e}") from e
    normalized = _validate_manifest_data(data, package_root)
    entry = (package_root / normalized["entry"]).resolve()
    return UserPlugin(
        plugin_id=normalized["id"],
        name=normalized["name"],
        version=normalized["version"],
        entry=entry,
        package_root=package_root.resolve(),
        manifest=normalized,
    )


def list_installed(destination: Optional[Path] = None) -> list[UserPlugin]:
    """枚举用户目录中合法的插件；非法包跳过（不执行）。"""
    root = Path(destination) if destination else user_plugin_dir()
    if not root.is_dir():
        return []
    installed = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        try:
            installed.append(load_manifest(child))
        except PluginManifestError:
            continue
    return installed


def _install_package(package_root: Path, destination: Path) -> UserPlugin:
    manifest = load_manifest(package_root)
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / manifest.plugin_id
    staging = destination / f".staging-{manifest.plugin_id}-{uuid.uuid4().hex[:8]}"
    backup = destination / f".old-{manifest.plugin_id}-{uuid.uuid4().hex[:8]}"
    try:
        shutil.copytree(package_root, staging)
        # 复制后再次校验，避免复制期间被替换。
        _validate_manifest_data(manifest.manifest, staging)
        if target.exists():
            target.rename(backup)
        staging.rename(target)
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        return load_manifest(target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        if backup.exists() and not target.exists():
            backup.rename(target)
        raise


def _safe_zip_members(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    infos = zf.infolist()
    if len(infos) > MAX_FILES:
        raise PluginManifestError(f"插件包文件数超过 {MAX_FILES}")
    total = sum(info.file_size for info in infos)
    if total > MAX_TOTAL_BYTES:
        raise PluginManifestError("插件包解压后超过 100 MB")
    for info in infos:
        name = info.filename.replace("\\", "/")
        if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
            raise PluginManifestError(f"ZIP 含绝对路径: {info.filename}")
        parts = name.split("/")
        if any(part == ".." for part in parts):
            raise PluginManifestError(f"ZIP 含 .. 路径: {info.filename}")
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise PluginManifestError(f"ZIP 含符号链接: {info.filename}")
    return infos


def install_from_dir(source: Path, destination: Optional[Path] = None) -> UserPlugin:
    """从已解压目录安装；source 必须是 manifest 所在目录。"""
    source = Path(source)
    return _install_package(source, Path(destination) if destination else user_plugin_dir())


def install_from_zip(zip_path: Path, destination: Optional[Path] = None) -> UserPlugin:
    """安全解压 ZIP，定位 manifest，安装到用户目录。"""
    zip_path = Path(zip_path)
    if not zipfile.is_zipfile(zip_path):
        raise PluginManifestError("不是有效的 ZIP")
    with tempfile.TemporaryDirectory(prefix="beeoffice-plugin-") as tmp:
        tmp_root = Path(tmp)
        with zipfile.ZipFile(zip_path) as zf:
            infos = _safe_zip_members(zf)
            for info in infos:
                if info.is_dir():
                    continue
                target = tmp_root / info.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        manifests = sorted(tmp_root.rglob(MANIFEST_NAME))
        if not manifests:
            raise PluginManifestError(f"ZIP 缺少 {MANIFEST_NAME}")
        if len(manifests) > 1:
            raise PluginManifestError("ZIP 含多个 manifest，无法确定插件根目录")
        return _install_package(manifests[0].parent, Path(destination) if destination else user_plugin_dir())


def uninstall(plugin_id: str, destination: Optional[Path] = None) -> bool:
    """删除用户目录中的插件；拒绝越出用户目录的 id。"""
    if not ID_RE.fullmatch(str(plugin_id)):
        return False
    root = Path(destination) if destination else user_plugin_dir()
    target = root / str(plugin_id)
    if not target.is_dir() or not _within(root, target):
        return False
    shutil.rmtree(target)
    return True
