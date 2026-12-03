---
name: step
description: Execute one numbered step of the PaperTrail build guide (docs/build/STEP_NN_*.md)
argument-hint: [two-digit step number, e.g. 05]
disable-model-invocation: true
---

执行构建步骤 $ARGUMENTS。

1. 在 `docs/build/` 里找到编号为 $ARGUMENTS 的步骤文件（文件名形如 `STEP_NN_name.md`，其中 NN 就是这个编号），完整读完；再读它"先读"一栏列出的 `docs/SPEC.md` 章节和其他文件。找不到该文件就停下告诉我。
2. 读 `docs/DEVLOG.md` 最后两条记录和 `docs/BLOCKERS.md`，了解上一步留下了什么。
3. 先给我实施计划：要新建或修改哪些文件、每个文件负责什么、打算怎么验证、预计会不会花 API 费用以及大约多少。**然后停下等我确认。**
4. 我确认后实施。遵守 `CLAUDE.md` 的红线；步骤文件里没要求的功能不要做。
5. 运行该步骤"验收"一节的全部命令，把每条命令和关键输出原样贴出来。有失败就按 `CLAUDE.md` 的"出问题时"处理，直到通过或明确需要我决定。
6. 按模板更新 `docs/DEVLOG.md`（必要时更新 `docs/DECISIONS.md`、`docs/BLOCKERS.md`、`eval/failures.jsonl`）。
7. `git add` 并提交，不要 push。最后用三行告诉我：完成了什么、哪些验收项需要我人工检查、有什么遗留问题。
