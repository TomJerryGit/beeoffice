# tests/unit/test_cloud_sync_safety_v523.py
"""云同步安全回归：远端名穿越、覆盖较新版本、同尺寸漏传、原子下载。

这些用例对应审计报告 SYNC-01/02，都是**不需要联网**的假 storage 测试。
"""
import os
import time
from pathlib import Path


class FakeStorage:
    """内存云盘：记录 remote 字节、mtime、调用轨迹。"""

    def __init__(self, fail_download=False):
        self.remote = {}
        self.meta = {}
        self.uploads = []
        self.downloads = []
        self.fail_download = fail_download

    def upload(self, local_path, remote_path):
        file = Path(local_path)
        self.remote[remote_path] = file.read_bytes()
        self.meta[remote_path] = file.stat().st_mtime
        self.uploads.append(remote_path)
        return True

    def download(self, remote_path, local_path):
        self.downloads.append(remote_path)
        if self.fail_download:
            Path(local_path).write_bytes(b"partial")
            return False
        Path(local_path).write_bytes(self.remote[remote_path])
        return True

    def list_files(self, remote_dir):
        prefix = remote_dir.rstrip("/") + "/"
        return [k[len(prefix):] for k in self.remote if k.startswith(prefix)]

    def get_file_info(self, remote_path):
        data = self.remote.get(remote_path, b"")
        return (len(data), self.meta.get(remote_path, 0))

    def exists(self, remote_path):
        return remote_path in self.remote


def _touch(path: Path, content: bytes, mtime: float):
    path.write_bytes(content)
    os.utime(path, (mtime, mtime))


def _sync(tmp_path, storage, local=None):
    from beeoffice.cloud_sync.engine import sync_folder

    local = local or (tmp_path / "sync")
    local.mkdir(exist_ok=True)
    return sync_folder(storage, local, "/beeoffice")


# ==================== SYNC-01：远端文件名穿越 ====================
def test_remote_traversal_names_are_rejected(tmp_path):
    storage = FakeStorage()
    # 远端返回的名字全部是攻击性/非法相对路径
    storage.remote["/beeoffice/../escape.txt"] = b"x"
    storage.remote["/beeoffice/..\\escape2.txt"] = b"x"
    storage.remote["/beeoffice/C:/escape3.txt"] = b"x"

    result = _sync(tmp_path, storage)

    local = tmp_path / "sync"
    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path / "escape2.txt").exists()
    assert not (tmp_path / "escape3.txt").exists()
    assert not list(local.rglob("*")), "非法远端名不应写出任何文件"
    assert result["skipped"] >= 3
    assert result["reasons"].get("非法远端路径", 0) >= 3


def test_safe_remote_subdirectory_is_written_inside(tmp_path):
    storage = FakeStorage()
    storage.remote["/beeoffice/子目录/ok.txt"] = b"ok"

    result = _sync(tmp_path, storage)

    local = tmp_path / "sync"
    assert (local / "子目录" / "ok.txt").read_bytes() == b"ok"
    assert result["downloaded"] == 1


# ==================== SYNC-02：覆盖/漏传/原子性 ====================
def test_remote_newer_is_not_overwritten(tmp_path):
    local = tmp_path / "sync"
    local.mkdir()
    _touch(local / "a.txt", b"local-old", 1000)

    storage = FakeStorage()
    storage.remote["/beeoffice/a.txt"] = b"remote-new-longer"
    storage.meta["/beeoffice/a.txt"] = time.time()

    result = _sync(tmp_path, storage, local)

    assert storage.remote["/beeoffice/a.txt"] == b"remote-new-longer", (
        "远端较新版本被本地旧版覆盖了"
    )
    assert (local / "a.txt").read_bytes() == b"remote-new-longer"
    assert result["uploaded"] == 0
    assert result["downloaded"] == 1


def test_same_size_remote_newer_conflicts_safely(tmp_path):
    """同尺寸且远端较新：必须比内容；内容不同 → 冲突，不覆盖本地。"""
    local = tmp_path / "sync"
    local.mkdir()
    _touch(local / "a.txt", b"AAA", 1000)

    storage = FakeStorage()
    storage.remote["/beeoffice/a.txt"] = b"BBB"
    storage.meta["/beeoffice/a.txt"] = time.time()

    result = _sync(tmp_path, storage, local)

    assert (local / "a.txt").read_bytes() == b"AAA"
    conflict = local / "a.txt.remote-conflict"
    assert conflict.read_bytes() == b"BBB"
    assert result["conflicts"] == 1
    assert result["up_to_date"] == 0


def test_same_size_equal_content_is_up_to_date(tmp_path):
    """上传后服务器把 mtime 改成“现在”，下次同步不能反复下载/上传。"""
    local = tmp_path / "sync"
    local.mkdir()
    _touch(local / "a.txt", b"AAA", 1000)

    storage = FakeStorage()
    storage.remote["/beeoffice/a.txt"] = b"AAA"
    storage.meta["/beeoffice/a.txt"] = time.time()

    result = _sync(tmp_path, storage, local)

    assert result["up_to_date"] == 1
    assert result["uploaded"] == 0
    assert result["downloaded"] == 0
    assert not (local / "a.txt.remote-conflict").exists()


def test_same_size_local_newer_is_uploaded(tmp_path):
    local = tmp_path / "sync"
    local.mkdir()
    _touch(local / "a.txt", b"BBB", time.time())

    storage = FakeStorage()
    storage.remote["/beeoffice/a.txt"] = b"AAA"
    storage.meta["/beeoffice/a.txt"] = 1_600_000_000  # 真实量级的时间戳

    result = _sync(tmp_path, storage, local)

    assert storage.remote["/beeoffice/a.txt"] == b"BBB"
    assert result["uploaded"] == 1


def test_conflict_preserves_both_sides(tmp_path):
    """时间不可用且大小不同 → 本地保留，远端另存 .remote-conflict。"""
    local = tmp_path / "sync"
    local.mkdir()
    _touch(local / "a.txt", b"AAA", 1000)

    storage = FakeStorage()
    storage.remote["/beeoffice/a.txt"] = b"BBBB"
    storage.meta["/beeoffice/a.txt"] = 0

    result = _sync(tmp_path, storage, local)

    assert (local / "a.txt").read_bytes() == b"AAA"
    conflict = local / "a.txt.remote-conflict"
    assert conflict.read_bytes() == b"BBBB"
    assert result["conflicts"] == 1
    assert result["uploaded"] == 0


def test_failed_download_keeps_local_intact(tmp_path):
    local = tmp_path / "sync"
    local.mkdir()
    _touch(local / "a.txt", b"LOCAL", 1000)

    storage = FakeStorage(fail_download=True)
    storage.remote["/beeoffice/a.txt"] = b"REMOTE"
    storage.meta["/beeoffice/a.txt"] = time.time()

    result = _sync(tmp_path, storage, local)

    assert (local / "a.txt").read_bytes() == b"LOCAL", "下载失败把本地截断了"
    assert not list(local.glob("*.part"))
    assert result["failed"] == 1


def test_webdav_http_date_mtime_is_parsed():
    """WebDAV 的 getlastmodified 是 HTTP 日期串，不能直接 float()。"""
    from beeoffice.cloud_sync.webdav import WebDAVStorage

    class Client:
        def info(self, path):
            return {
                "size": "12",
                "modified": "Wed, 21 Oct 2015 07:28:00 GMT",
            }

    storage = WebDAVStorage({"url": "https://example.com/dav"})
    storage._client = Client()
    size, mtime = storage.get_file_info("/a.txt")

    assert size == 12
    assert mtime > 1_000_000_000
