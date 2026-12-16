# beeoffice/utils.py
"""通用工具函数模块"""
import os
import sys
import json
import uuid
import platform
import logging
from contextlib import contextmanager
from pathlib import Path
from beeoffice.i18n import tr


def get_memory_usage() -> float:
    """
    获取当前进程的内存使用量（MB）
    返回 -1 表示无法获取
    """
    try:
        import psutil
        process = psutil.Process(os.getpid())
        return process.memory_info().rss / 1024 / 1024
    except ImportError:
        logging.warning(tr("auto.utils.1fa7999b", "未安装 psutil，无法获取内存使用"))
        return -1
    except Exception as e:
        logging.error(f"获取内存使用失败: {e}")
        return -1


def print_memory(tag: str = ""):
    """打印当前内存占用（仅调试模式下输出）"""
    if not __debug__:
        return
    mb = get_memory_usage()
    if mb > 0:
        logging.debug(f"🐝 内存 [{tag}]: {mb:.1f} MB")


def normalize_path(path: str) -> str:
    r"""
    规范化路径：
    - Windows 下处理超过 260 字符的长路径（添加 \\\\?\\ 前缀）
    - 统一路径分隔符
    """
    if not path:
        return path
    try:
        if platform.system() == 'Windows' and len(path) > 260:
            if not path.startswith('\\\\?\\'):
                return '\\\\?\\' + os.path.abspath(path)
        return path
    except Exception as e:
        logging.error(f"路径规范化失败: {e}")
        return path


def safe_filename(name: str) -> str:
    """
    将字符串转为安全的文件名：
    - 移除 Windows/Linux 下不合法的字符
    - 限制长度不超过 200 字符
    """
    if not name:
        return "untitled"
    illegal_chars = '<>:"/\\|?*'
    for ch in illegal_chars:
        name = name.replace(ch, '_')
    # 移除控制字符
    name = ''.join(c for c in name if ord(c) >= 32)
    name = name.strip().rstrip('.')
    if not name:
        name = "untitled"
    return name[:200]


def human_readable_size(size_bytes: int) -> str:
    """将字节数转为人类可读的大小字符串"""
    if size_bytes < 0:
        return "未知"
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"


def ensure_dir(path) -> bool:
    """确保目录存在，返回是否成功"""
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
        return True
    except Exception as e:
        logging.error(f"创建目录失败 {path}: {e}")
        return False


def get_app_data_dir() -> Path:
    """获取应用数据目录（跨平台）"""
    home = Path.home()
    if platform.system() == 'Windows':
        base = Path(os.environ.get('APPDATA', home))
    elif platform.system() == 'Darwin':
        base = home / 'Library' / 'Application Support'
    else:
        base = Path(os.environ.get('XDG_DATA_HOME', home / '.local' / 'share'))
    app_dir = base / 'BeeOffice'
    ensure_dir(app_dir)
    return app_dir


def is_frozen() -> bool:
    """判断是否在 PyInstaller 打包后的环境中运行"""
    return getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS')


def get_resource_path(relative_path: str) -> str:
    """
    获取资源文件的绝对路径，兼容打包和源码运行：
    - 打包后：使用 sys._MEIPASS
    - 源码运行：使用当前文件所在目录
    """
    if is_frozen():
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).parent.parent
    return str(base / relative_path)

def atomic_write_text(path, text: str, encoding: str = "utf-8") -> bool:
    """原子写入文本：临时文件 + os.replace，失败不破坏原文件。"""
    target = Path(path)
    tmp_path = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.parent / (
            f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
        )
        with open(tmp_path, "x", encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target)
        return True
    except Exception as e:  # noqa: BLE001
        logging.error(f"原子写入失败 {target}: {e}")
        try:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return False


def atomic_write_json(path, obj, indent: int = 2) -> bool:
    """原子写入 JSON（序列化在打开文件前完成）。"""
    try:
        text = json.dumps(obj, indent=indent, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        logging.error(f"JSON 序列化失败 {path}: {e}")
        return False
    return atomic_write_text(path, text)


@contextmanager
def atomic_replace(target):
    """给“必须由第三方库按路径保存”的场景提供原子覆盖。

    用法::

        with atomic_replace(target) as tmp:
            doc.save(str(tmp))          # 库只会看到临时路径

    临时文件与目标同目录、同扩展名；正常退出后 os.replace，任何异常都删除临时
    文件并继续抛出，目标文件保持原样。该函数由 beecmd 的表格清洗等命令行路径
    使用，和主线的安全写入语义保持一致。
    """
    target = Path(target)
    tmp_path = target.parent / (
        f".{target.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp{target.suffix}"
    )
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # "x" 独占创建：名字带 pid+uuid，正常不会撞；撞了也应快速失败而不是覆盖
        with open(tmp_path, "x", encoding="utf-8"):
            pass
        yield tmp_path
        try:
            with open(tmp_path, "rb") as f:
                os.fsync(f.fileno())
        except OSError:
            pass
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
