# 文档目录

这个文件夹里的文档很多，大部分是构建过程的记录。**组员只需要读前三份。**

## 组员读这三份

| 文档 | 什么时候读 | 多长 |
|---|---|---|
| [`TEAM_OVERVIEW.md`](TEAM_OVERVIEW.md) | 先读。项目是什么、怎么工作、做到哪了、结果如何、还差什么 | 约 5 分钟 |
| [`TEAM_TECHNICAL_BRIEF.md`](TEAM_TECHNICAL_BRIEF.md) | 想知道代码怎么实现、每个数字什么意思、能下什么结论时读。可以整份交给 AI 分析 | 约 20 分钟 |
| [`TEAM_HANDOVER.md`](TEAM_HANDOVER.md) | 要领任务时读。每件事怎么做、谁能做、用哪条命令 | 约 5 分钟 |

准备当"人类读者研究"读者的人：这三份都可以读，但在交回答卷之前不要打开 `runs/`、`examples/runs/`、`eval/results/`，也不要看系统演示。

## 需要时再查

| 文档 | 内容 |
|---|---|
| [`COURSE_FACTS.md`](COURSE_FACTS.md) | 课程要求的原文摘录：评分、截止时间、Track 5 的硬性要求 |
| [`SPEC.md`](SPEC.md) | 系统的完整设计说明 |
| `../eval/PROTOCOL.md`、`../eval/EXPERIMENTS.md` | 评估怎么做、每个实验的设计 |
| `../eval/results/REPORT_MATERIAL.md` | 写 Evaluation.pdf 用的英文素材 |

## 构建过程的记录（一般不用看）

这些是一步步构建时留下的记录，也是 Documentation.pdf 的原始材料。想追查某个决定或某次出错的来龙去脉时再翻。

| 文档 | 内容 |
|---|---|
| `DEVLOG.md` | 按时间的开发日志：每一步做了什么、出了什么问题、怎么修的 |
| `DECISIONS.md` | 每个设计取舍和偏离计划的地方 |
| `BLOCKERS.md` | 卡住的事和已知缺陷，按编号（B-001 起） |
| `PROMPTS_V1.md` | 提示词的文档版，测试会核对它和代码一致，不要移动 |
| `build/` | 每个构建步骤的说明，给 Claude Code 用。继续做步骤 14–17（定版、留出集、交付、彩排）时才需要 |
| `BUILD_GUIDE.md` | 最初的构建指南 |
| `research/` | 关于 AI 文本检测与规避的文献综述 |
| `archive/` | 已经过时的阶段性报告和早期说明，留作备查 |

## 用 Claude Code 继续干活

先让它读仓库根目录的 `CLAUDE.md`，里面有红线和每一步的做法。
