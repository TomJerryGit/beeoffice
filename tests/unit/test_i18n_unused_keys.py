# -*- coding: utf-8 -*-
"""
i18n 语言包：不允许堆积无人引用的翻译键

背景：
    命令面板从 `cmd.*` 改名为 `cmd.palette.*` 之后，
    旧键在语言包里躺了 113 条；加上其它改版遗留，
    一次扫描发现 **159 个键没有任何代码引用**。
    这些死键会让翻译工作量和维护成本持续虚高。

本测试把它变成硬约束：新代码改键名时必须同时删旧键。

允许的例外（动态拼接，无法用字面量扫描发现）：
    · `cmd.palette.<slug>`          —— commands.py 用 f-string 拼
    · `theme.accent.<color>`        —— menus.py 用 f-string 拼
"""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCALES = ROOT / "beeoffice" / "locales"
KEEP_PREFIXES = ("theme.accent.", "cmd.palette.")


def _used_keys() -> set:
    """AST 收集 tr("key", ...) 的字面量 key；不把注释/文档字符串当引用。"""
    keys = set()
    for p in (ROOT / "beeoffice").rglob("*.py"):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Name) and func.id == "tr"):
                continue
            if node.args and isinstance(node.args[0], ast.Constant):
                if isinstance(node.args[0].value, str):
                    keys.add(node.args[0].value)
    return keys


def test_used_keys_exist_in_en():
    """代码里用到的每个 tr key 都必须在 en_US 中，否则英文回退会露出中文/key。"""
    en = json.loads((LOCALES / "en_US.json").read_text(encoding="utf-8"))
    missing = sorted(_used_keys() - set(en))
    assert not missing, f"used keys missing from en_US: {missing[:20]}"


def test_no_new_auto_keys():
    """冻结历史 auto.* 键；新代码必须用语义 key，旧键只能删不能增。"""
    baseline_path = ROOT / "tests" / "unit" / "i18n_auto_baseline.json"
    baseline = set(json.loads(baseline_path.read_text(encoding="utf-8")))
    current = {k for k in _used_keys() if k.startswith("auto.")}
    new_keys = sorted(current - baseline)
    assert not new_keys, (
        f"新增 {len(new_keys)} 个 auto.* 翻译键；请改用语义 key：{new_keys[:20]}"
    )


def _all_source() -> str:
    parts = []
    for p in (ROOT / "beeoffice").rglob("*.py"):
        try:
            parts.append(p.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
    return "\n".join(parts)


def test_no_unused_translation_keys():
    src = _all_source()
    en = json.loads((LOCALES / "en_US.json").read_text(encoding="utf-8"))

    # 注意：源码里既有 tr("k") 也有 tr('k')，只查双引号会误删单引号引用的键
    unused = [
        k for k in en
        if f'"{k}"' not in src and f"'{k}'" not in src
        and not k.startswith(KEEP_PREFIXES)
    ]
    assert not unused, (
        f"发现 {len(unused)} 个无人引用的翻译键（改键名时请同步删除）："
        f"{unused[:10]}"
    )


def test_dynamic_prefixes_are_still_used():
    """例外前缀必须真的还在被动态拼接，否则例外就该取消。"""
    src = _all_source()
    for prefix in KEEP_PREFIXES:
        assert re.search(
            rf'tr\(\s*f"{re.escape(prefix)}\{{', src
        ), f"{prefix} 已不再被动态使用，请从白名单移除"


def test_zh_and_en_key_sets_are_compatible():
    """zh 里出现的键必须都在 en 里（英文不允许缺失）。"""
    en = json.loads((LOCALES / "en_US.json").read_text(encoding="utf-8"))
    zh = json.loads((LOCALES / "zh_CN.json").read_text(encoding="utf-8"))
    missing = sorted(k for k in zh if k not in en)
    assert not missing, f"zh 有而 en 缺：{missing[:10]}"
