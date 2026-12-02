# beeoffice/plugin_manager.py
"""
插件管理器：负责扫描、加载、管理所有插件
"""
import importlib
import importlib.util
import inspect
import logging
import pkgutil
from pathlib import Path
from typing import List, Dict, Any

from beeoffice.plugin_base import Plugin, USER_PLUGIN_MARKER
from beeoffice.plugin_manifest import list_installed
from beeoffice.i18n import tr


class PluginManager:
    """插件管理器"""

    def __init__(self, parent=None):
        """
        :param parent: 主窗口实例（BeeApp）
        """
        self.parent = parent
        self.plugins: List[Plugin] = []          # 插件实例列表
        self.plugin_info: List[Dict[str, Any]] = []  # 插件元信息列表
        self._loaded = False

    # ---------- 发现插件 ----------
    # 冻结（PyInstaller）环境下兜底的插件清单：
    # 打包后模块在归档里，磁盘上没有 beeoffice/plugins 目录，
    # 目录扫描必然空转。这份清单必须与新插件保持同步。
    BUILTIN_PLUGIN_MODULES = (
        "beewrite_plugin",
        "beesheet_plugin",
        "beeshow_plugin",
        "pdf_annotator_plugin",
    )

    # 依赖可选组件的插件：缺依赖时不注册，避免"菜单在、点了报错"。
    # 蜜演插件的包装模块本身不 import WebEngine（延迟导入），
    # 所以精简版里它照样能被导入——直到用户点"新建演示"才炸。
    OPTIONAL_PLUGIN_REQUIREMENTS = {
        "beeshow_plugin": (
            "PySide6.QtWebEngineWidgets",
            "PySide6.QtWebEngineCore",
        ),
    }

    @classmethod
    def _deps_available(cls, name) -> bool:
        """检查插件的可选依赖是否齐全（精简版会缺 WebEngine）。"""
        for module in cls.OPTIONAL_PLUGIN_REQUIREMENTS.get(name, ()):
            try:
                importlib.import_module(module)
            except Exception:
                logging.info(
                    f"插件 {name} 缺少依赖 {module}，跳过加载"
                    "（精简版不含蜜演）"
                )
                return False
        return True

    def _collect_plugin_module_names(self, plugins_path=None):
        """
        列出需要导入的插件模块名。

        冻结环境下 `Path(__file__).parent / "plugins"` 不存在
        （模块在 PYZ 归档里），此时回退到内置清单——
        否则打包版会"共加载 0 个插件"：四个模块全部消失，
        界面还在，但新建文档 / 表格 / 演示都点不出来。

        另外过滤掉**可选依赖缺失**的插件：精简版不含 WebEngine 时，
        蜜演不该被注册，否则菜单里有入口、点下去才报错。

        :param plugins_path: 仅测试用，可指定一个不存在的路径来模拟冻结环境
        """
        plugins_path = plugins_path or (Path(__file__).parent / "plugins")
        if not plugins_path.exists():
            logging.info(
                "冻结环境：插件目录不可用，改用内置插件清单 "
                f"({len(self.BUILTIN_PLUGIN_MODULES)} 个)"
            )
            names = list(self.BUILTIN_PLUGIN_MODULES)
        else:
            names = []
            for module_info in pkgutil.iter_modules([str(plugins_path)]):
                name = module_info.name
                if name.startswith("_"):
                    continue
                if not self._is_plugin_module(plugins_path, name):
                    continue
                names.append(name)

        return [n for n in names if self._deps_available(n)]

    def discover_plugins(self) -> None:
        """
        扫描 beeoffice/plugins 包，寻找 Plugin 子类。

        v5.0.6（性能）：**只导入真正的插件模块**。

        背景：原实现 import 目录下每一个模块（86 个），把 Mixin、引擎、
        对话框全部拉进来——连带 pandas / numpy / PyMuPDF / matplotlib。
        实测该步骤耗时 **7.9 秒**，而且发生在窗口 show() 之后的 50ms，
        表现为"窗口出来了但点不动"。

        判定规则（见 _is_plugin_module）：
          1. 内置插件包装器：文件名以 `_plugin` 结尾；
          2. 用户插件：文件首行带 USER_PLUGIN_MARKER（插件市场安装）。
        其余模块在被真正使用到时才 import。
        """
        names = self._collect_plugin_module_names()
        if not names:
            logging.warning(tr("auto.plugin_manager.31ac7b76", "没有找到任何插件模块"))
            return

        skipped = 0
        imported = 0
        for name in names:
            module_name = f"beeoffice.plugins.{name}"
            try:
                module = importlib.import_module(module_name)
                self._register_plugins_from_module(module)
                imported += 1
            except Exception as e:
                logging.error(f"加载插件模块 {module_name} 失败: {e}")

        logging.info(f"插件扫描完成：导入 {imported} 个插件模块")
        self._discover_user_plugins()

    def _discover_user_plugins(self) -> None:
        """从用户插件目录加载 manifest 插件；不写应用目录。"""
        import sys as _sys

        for manifest in list_installed():
            module_name = f"_beeoffice_user_plugin_{manifest.plugin_id}"
            try:
                if str(manifest.package_root) not in _sys.path:
                    _sys.path.insert(0, str(manifest.package_root))
                spec = importlib.util.spec_from_file_location(
                    module_name, manifest.entry
                )
                if spec is None or spec.loader is None:
                    raise ImportError("无法创建模块 spec")
                module = importlib.util.module_from_spec(spec)
                _sys.modules[module_name] = module
                spec.loader.exec_module(module)
                self._register_plugins_from_module(
                    module,
                    source="user",
                    path=str(manifest.package_root),
                    plugin_id=manifest.plugin_id,
                )
            except Exception as e:
                logging.error(f"加载用户插件 {manifest.plugin_id} 失败: {e}")
                _sys.modules.pop(module_name, None)

    @staticmethod
    def _is_plugin_module(plugins_path: Path, name: str) -> bool:
        """判断某个模块是否需要在启动时导入（见 discover_plugins 说明）。"""
        if name.endswith("_plugin"):
            return True
        candidate = plugins_path / f"{name}.py"
        try:
            with open(candidate, "r", encoding="utf-8", errors="ignore") as f:
                head = f.read(4096)
            return head.lstrip("\ufeff").startswith(USER_PLUGIN_MARKER)
        except OSError:
            return False

    def _register_plugins_from_module(
        self, module, source: str = "builtin", path: str = "", plugin_id: str = ""
    ) -> None:
        """从模块中查找 Plugin 子类并实例化"""
        for name, obj in inspect.getmembers(module, inspect.isclass):
            # 必须是 Plugin 的子类，且不能是 Plugin 本身
            if not issubclass(obj, Plugin) or obj is Plugin:
                continue
            # 跳过在其他模块中导入的 Plugin 子类（只处理当前模块定义的）
            if obj.__module__ != module.__name__:
                continue
            try:
                plugin = obj(parent=self.parent)
                if any(
                    info.get("name") == plugin.name
                    for info in self.plugin_info
                ):
                    logging.warning(f"插件重名，跳过：{plugin.name}")
                    continue
                self.plugins.append(plugin)
                self.plugin_info.append({
                    "name": plugin.name,
                    "version": plugin.version,
                    "description": plugin.description,
                    "author": plugin.author,
                    "enabled": plugin.is_enabled(),
                    "instance": plugin,
                    "source": source,
                    "path": path,
                    "plugin_id": plugin_id,
                })
                logging.info(f"发现插件: {plugin.name} v{plugin.version}")
            except Exception as e:
                logging.error(f"实例化插件 {name} 失败: {e}")

    # ---------- 加载插件 ----------
    def load_plugins(self) -> None:
        """加载所有已发现的插件（调用注册命令和生命周期钩子）"""
        if self._loaded:
            logging.warning(tr("auto.plugin_manager.003cda33", "插件已加载，跳过重复调用"))
            return

        for plugin in self.plugins:
            # 调用 on_load 钩子
            try:
                plugin.on_load()
            except Exception as e:
                logging.error(f"插件 {plugin.name} on_load 失败: {e}")

            # 注册命令到命令面板（延迟到命令面板实际打开时再注册）
            # 这里不直接注册，由 commands.py 在构建时遍历插件注册
            # 但也可以在此处进行预注册（若命令面板为全局单例）

        self._loaded = True
        logging.info(f"共加载 {len(self.plugins)} 个插件")

    # ---------- 查询接口 ----------
    def get_plugin_by_name(self, name: str) -> Plugin:
        """根据名称查找插件"""
        for plugin in self.plugins:
            if plugin.name == name:
                return plugin
        return None

    def get_plugin_info_by_name(self, name: str) -> Dict[str, Any]:
        """根据名称查找插件元信息"""
        for info in self.plugin_info:
            if info["name"] == name:
                return info
        return None

    def get_enabled_plugins(self) -> List[Plugin]:
        """返回所有已启用的插件"""
        return [p for p in self.plugins if p.is_enabled()]

    def count(self) -> int:
        """返回插件总数"""
        return len(self.plugins)

    # ---------- 卸载插件 ----------
    def unload_plugin(self, name: str) -> bool:
        """卸载指定插件"""
        plugin = self.get_plugin_by_name(name)
        if not plugin:
            return False
        try:
            plugin.on_close()
        except Exception as e:
            logging.error(f"插件 {name} 卸载失败: {e}")
        try:
            self.plugins.remove(plugin)
        except ValueError:
            pass
        # 移除元信息
        self.plugin_info = [info for info in self.plugin_info if info["name"] != name]
        logging.info(f"已卸载插件: {name}")
        return True

    # ---------- 关闭全部插件 ----------
    def close_all(self) -> None:
        """关闭所有插件，释放资源"""
        for plugin in list(self.plugins):
            try:
                plugin.on_close()
            except Exception as e:
                logging.error(f"关闭插件 {plugin.name} 失败: {e}")

    def __repr__(self) -> str:
        return f"<PluginManager: {len(self.plugins)} plugins>"