# beeoffice/cloud_sync/engine.py
"""
**双向同步引擎**（可配置同步目录 + 上传 + 下载 + 如实计数）。

## 为什么重写这一块（审计报告 §1.6）
原先「立即同步」上传的是 `~/.beeoffice_data` —— 这个目录**全仓只有一处引用、
没有任何写入方**，所以永远是空的：用户配好网盘、点"立即同步"，
只会看到"同步目录为空，没有文件需要上传"。
同时三个适配器的 `download()` **一个调用者都没有**（纯单向、也从不下载）。

## 本模块做什么
1. **可配置的同步目录**（默认 `~/BeeOffice云同步`）：用户往里放文件，
   或点「把当前文档加入同步目录」——从此"同步"有实际内容；
2. **上传**：按策略白名单（`policy.should_upload`）过滤，**如实计数**；
3. **下载**：云端有、本地没有的文件拉下来（首次补上 `download()` 的调用者）；
4. **冲突**：两边都有且分不出先后时**保留本地**，把远端另存为
   `<名>.remote-conflict`，并把冲突**单独计数**；
5. 全程**不删**任何文件（同步不该变成删除器）；跳过项要能说出原因；
6. **下载原子化**：先写同目录 `.part` 临时文件，成功后再 `os.replace`，
   中断不会把本地原文件留成半份；
7. **远端文件名净化**：远端返回的名字一律按相对路径校验，拒绝 `..`、
   绝对路径、盘符、UNC，避免把文件写出同步目录。

## 安全边界
* `list_files()` 返回的是不可信输入（云盘可能被攻陷/伪造）。任何远端文件名
  都必须经过 `_safe_remote_rel()` 和 `_within()` 才能落到本地。
* 本地符号链接不参与同步（避免把链接目标当普通文件上传）。
* 同步目录里的 `.remote-conflict` 副本不再参与上传，防止冲突副本被回传。

设计上把网络层（`storage`）注入进来，因此可以用假 storage 完整测试，
不需要真的连网盘。
"""
import hashlib
import logging
import os
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Tuple

from beeoffice.cloud_sync.policy import should_upload

#: 默认同步目录名（放在用户主目录下，写清楚是干什么的）
DEFAULT_SYNC_DIRNAME = "BeeOffice云同步"

#: 冲突副本后缀：远端版本另存在 `<名>.remote-conflict`，不覆盖本地
CONFLICT_SUFFIX = ".remote-conflict"


def default_sync_dir() -> Path:
    """默认同步目录（`~/BeeOffice云同步`）。"""
    return Path.home() / DEFAULT_SYNC_DIRNAME


# ==================== 远端文件名校验 ====================
def _safe_remote_rel(name: str) -> Optional[Path]:
    """
    把远端文件名转换为**安全的本地相对路径**；非法返回 None。

    拒绝：空名、绝对路径、`..`/`.`、盘符（`C:`）、UNC（`\\\\server\\share`）、
    反斜杠分隔符被统一成 `/` 后再校验，NUL 字符直接拒绝。
    """
    if name is None:
        return None
    raw = str(name)
    if not raw or "\x00" in raw:
        return None

    unified = raw.replace("\\", "/")
    # UNC / 双斜杠开头一律拒绝
    if unified.startswith("//"):
        return None

    p = PurePosixPath(unified)
    if p.is_absolute():
        return None
    # PurePosixPath 不识别 Windows 盘符；第一段含冒号就拒绝
    first = unified.split("/", 1)[0]
    if ":" in first:
        return None

    parts: List[str] = []
    for part in p.parts:
        if part in ("", ".", ".."):
            return None
        if ":" in part:
            return None
        parts.append(part)
    if not parts:
        return None
    return Path(*parts)


def _within(base: Path, candidate: Path) -> bool:
    """candidate 解析后是否仍在 base 内（同时挡住符号链接逃逸）。"""
    try:
        base_resolved = base.resolve()
        candidate_resolved = candidate.resolve()
    except (OSError, RuntimeError):
        return False
    return (
        candidate_resolved == base_resolved
        or base_resolved in candidate_resolved.parents
    )


# ==================== 远端信息（容错） ====================
def _remote_info(storage, remote_path: str) -> Tuple[Optional[int], Optional[float]]:
    """
    取远端 (size, mtime)。

    适配器返回值的约定并不统一（`(size, mtime)` 元组、dict 都可能），
    因此按“数值大小”做容错：小于 10^9 的当字节数，大于 10^9 的当时间戳。
    拿不准就返回 None —— 调用方会把它当成“冲突/不确定”，而不是“已同步”。
    """
    try:
        info = storage.get_file_info(remote_path)
    except Exception as e:  # noqa: BLE001
        logging.debug(f"云同步：读取远端信息失败 {remote_path}: {e}")
        return None, None
    if not info:
        return None, None

    values = info.values() if isinstance(info, dict) else info
    size: Optional[int] = None
    mtime: Optional[float] = None
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if 0 <= value < 1_000_000_000 and size is None:
            size = int(value)
        elif value >= 1_000_000_000 and mtime is None:
            mtime = float(value)
    return size, mtime


def _remote_size(storage, remote_path: str) -> Optional[int]:
    return _remote_info(storage, remote_path)[0]


def _remote_mtime(storage, remote_path: str) -> Optional[float]:
    return _remote_info(storage, remote_path)[1]


def _remote_exists(storage, remote_path: str) -> bool:
    """云端是否存在该文件（适配器没实现 exists 时返回 False，交由上传兜底）。"""
    exists = getattr(storage, "exists", None)
    if not callable(exists):
        return False
    try:
        return bool(exists(remote_path))
    except Exception:  # noqa: BLE001
        return False


def _local_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


# ==================== 决策 ====================
def _classify(remote_size: Optional[int], remote_mtime: Optional[float],
              local_file: Path) -> str:
    """
    两边都有时该怎么处理。

    :return: upload / download / compare / up_to_date / conflict

    原则：**绝不在信息不足时静默覆盖任何一边**。
      * 远端明确更新且大小不同 → download（按"新者胜"；下载仍原子写）；
      * 本地明确更新 → upload；
      * 远端更新但大小相同 → compare（必须比内容，避免把同尺寸修改判成已同步）；
      * 时间相同/未知且大小不同 → conflict（本地保留，远端另存副本）；
      * 时间相同且大小相同 → up_to_date。
    """
    try:
        local_size = local_file.stat().st_size
        local_mtime = local_file.stat().st_mtime
    except OSError:
        return "conflict"

    if remote_mtime is not None:
        if remote_mtime > local_mtime + 1:
            if remote_size is not None and remote_size == local_size:
                return "compare"
            return "download"
        if local_mtime > remote_mtime + 1:
            return "upload"
        if remote_size is not None and remote_size == local_size:
            return "up_to_date"
        return "conflict"

    # 没有可靠 mtime：同尺寸必须比内容，异尺寸不能猜
    if remote_size is not None and remote_size == local_size:
        return "compare"
    return "conflict"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _remote_content_equal(storage, remote_path: str,
                          local_file: Path) -> Optional[bool]:
    """
    同尺寸时比较本地与远端内容。

    :return: True/False；下载失败或无法判断返回 None（调用方按冲突处理）。
    """
    probe = local_file.parent / (
        f".beeoffice-sync-probe-{uuid.uuid4().hex}.tmp"
    )
    try:
        if not storage.download(remote_path, str(probe)):
            return None
        if not probe.is_file():
            return None
        return _sha256_file(probe) == _sha256_file(local_file)
    except Exception as e:  # noqa: BLE001
        logging.warning(f"云同步：内容比较失败 {remote_path}: {e}")
        return None
    finally:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass


# ==================== 原子下载 ====================
def _atomic_download(storage, remote_path: str, dest: Path) -> bool:
    """
    先写同目录 `.part` 临时文件，成功后再 `os.replace`。

    失败/中断时只删临时文件，**本地原文件不受影响**。
    """
    dest = Path(dest)
    tmp = dest.parent / f".{dest.name}.{uuid.uuid4().hex[:8]}.part"
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not storage.download(remote_path, str(tmp)):
            return False
        if not tmp.is_file():
            return False
        os.replace(tmp, dest)
        return True
    except Exception as e:  # noqa: BLE001
        logging.warning(f"云同步：原子下载失败 {remote_path} -> {dest}: {e}")
        return False
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _conflict_target(local_file: Path) -> Path:
    """冲突副本路径：`<名>.remote-conflict`，已存在则追加序号。"""
    base = local_file.with_name(local_file.name + CONFLICT_SUFFIX)
    if not base.exists():
        return base
    for i in range(2, 1000):
        candidate = local_file.with_name(
            f"{local_file.name}{CONFLICT_SUFFIX}-{i}"
        )
        if not candidate.exists():
            return candidate
    return local_file.with_name(
        f"{local_file.name}{CONFLICT_SUFFIX}-{uuid.uuid4().hex[:6]}"
    )


def list_remote(storage, remote_dir: str) -> List[str]:
    """列出云端目录下的文件名（拿不到就返回空列表 —— 不假装成功）。"""
    try:
        names = storage.list_files(remote_dir)
    except Exception as e:  # noqa: BLE001
        logging.warning(f"云同步：列出远端目录失败 {remote_dir}: {e}")
        return []
    return [str(name) for name in (names or [])]


def sync_folder(storage, local_dir, remote_dir: str,
                on_progress=None) -> Dict[str, Any]:
    """
    双向同步一个目录。

    :param storage: 需实现 `upload` / `download` / `list_files`
                    （可选 `exists` / `get_file_info`，用于增量判断）
    :param local_dir: 本地同步目录（不存在会自动创建）
    :param remote_dir: 云端目录（如 "/beeoffice"）
    :return: 计数与明细：{"uploaded", "downloaded", "up_to_date", "skipped",
             "failed", "conflicts", "reasons", "total_local", "total_remote",
             "uploaded_names", "downloaded_names", "conflict_names"}
    """
    local = Path(local_dir)
    result: Dict[str, Any] = {
        "uploaded": 0, "downloaded": 0, "up_to_date": 0,
        "skipped": 0, "failed": 0,
        "conflicts": 0, "reasons": {},
        "total_local": 0, "total_remote": 0,
        "uploaded_names": [], "downloaded_names": [],
        "conflict_names": [],
    }
    try:
        local.mkdir(parents=True, exist_ok=True)
    except Exception as e:  # noqa: BLE001
        logging.error(f"云同步：无法创建同步目录 {local}: {e}")
        result["failed"] += 1
        result["reasons"]["同步目录不可创建"] = 1
        return result

    # ---------- 1. 本地清单（符号链接、冲突副本不参与） ----------
    local_files: Dict[str, Path] = {}
    for file in local.rglob("*"):
        if not file.is_file():
            continue
        if file.is_symlink():
            result["skipped"] += 1
            result["reasons"]["符号链接"] = result["reasons"].get("符号链接", 0) + 1
            continue
        if CONFLICT_SUFFIX in file.name:
            continue
        if not _within(local, file):
            result["skipped"] += 1
            result["reasons"]["路径逃逸"] = (
                result["reasons"].get("路径逃逸", 0) + 1
            )
            continue
        try:
            rel = file.relative_to(local).as_posix()
        except ValueError:
            continue
        local_files[rel] = file

    result["total_local"] = len(local_files)

    # ---------- 2. 远端清单（名字先过安全校验） ----------
    remote_map: Dict[str, str] = {}
    for name in list_remote(storage, remote_dir):
        rel_path = _safe_remote_rel(name)
        if rel_path is None:
            result["skipped"] += 1
            result["reasons"]["非法远端路径"] = (
                result["reasons"].get("非法远端路径", 0) + 1
            )
            logging.warning(f"云同步：拒绝非法远端文件名: {name!r}")
            continue
        key = rel_path.as_posix()
        if key in remote_map:
            result["skipped"] += 1
            result["reasons"]["重复远端路径"] = (
                result["reasons"].get("重复远端路径", 0) + 1
            )
            continue
        remote_map[key] = str(name)
    result["total_remote"] = len(remote_map)

    # ---------- 3. 一次遍历两边 ----------
    all_rels = sorted(set(local_files) | set(remote_map))
    for done, rel in enumerate(all_rels, 1):
        local_file = local_files.get(rel)
        remote_name = remote_map.get(rel)
        remote_path = (
            f"{remote_dir}/{remote_name}" if remote_name is not None
            else f"{remote_dir}/{rel}"
        )

        # 本地独有 → 上传（按策略过滤）
        if local_file is not None and remote_name is None:
            ok, reason = should_upload(local_file)
            if not ok:
                result["skipped"] += 1
                result["reasons"][reason] = result["reasons"].get(reason, 0) + 1
            else:
                try:
                    if storage.upload(str(local_file), remote_path):
                        result["uploaded"] += 1
                        result["uploaded_names"].append(rel)
                    else:
                        result["failed"] += 1
                except Exception as e:  # noqa: BLE001
                    result["failed"] += 1
                    logging.warning(f"云同步：上传失败 {rel}: {e}")

        # 远端独有 → 下载（路径已在远端清单阶段校验过，这里再校验一次）
        elif local_file is None and remote_name is not None:
            dest = local / rel
            if not _within(local, dest) or dest.is_symlink():
                result["skipped"] += 1
                result["reasons"]["路径逃逸"] = (
                    result["reasons"].get("路径逃逸", 0) + 1
                )
            elif _atomic_download(storage, remote_path, dest):
                result["downloaded"] += 1
                result["downloaded_names"].append(rel)
            else:
                result["failed"] += 1

        # 两边都有 → 决策
        elif local_file is not None and remote_name is not None:
            if not _within(local, local_file) or local_file.is_symlink():
                result["skipped"] += 1
                result["reasons"]["路径逃逸"] = (
                    result["reasons"].get("路径逃逸", 0) + 1
                )
                continue

            remote_size, remote_mtime = _remote_info(storage, remote_path)
            decision = _classify(remote_size, remote_mtime, local_file)

            # 策略过滤：即便两边都有，也不把凭据/密钥类文件上传
            if decision == "upload":
                allowed, reason = should_upload(local_file)
                if not allowed:
                    decision = "skip"
                    result["skipped"] += 1
                    result["reasons"][reason] = result["reasons"].get(reason, 0) + 1

            if decision == "skip":
                pass
            elif decision == "compare":
                same = _remote_content_equal(storage, remote_path, local_file)
                if same is True:
                    result["up_to_date"] += 1
                else:
                    conflict_path = _conflict_target(local_file)
                    if _atomic_download(storage, remote_path, conflict_path):
                        result["conflicts"] += 1
                        result["conflict_names"].append(rel)
                    else:
                        result["failed"] += 1
            elif decision == "up_to_date":
                result["up_to_date"] += 1
            elif decision == "upload":
                try:
                    if storage.upload(str(local_file), remote_path):
                        result["uploaded"] += 1
                        result["uploaded_names"].append(rel)
                    else:
                        result["failed"] += 1
                except Exception as e:  # noqa: BLE001
                    result["failed"] += 1
                    logging.warning(f"云同步：上传失败 {rel}: {e}")
            elif decision == "download":
                if _atomic_download(storage, remote_path, local_file):
                    result["downloaded"] += 1
                    result["downloaded_names"].append(rel)
                else:
                    result["failed"] += 1
            else:
                # 冲突：本地不动，远端另存副本；下载失败也只是 failed
                conflict_path = _conflict_target(local_file)
                if _atomic_download(storage, remote_path, conflict_path):
                    result["conflicts"] += 1
                    result["conflict_names"].append(rel)
                else:
                    result["failed"] += 1

        if on_progress:
            on_progress(done, len(all_rels))

    return result


def describe_sync(result: Dict[str, Any]) -> str:
    """把结果说成人话（**不掩饰"什么都没做"/冲突**）。"""
    uploaded = result.get("uploaded", 0)
    downloaded = result.get("downloaded", 0)
    failed = result.get("failed", 0)
    conflicts = result.get("conflicts", 0)
    skipped = result.get("skipped", 0)
    up_to_date = result.get("up_to_date", 0)
    parts = [f"上传 {uploaded} 个", f"下载 {downloaded} 个"]
    if up_to_date:
        parts.append(f"已是最新 {up_to_date} 个")
    if conflicts:
        parts.append(f"冲突 {conflicts} 个（远端副本已另存）")
    if skipped:
        reasons = result.get("reasons") or {}
        detail = "、".join(f"{k}×{v}" for k, v in list(reasons.items())[:3])
        parts.append(f"按策略跳过 {skipped} 个" + (f"（{detail}）" if detail else ""))
    if failed:
        parts.append(f"失败 {failed} 个")

    summary = "；".join(parts)
    if not uploaded and not downloaded and not failed and not conflicts:
        return (
            f"同步目录里没有需要同步的变化（{summary}）。\n\n"
            "提示：把要同步的文件放进同步目录，或用「☁️ 云存储设置」里的"
            "「选择同步目录」换一个目录。"
        )
    if conflicts:
        return (
            f"同步结束，但有冲突：{summary}。\n\n"
            "本地文件未被覆盖；远端版本保存在同目录的 "
            f"`*{CONFLICT_SUFFIX}` 文件中，请人工合并后再同步。"
        )
    if failed:
        return f"同步结束，但有失败：{summary}。"
    return f"同步完成：{summary}。"
