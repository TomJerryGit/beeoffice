"""R2 插件 manifest / 用户目录安装。"""
import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from beeoffice.plugin_manifest import (
    MANIFEST_NAME,
    PluginManifestError,
    install_from_dir,
    install_from_zip,
    list_installed,
    load_manifest,
    uninstall,
    user_plugin_dir,
)

PLUGIN_CODE = '''\
from beeoffice.plugin_base import Plugin

class ManifestDemo(Plugin):
    name = "ManifestDemo"
    version = "1.0.0"
    description = "manifest test"
    author = "tests"

    def create_widget(self, parent=None):
        from PySide6.QtWidgets import QWidget
        return QWidget(parent)
'''


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_package(root: Path, plugin_id: str = "demo") -> Path:
    pkg = root / "pkg"
    pkg.mkdir()
    entry = pkg / "manifest_demo.py"
    entry.write_text(PLUGIN_CODE, encoding="utf-8")
    manifest = {
        "id": plugin_id,
        "name": "ManifestDemo",
        "version": "1.0.0",
        "entry": entry.name,
        "author": "tests",
        "description": "manifest test",
        "files": [{"path": entry.name, "sha256": _sha(entry)}],
    }
    (pkg / MANIFEST_NAME).write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    return pkg


def test_install_dir_and_uninstall(tmp_path):
    pkg = make_package(tmp_path)
    dest = tmp_path / "user-plugins"
    installed = install_from_dir(pkg, dest)
    assert installed.plugin_id == "demo"
    assert (dest / "demo" / "manifest_demo.py").is_file()

    listed = list_installed(dest)
    assert [p.plugin_id for p in listed] == ["demo"]
    assert load_manifest(dest / "demo").name == "ManifestDemo"

    assert uninstall("demo", dest) is True
    assert not (dest / "demo").exists()
    assert uninstall("../escape", dest) is False


def test_manifest_hash_mismatch_rejected(tmp_path):
    pkg = make_package(tmp_path)
    (pkg / "manifest_demo.py").write_text(
        PLUGIN_CODE + "\n# changed\n", encoding="utf-8"
    )
    with pytest.raises(PluginManifestError, match="sha256"):
        load_manifest(pkg)


def test_manifest_missing_files_rejected(tmp_path):
    pkg = make_package(tmp_path)
    data = json.loads((pkg / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["files"] = []
    (pkg / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PluginManifestError):
        load_manifest(pkg)


def test_manifest_entry_traversal_rejected(tmp_path):
    pkg = make_package(tmp_path)
    data = json.loads((pkg / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["entry"] = "../evil.py"
    (pkg / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PluginManifestError):
        load_manifest(pkg)


def test_zip_install_and_zip_traversal(tmp_path):
    pkg = make_package(tmp_path)
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        for path in pkg.rglob("*"):
            if path.is_file():
                zf.write(path, path.relative_to(pkg).as_posix())
    dest = tmp_path / "user-plugins"
    installed = install_from_zip(good_zip, dest)
    assert installed.plugin_id == "demo"
    assert (dest / "demo" / "manifest_demo.py").is_file()

    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../evil.py", "print('bad')")
    with pytest.raises(PluginManifestError, match="\\.\\."):
        install_from_zip(bad_zip, tmp_path / "other")


def test_plugin_manager_loads_user_plugin(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    pkg = make_package(tmp_path, plugin_id="manifest-demo")
    dest = tmp_path / "user-plugins"
    install_from_dir(pkg, dest)
    monkeypatch.setenv("BEEOFFICE_USER_PLUGIN_DIR", str(dest))
    monkeypatch.setattr("beeoffice.plugin_manifest.user_plugin_dir", lambda: dest)
    from beeoffice.plugin_manager import PluginManager

    manager = PluginManager(None)
    manager.discover_plugins()
    names = [p["name"] for p in manager.plugin_info]
    assert "ManifestDemo" in names
    info = manager.get_plugin_info_by_name("ManifestDemo")
    assert info["source"] == "user"
    assert Path(info["path"]) == dest / "manifest-demo"


def test_user_plugin_dir_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("BEEOFFICE_USER_PLUGIN_DIR", str(tmp_path))
    assert user_plugin_dir() == tmp_path
