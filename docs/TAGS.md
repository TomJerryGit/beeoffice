# 版本 / Tag / 分支说明（2026-12-16 归档基线）

> 目的：说明已归档的 `main`（5.8.x）、独立保留的 v5.2.3 审计线与唯一发布线
> `release/5.10`；今后只有 `release/5.10` 上的 tag 才算发布。

---

## 1. 分支与归档线

| 线 | ref | 版本 | 状态 |
|---|---|---|---|
| 归档 main | `main` | 5.8.59 | **legacy，2026-12-16 起归档**；归档提交 `28d427c`；保留全部历史，不再开发或发布 |
| v5.2.3 审计线（独立历史） | tag `legacy/main-5.2.3-audit`；本地分支 `legacy/main-5.2.3-line` | 5.2.3 | 2026-12-16 归档；最终提交 `856eb71`；与 `release/5.10` 无共同祖先，不参与发布 |
| 唯一发布线 | `release/5.10` | 5.10.8 | **当前发布基线**；`v5.10.8-beta` 指向 2026-12-16 的 Unsigned Beta |
| 历史候选线 | `work/s4-2026-11-05` | 5.8.59 | 仅保留参考；其代码史已进入 `release/5.10` |

### 关键事实

- `main` 归档自 5.8.59 线（含 `v5.8.58` 之后的两个修复提交）。归档提交的父提交
  `b57d676` 是 `release/5.10` 的祖先：归档保留了全部历史，不是历史重写。
- v5.2.3 审计线（tag）与 `release/5.10` **没有共同祖先**，不要 merge/cherry-pick；
  它当前只用于审计追溯。`beecmd` 0.5.0 已于 2026-12-16 从该审计线移植回发布线，
  其余模块不能从该线直接 cherry-pick。
- `release/5.10` 使用 `document_sync.py`/`secret_store.py` 等；`main` 不用于发布。
- 远端 `main` 归档提交为 `28d427c`（2026-12-16），之后不再新增提交。

---

## 2. Tag 与 ref 的存量

- 截至 2026-12-16：**本地 61 个 tag / 12 条分支；远端 59 个 tag / 10 条分支**。
  仅本地 tag：`v5.8.14-beta-baseline`、`v5.8.5`；仅本地分支：
  `backup/local-520-2026-11-02`、`legacy/main-5.2.3-line`。
- `v5.8.35` 指向 `work/s4-2026-11-05`，不是当前发布线；
- 旧 tag 不能回答“哪个是当前版本”，也不能保证有产物；发布以 `release/5.10` 上的
  tag 与发布页资产为准。

### 新规则（从 W0 起）

1. **只有 `release/5.10` 上的 tag 才算发布**；
2. 每个发布 tag 必须对应：zip/installer + beecmd zip + sha256 + SBOM + 发布说明；
3. 旧 tag 保留只读，不再移动、不再新增无产物的 tag；
4. `main` 与 `legacy/main-5.2.3-audit` 均已归档，只读；不再作为发布源，也不再新增提交；
5. 版本号唯一来源：`beeoffice/__version__.py`；
6. 发布说明/CHANGELOG 必须与 tag 对齐；
7. 归档 `main` 的 README 只指向 `release/5.10`，不承担功能说明或发布承诺。

---

## 3. 建议的 ref 结构

```
main                         # 5.8.59 legacy 归档（只读，2026-12-16）
legacy/main-5.2.3-audit      # v5.2.3 审计线 tag（只读）
legacy/main-5.2.3-line       # 仅本地浏览分支
release/5.10                 # 唯一发布线
v5.10.8-beta                 # 当前 Unsigned Beta；不得标 stable/GA
work/*                       # 仅实验，不产生发布 tag
```

> 清理旧 tag 有风险（会破坏历史构建引用）；本阶段只做“说明 + 归档”，不批量删除。
> 如果必须清理，先备份 `git tag -l > tags-backup.txt` 与 `git bundle`。

---

## 4. 复核命令

```powershell
git merge-base legacy/main-5.2.3-audit release/5.10   # 应为空（独立历史）
git merge-base main release/5.10                       # 应存在；归档前 main 是发布线祖先
git show main:beeoffice/__version__.py                 # 5.8.59（已归档）
git show release/5.10:beeoffice/__version__.py          # 5.10.8
git rev-parse v5.10.8-beta^{}                          # 5.10.8 发布提交；分支可继续前进
git show legacy/main-5.2.3-audit --stat                # v5.2.3 审计线最终提交
```

> 完整 tag 列表用 `git tag --sort=-creatordate` 查看；本文件不复制完整清单，避免再次过期。
