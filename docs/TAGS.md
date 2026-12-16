# 版本 / Tag / 分支说明（2026-12-16 冻结基线）

> 目的：解释为什么 `main` 与 `release/5.10` 不能当作同一条版本线，
> 以及今后哪些 ref 才算“发布”。

---

## 1. 两条产品线

| 线 | ref | 版本 | 状态 |
|---|---|---|---|
| 旧/审计线 | `main` | 5.2.3 | **legacy，2026-12-16 起冻结**；`legacy/main-5.2.3-audit` 标记含审计修复的最终提交；不再发布 |
| 唯一发布线 | `release/5.10` | 5.10.7 | **当前发布基线**；`v5.10.7-beta` 指向 2026-12-16 的 Unsigned Beta |
| 历史候选线 | `work/s4-2026-11-05` | 5.8.59 | 已进入 `release/5.10` 的历史，仅保留参考 |

### 关键事实

- 两条线**没有共同祖先**：`git merge-base main release/5.10` 为空；
- 根提交不同（`879e58a` vs `210ec5e`），`release/5.10` 的历史来自 s4，不是 main 的后继；
- `release/5.10` 有 lock/installer/SBOM/第三方声明；main 没有；
- `release/5.10` 不含 `backup.py`/`cloud_sync/engine.py`/`drafts.py`，改用
  `document_sync.py`/`secret_store.py`；`beecmd` 0.5.0 已于 2026-12-16 从 main 移植回来，
  其余模块不能从 main 直接 cherry-pick；
- 因此 **merge / cherry-pick 不是正确操作**，只能选一条线并归档另一条。

---

## 2. Tag 的存量问题

- 截至 2026-12-16（v5.10.7-beta 发布后），仓库有 **60 个 tag、23 个分支引用**
  （含 `legacy/main-5.2.3-audit` 与 `v5.10.7-beta`）；
- `v5.8.35` 指向 `work/s4-2026-11-05`，不是 `main`；
- legacy `main` 根目录有 25 个 `.sha256`，但没有对应 zip（旧线历史遗留）；
- 旧 tag 不能回答“哪个是当前版本”，也不能保证有产物。

### 新规则（从 W0 起）

1. **只有 `release/5.10` 上的 tag 才算发布**；
2. 每个发布 tag 必须对应：zip/installer + beecmd zip + sha256 + SBOM + 发布说明；
3. 旧 tag 保留只读，不再移动、不再新增无产物的 tag；
4. `main` 已冻结；`legacy/main-5.2.3-audit` 只读，不再作为发布源，也不再新增提交；
5. 版本号唯一来源：`beeoffice/__version__.py`；
6. 发布说明/CHANGELOG 必须与 tag 对齐。

---

## 3. 建议的 ref 结构

```
legacy/main-5.2.3-audit      # 旧线归档（只读，2026-12-16）
release/5.10                 # 唯一发布线
v5.10.7-beta                 # 当前 Unsigned Beta；不得标 stable/GA
work/*                       # 仅实验，不产生发布 tag
```

> 清理旧 tag 有风险（会破坏历史构建引用）；本阶段只做“说明 + 冻结”，不批量删除。
> 如果必须清理，先备份 `git tag -l > tags-backup.txt` 与 `git bundle`。

---

## 4. 复核命令

```powershell
git merge-base main release/5.10              # 应为空
git show main:beeoffice/__version__.py        # 5.2.3（已冻结）
git show release/5.10:beeoffice/__version__.py # 5.10.7
git tag --points-at release/5.10              # v5.10.7-beta
git show legacy/main-5.2.3-audit --stat       # 归档的最终提交
```

> 完整 tag 列表用 `git tag --sort=-creatordate` 查看；本文件不复制 46 行清单，避免再次过期。
