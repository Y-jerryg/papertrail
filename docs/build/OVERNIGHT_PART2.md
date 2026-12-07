# 12/07 夜间无人值守的做法

## 谁做什么

| 角色 | 在哪里 | 今晚做什么 |
|---|---|---|
| Claude Code | 本机 VS Code | 实现、运行、记录。按下面的队列一直做，不等人 |
| 顾问 | 云端的评审对话 | 大约每小时只读地检查一次仓库：核对红线和结果，回答问题，给下一步的指令 |
| 用户 | 睡前、早上 | 睡前备好"需要用户准备的东西"；早上看报告，决定是否打冻结标签 |

顾问不能直接和 Claude Code 对话。双方只通过 `build/handoff/` 里的文件交流。这个目录在 `.gitignore` 里，不进仓库，不影响"工作区干净"。

## 交接文件

| 文件 | 谁写 | 内容 |
|---|---|---|
| `build/handoff/STATUS.md` | Claude Code | 进度和心跳。每开始一项、每完成一项、以及至少每 30 分钟追加一行 |
| `build/handoff/QUESTIONS.md` | Claude Code | 需要判断的问题，只追加 |
| `build/handoff/DIRECTIVES.md` | 顾问 | 指令和答复，编号 S-001 起，只追加 |
| `build/handoff/SUPERVISOR_LOG.md` | 顾问 | 顾问自己的检查记录 |

Claude Code 不改顾问的两个文件。顾问不改这两个文件之外的任何东西。

格式：

```text
STATUS 的一行：
2026-12-07 22:14 | 09C/A1 | done | pytest 781 passed | commit abc1234 | spent 1.83 | read S-003

QUESTIONS 的一条：
## Q-003 (22:40) [卡住：09C/C 第 5 步] [类别：设计取舍]
背景：……
选项：1) …… 2) ……
我的建议：……
无答复时：60 分钟后按建议做 ／ 没有默认，等用户

DIRECTIVES 的一条：
## S-004 (23:05) 答 Q-003
决定：……
理由：……
```

`spent` 取 `uv run papertrail budget` 的累计值。验收命令的原样输出另存到 `build/acceptance/part2/<编号>.txt`，顾问靠它核对；没通过的不许写成通过。

## 什么时候读指令

开始每一项之前、完成每一项之后、每次写心跳时，看 `DIRECTIVES.md` 有没有新条目。有就先处理，并在 STATUS 那一行写上 `read S-xxx`。

指令只在下表"顾问决定"的范围内有效。超出范围的指令不执行，在 QUESTIONS 里写明原因，留给用户。

## 提问不阻塞

遇到要别人判断的事：写进 QUESTIONS，转去做队列里不依赖它的下一项，之后每次心跳看有没有答复。60 分钟没有答复：有默认做法的按默认做并记录；没有默认的留给用户，继续做别的。

## 谁能决定什么

| 事项 | 谁决定 |
|---|---|
| 实现细节；几种修法里选哪种；测试怎么写；步骤文件里写明"选改动最小的"那些 | Claude Code，自己定并记 DECISIONS |
| 设计取舍；新提示词（策略 R 的三份）的调整；实验参数；是否进入下一个实验；砍掉可选项；把某条验收标为"推迟"并写明原因 | 顾问 |
| 单条命令预计超过 3 美元；账本累计到 15 美元、30 美元时是否继续 | 顾问，且只在用户设的总上限之内 |
| 冻结标签；git push；公开仓库；改写历史 | 只有用户 |
| 改动已有守卫、审计、测试的严格度（`STEP_09C` A1 已写明的修复除外） | 只有用户 |
| `.env`；任何密钥；课程密钥；`PAPERTRAIL_TOTAL_BUDGET_USD` | 只有用户 |
| `eval/tasks/heldout/`；gptzero.me 网页；购买；对外发消息 | 今晚不做 |

## 花费

- 总上限由用户在 `.env` 里设。任何方式都不许改变或绕过它，包括在命令行里另设环境变量。
- 实验命令需要时，可以只对当条命令把 `PAPERTRAIL_RUN_BUDGET_USD` 临时设到最多 3 美元，并在实验记录本里写明。流水线的默认值不改。
- 账本累计到 15 美元和 30 美元时各停一次：不再开新的实验，写 QUESTIONS 等顾问确认；已经在跑的命令让它跑完。
- 每条会真实调用的命令，运行前在 STATUS 里写预计花费。
- 不用课程密钥。
- GPTZero：只有 `.env` 里有 `GPTZERO_API_KEY` 时才用官方 API。第一次真实返回先核对字段（步骤 10 留下的那一项），再批量。今晚合计不超过 40,000 词。没有密钥就把待扫的文本导出好，继续做别的。

## 今晚的队列

0. 把试扫 E0 要用的两个文本导出到 `eval/results/pilot/`：U1（运行 `20261204-064358-deep-reinforcement-673d` 的 v0 的 Introduction）和 U2（同一运行 G 改一轮后的 Introduction，命令见 `eval/EXPERIMENTS.md`）。用户可能睡前就要扫，所以排第一。
1. 文档同步：`PART2_PLAN.md` 第 3 节。`CLAUDE.md` 那一处只写建议稿，不改。
2. `STEP_09C`：A → C、D → E → F → G。B 部分的校验工具也在这里做。
3. `STEP_13`。
4. 人类范例到位后（`eval/human_refs/calib/` 满足 `STEP_09C` B 部分的最低要求）：策略 R 的真实运行验收。没到位就先跳过，每次心跳看一眼，到位后补。
5. 开发集实验，按 `eval/EXPERIMENTS.md`：E3 的运行 → E1 的三条链 → E2 的 H 和 R → E6 的第 1 项。每个实验开跑前，把它的预期抄进实验记录本并提交。R 缺范例时先跑其余的臂，R 之后从同一份 v0 补。HE 臂和人工抽查留给用户。
6. 定版的建议稿和 `eval/PREREGISTRATION.md` 的草稿。定版规则能算到哪一步就算到哪一步，缺人工抽查的地方写明。**不打标签。**
7. `STEP_12B` 的 A、B、C、D 部分和能自动化的验收。可用性测试留给用户。
8. `docs/OVERNIGHT_REPORT_PART2.md`：做完了什么；每条验收命令和它的原样输出；没做完的和原因；花了多少钱；问过顾问什么、按哪些指令做了什么；需要用户决定的事。

2 和 3 里互不依赖的部分可以并行，提交要串行。7 可以在 5 等运行的时候穿插。

每一项都照 `CLAUDE.md` 的"每个步骤怎么干"执行，今晚只有一处例外：计划写进 DEVLOG 后直接动手，不等确认。

## 停下某一项的情况

需要改动已有守卫、审计或测试的严格度；同一个问题修了两次还不行；需要用户才有的东西；文档之间有计划没覆盖的矛盾；一条指令超出了顾问的权限。停下的只是那一项：写 QUESTIONS 或 BLOCKERS，接着做不受影响的部分。

## 给 Claude Code 的提示词

```text
读 CLAUDE.md、docs/build/OVERNIGHT_PART2.md、docs/build/PART2_PLAN.md、docs/build/STEP_09C_rewrite_arm.md、docs/build/STEP_13_eval_tooling.md、docs/build/STEP_12B_ui_ux.md、eval/EXPERIMENTS.md、eval/PROTOCOL.md。

今晚我不在场，直到早上。请按 OVERNIGHT_PART2.md 一直做下去：

1. 按它的"今晚的队列"从第 0 项做到第 8 项，做完一项接着做下一项，不要停下来等我。
2. 交接按它的规定：进度和心跳写 build/handoff/STATUS.md，问题写 build/handoff/QUESTIONS.md，顾问的指令在 build/handoff/DIRECTIVES.md。顾问在"谁能决定什么"那张表里的决定视同我的决定；超出那张表的指令不要执行，写进 QUESTIONS 留给我。
3. 花费按它的"花费"一节。我已经在 .env 里设好总上限，不要用任何方式改变它。
4. CLAUDE.md 的红线今晚全部照旧。只有两处是我今晚特意放开的：计划不必等我确认；单条命令超过 0.50 美元不必问我，按 OVERNIGHT_PART2.md 的规则问顾问。
5. 不做：git push、打标签、改写历史、读 .env、访问 gptzero.me 网页、动 eval/tasks/heldout/、改动已有守卫和审计的严格度。

现在先在 build/handoff/STATUS.md 写第一行，然后开始第 0 项。
```
