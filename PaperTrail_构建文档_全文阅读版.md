# PaperTrail 构建文档（全文阅读版，MVP 版）

> 这是把套件里的主要文档按阅读顺序拼在一起的版本，只用于通读。**以 `papertrail/` 里的各个文件为准**，修改时改那些文件，不要改这一份。
> 生成时间：2026-12-03 晚（第四版：MVP 版，两条下半场流程）。

## 目录

1. 从这里开始（MVP 版）（`START_HERE.md`）
2. PaperTrail 构建指南（总览，MVP 版）（`docs/BUILD_GUIDE.md`）
3. 步骤 00：准备（你自己做，Claude Code 做不了）（`docs/build/STEP_00_prepare.md`）
4. 步骤 01：项目骨架、自检命令、持续集成（`docs/build/STEP_01_skeleton.md`）
5. 步骤 02：数据契约与运行存档（`docs/build/STEP_02_contracts_store.md`）
6. 步骤 03：LLM 网关、缓存与预算账本（`docs/build/STEP_03_llm_gateway.md`）
7. 步骤 04：文献工具，加一条端到端薄切片（`docs/build/STEP_04_literature_tools.md`）
8. 步骤 05：文献搜集 agent（scout）与证据抽取（`docs/build/STEP_05_scout_evidence.md`）
9. 步骤 06：想法生成、查新、由人选择（`docs/build/STEP_06_ideation.md`）
10. 步骤 07：提纲、写初稿、事实核查，冻结 v0（`docs/build/STEP_07_draft_verify.md`）
11. 步骤 08：风格诊断器与校准（`docs/build/STEP_08_style_linter.md`）
12. 步骤 09：修改循环与"不作弊"守卫（`docs/build/STEP_09_revise_loop.md`）
13. 步骤 09B：humanizer 重写 agent（策略 H，下半场的第二条流程）（`docs/build/STEP_09B_humanizer_agent.md`）
14. 步骤 10：GPTZero 打分（接口、人工导入、扫描计划）（`docs/build/STEP_10_gptzero.md`）
15. 步骤 11：用 LangGraph 接成整条流水线，命令行端到端（`docs/build/STEP_11_graph_cli.md`）
16. 步骤 12：网页界面（Streamlit）（`docs/build/STEP_12_ui.md`）
17. 步骤 13：评估工具与数据（`docs/build/STEP_13_eval_tooling.md`）
18. 步骤 14：开发集实验、调参、冻结（`docs/build/STEP_14_dev_experiments_freeze.md`）
19. 步骤 15：留出集正式评估（`docs/build/STEP_15_heldout_eval.md`）
20. 步骤 16：课程交付物、干净检出测试、公开仓库（`docs/build/STEP_16_deliverables.md`）
21. 步骤 17：彩排与现场预案（`docs/build/STEP_17_rehearsal.md`）
22. PaperTrail 技术规范（SPEC v1.1，2026-12-03 晚，MVP 版）（`docs/SPEC.md`）
23. 评估协议（PROTOCOL v1.0，2026-12-03）（`eval/PROTOCOL.md`）
24. 提示词 v1（PROMPTS_V1）（`docs/PROMPTS_V1.md`）
25. 设计决定记录（DECISIONS）（`docs/DECISIONS.md`）
26. 课程硬性要求（COURSE_FACTS）（`docs/COURSE_FACTS.md`）
27. 给队友的说明（TEAM_BRIEF）（`docs/TEAM_BRIEF.md`）
28. PaperTrail：给 Claude Code 的项目说明（`CLAUDE.md`）


---

<!-- 来源文件：START_HERE.md -->

# 从这里开始（MVP 版）

这个文件夹是 PaperTrail 的构建套件，也就是项目仓库的初始内容。按 `docs/build/STEP_00_prepare.md` 的 C 节把压缩包 `PaperTrail_BuildKit.zip` 解到 `D:\Dev`，得到 `D:\Dev\papertrail`。

## 现在的目标

先做 MVP：步骤 00 到 12，加上 09B。做完后有一个能从题目跑到终稿的系统，下半场两条流程都能用，有界面，有 GPTZero 的人工打分记录。评估和课程交付（步骤 13–17）等你和小组商量之后再做。

## 怎么走

1. 自己做完 `docs/build/STEP_00_prepare.md`（约 1 小时）。
2. 在 `D:\Dev\papertrail` 启动 Claude Code，输入 `/step 01`。
3. 每完成一步：做该步骤的"人工验收"，然后输入 `/clear`，再输入下一步，顺序是 01、02、03、04、05、06、07、08、09、09B、10、11、12。
4. 每一步先读步骤文件开头的"为什么要做这一步"，再让 Claude Code 动手。

## 已经定下的事

| 事项 | 决定 |
|---|---|
| 开发方式 | 你一个人用 Claude Code 做 |
| 架构 | LangGraph 固定流程；文献检索和策略 H 的重写各是一个 agent |
| 下半场 | 两条流程都做：策略 O（定向修改循环）、策略 H（humanizer 重写 agent） |
| Experiments 一节 | 写计划，不写结果 |
| GPTZero | 网页人工扫描加截图 |
| 密钥与预算 | 用你个人的 API；课程的全队密钥先不动 |
| 模型 | 你自己选，步骤 03 之前定；通过环境变量配置 |
| 仓库 | 你自己的 GitHub 账号 |
| AI 使用说明 | 配置项，默认关闭 |
| 评估框架 | 保留 Q1–Q3 三个问题；五组对照 B0、v0、G、O、H |

还没定、等你和小组商量的事：论文方向、评估题目、最终交付用的密钥和模型、Teams.pdf、展示分工。开发时用 `eval/tasks/dev/` 里的 4 个任务当工作样例。

## 什么是验证过的，什么不是

- **验证过**：课程要求逐条对照了 PDF 和公告原文；`reference/` 里三个模块的 29 个 golden 用例在 Linux 的 Python 3.13 上跑通（上一版的 23 个另在 Python 3.10 上跑通），包括策略 H 要用的增量守卫；arXiv 接口参数、Claude Code 的安装与用法、humanizer 项目页面的说明均来自官方页面（2026-12-03）。
- **没有验证**：这套系统还没有在任何机器上运行过。策略 H 没有运行过，上游 `SKILL.md` 的全文我没有读过。所有成本、耗时、阈值都是估算或初值。LangChain / LangGraph 的具体写法以你机器上安装的版本和课程示例代码为准。完整清单在 `docs/BUILD_GUIDE.md` 第 6 节。

## 卡住了怎么办

先看该步骤文件末尾的"常见问题与最优处理"。还不行，把这五样东西发给我：哪个步骤；完整的命令和报错；`uv run papertrail doctor` 的输出；Claude Code 试过什么；DEVLOG 里相关的那一条。不要贴 `.env` 的内容。

## 文件一览

```
START_HERE.md              本文件
CLAUDE.md                  Claude Code 每次会话自动加载的规矩
.claude/settings.json      禁止 Claude Code 读取 .env；git push 前询问
.claude/skills/step/       自定义命令 /step NN
.env.example  .gitignore
docs/BUILD_GUIDE.md        总览、路线、工作方法、排错、这一版改了什么
docs/build/STEP_00…12、09B MVP 的十四个步骤
docs/build/STEP_13…17      评估与交付（暂缓）
docs/SPEC.md               技术规范
docs/PROMPTS_V1.md         系统内部提示词初版
docs/COURSE_FACTS.md       课程硬性要求
docs/DEVLOG.md  DECISIONS.md  BLOCKERS.md  TEAM_BRIEF.md
eval/PROTOCOL.md           评估方案（第二部分用）
eval/tasks/                4 个开发任务、留出任务模板
reference/                 已跑通的参考实现与 golden 用例
```


---

<!-- 来源文件：docs/BUILD_GUIDE.md -->

# PaperTrail 构建指南（总览，MVP 版）

> SC6117 Capstone Track 5，一个人用 Claude Code 构建。2026-12-03 晚按开发者的决定改版，改了什么见第 9 节。
> 这份文件讲整体：要做成什么、按什么顺序、怎么和 Claude Code 配合、出问题怎么办。每个步骤的细节在 `docs/build/STEP_NN_*.md`。

## 1. 这套文档怎么用

| 文件 | 给谁看 | 作用 |
|---|---|---|
| `START_HERE.md` | 你 | 五分钟上手 |
| `docs/BUILD_GUIDE.md`（本文件） | 你、队友 | 全局地图、节奏、方法 |
| `docs/build/STEP_00` … `STEP_17`、`STEP_09B` | 你和 Claude Code | 每一步：为什么做、做什么、提示词、验收、常见问题、要记录什么 |
| `docs/SPEC.md` | Claude Code、你 | 系统的精确定义 |
| `docs/PROMPTS_V1.md` | Claude Code | 系统内部各环节提示词的初版 |
| `docs/COURSE_FACTS.md` | 所有人 | 课程硬性要求的原文摘录 |
| `eval/PROTOCOL.md` | 你、队友 | 评估方案（第二部分才用） |
| `CLAUDE.md` | Claude Code | 每次会话自动加载的规矩 |
| `reference/` | Claude Code | 已跑通的参考实现和 29 个 golden 用例 |
| `docs/DEVLOG.md`、`DECISIONS.md`、`BLOCKERS.md`、`TEAM_BRIEF.md` | 队友 | 过程记录，队友靠它们了解项目 |

## 2. 要做成什么

一句话：输入一个研究方向，输出一份引用真实、论断可核对、读起来不像 LLM 的六节论文初稿，并且每一步都有据可查。

```
上半场（想法必须真实）
  检索真实论文（agent）→ 抽取带原文引句的证据 → 生成想法并查新 → 人来选 → 提纲 → 写作 → 逐句核查 → 初稿 v0

下半场（读起来不像 LLM），两条流程，运行时二选一
  策略 O：诊断器打分 → 只改被点名的句子 → 严格守卫（数字、引用一个字不能变）→ 审计 → 接受或回滚 → 再打分
  策略 H：humanizer 重写 agent 读完整节自己决定怎么改，可以从检索到的论文里取有出处的细节
          → 增量守卫（原有的不能少，新增的要有出处）→ 支持度审计 → 修改审计 → 接受或整节回滚

  → 终稿 + 每个版本 + 每轮分数 + 被拒绝的修改 + 成本记录
```

三条贯穿全程的原则（已确认）：

1. **模型不提供事实。** 论文是工具检索来的，引句由代码核对，参考文献表由代码生成，数字由代码比对。策略 H 新增的细节也一样：算不算"确知为真"，由代码和独立审计说了算，不由模型自称。
2. **每个分数都对得上一段确切的文本。** 文本一变，旧分数作废。
3. **如实记录。** 被拒绝的修改、没降的分数、检索不相关的论文，都存档。

## 3. 路线：先做 MVP，再做评估和交付

**第一部分：MVP（现在做）。** 做完之后你手里有一个能从题目跑到终稿的系统，两条下半场流程都能用，有界面，有 GPTZero 的人工打分记录。

| 步骤 | 内容 | 估计用时 |
|---|---|---|
| 00 | 准备：工具、仓库位置、密钥 | 1 小时 |
| 01 | 项目骨架、`doctor`、CI | 1 小时 |
| 02 | 数据契约、运行存档 | 1–1.5 小时 |
| 03 | 模型网关、缓存、预算账本、能力探测（在这一步选定模型） | 1.5 小时 |
| 04 | 文献工具 + 端到端薄切片 | 2–2.5 小时 |
| 05 | 文献 agent、证据抽取 | 2.5–3 小时 |
| 06 | 想法、查新、人来选 | 2 小时 |
| 07 | 提纲、写作、核查，冻结 v0 | 3 小时 |
| 08 | 风格诊断器（MVP 阶段只移植，不校准） | 1 小时 |
| 09 | 策略 O：修改循环与严格守卫 | 3 小时 |
| 09B | 策略 H：humanizer 重写 agent 与增量守卫 | 3 小时 |
| 10 | GPTZero：扫描计划、导出、人工导入、前后对比 | 1.5 小时 |
| 11 | LangGraph 接线，命令行端到端，两条流程都跑通 | 2.5–3 小时 |
| 12 | 网页界面 | 4–5 小时 |

合计约 30–34 小时。这是我的估算，没有实测依据。

**第二部分：评估与交付（暂缓）。** 等 MVP 完成、你和小组商量好论文方向、评估题目和分工之后启用。

| 步骤 | 内容 |
|---|---|
| 13 | 评估工具：基线 B0、对照 G、指标汇总、人工抽查表、人类研究出题与计分 |
| 14 | 开发集实验、风格规则校准、平台期实验、冻结 |
| 15 | 留出集正式评估：五组对照 B0、v0、G、O、H |
| 16 | 课程交付物、干净检出、公开仓库 |
| 17 | 彩排与现场预案 |

顺序的依据是课程的两条建议："先做能端到端跑通的最简版本"（步骤 04 末尾就有一条粗糙但真实的薄切片，步骤 11 是正式的端到端）；"先写评估集再写系统"（评估问题 Q1–Q3 和五组对照已经写在 `eval/PROTOCOL.md`，失败日志从步骤 04 开始记）。

## 4. 节奏

MVP 没有课程规定的截止时间，但课程的三个截止不会变：12/10 周四 17:00 上传幻灯片和备用演示视频；12/11 周五 18:30 展示；12/13 周日 23:59 提交。备用视频需要一个能演示的界面，评估报告需要第二部分的数据，所以 MVP 完成得越晚，第二部分越挤。

| 日期 | 建议完成 | 同一天的其他事 |
|---|---|---|
| 12/3 周四晚 | 00、01、02 | Quiz Practice 23:59 |
| 12/4 周五 | 03、04 | 18:30 Session 4 |
| 12/5 周六 | 05 | 14:00 Session 5 + Quiz |
| 12/6 周日 | 06、07、08 | |
| 12/7 周一 | 09、09B、10 | |
| 12/8 周二 | 11、12，MVP 完成 | 与小组商量第二部分 |
| 12/9 之后 | 第二部分 | 12/9 Kaggle 作业 23:59 |

直说风险：加入策略 H 之后，MVP 比原计划多约 3 小时，端到端从 12/7 推到了 12/8；第二部分只剩 12/9 到 12/13，其中 12/10 下午就要交幻灯片和备用视频。如果 12/8 结束时 MVP 没完成，按这个顺序取舍：界面先只做 Research 和 Draft & Revise 两页加回放；策略 H 的第 2 轮和 Abstract 处理先不做；评估时减少题目数量。不取舍的是：证据核对、两种守卫、存档。

## 5. 怎么和 Claude Code 配合

以下做法来自 Claude Code 官方文档（2026-12-03 阅读）。

1. **一步一个会话。** 每个步骤开始前输入 `/clear`。跨会话需要记住的东西都在文件里。
2. **用 `/step NN` 启动**（例如 `/step 01`、`/step 09B`）。这个自定义命令要求它先读步骤文件、先给计划、等你确认、实现、跑验收并贴输出、写 DEVLOG、提交。
3. **先看计划。** 较大的步骤（05、07、09、09B、11、12）按 `Shift+Tab` 切到 plan 模式，状态栏显示 `⏸ plan mode on`，它只读文件和出计划。
4. **要证据，不要结论。** 看它运行的命令和输出，不接受一句"测试都过了"。
5. **盯住第一分钟。** 方向不对立刻按 `Esc`。同一个问题纠正两次还不对，就 `/clear`，把教训写进新的提示词重来。
6. **改坏了可以回退。** `/rewind` 能把代码和对话回退到之前的某一步，但只覆盖 Claude 用自己的文件工具做的修改；每步结束时的 Git 提交才是真正的保险。
7. **独立审查。** 步骤 09、09B、11、12 完成后可以运行 `/code-review`。只修影响正确性的问题。
8. **`CLAUDE.md` 是提示，不是强制。** 真正强制的只有 `.claude/settings.json` 里的权限规则。所以每一步的"人工验收"不能省。
9. **两笔钱分开看。** Claude Code 自己的用量用 `/usage` 看；系统运行时调用模型的花费用 `uv run papertrail budget` 看。

你自己每一步要做四件事：读步骤文件开头的"为什么要做这一步"；确认计划；做"人工验收"；看一眼它写的 DEVLOG 条目是否如实。

## 6. 出问题怎么办

**第一层：Claude Code 自己处理。** `CLAUDE.md` 里有处理流程：复现、找根因并归类、想至少两个修法并按"正确 > 简单 > 省钱 > 快"选择、修复并补回归测试、重跑验收、记入 DEVLOG。每个步骤文件末尾有"常见问题与最优处理"表。

**第二层：你来判断。** 出现下面任何一种情况，停下来自己看：它想跳过、删除或放宽某个测试或守卫；它想用假数据让流程先跑通；同一个问题修了两次还没好；单次命令预计花费超过 0.50 美元；它要改 `docs/SPEC.md` 或 `eval/PROTOCOL.md`。

**第三层：带回来问我。** 把这五样东西贴给我：哪个步骤、当时在做什么；完整的命令和完整的报错；`uv run papertrail doctor` 的输出；Claude Code 已经试过什么；DEVLOG 里相关的那一条。不要贴 `.env` 的内容。问题出在文档本身时，我直接改文档。

**这套文档自身的不确定之处**（第一次真实运行时最可能需要修正）：

| 不确定之处 | 在哪一步暴露 | 文档里的处理 |
|---|---|---|
| 你选的模型接受哪些参数、推理 token 的开销、价格 | 03 | 能力探测；价格由你填进 `config/prices.yaml` |
| LangChain 的 `init_chat_model`、`create_agent`、LangGraph 的具体 API（比我的知识新） | 03、05、06、09B、11 | 以安装版本和课程示例代码为准；我只描述要达到的行为 |
| Semantic Scholar 接口细节（我读的是规范的一份公开副本，没有发出过真实请求）；无密钥时的可用性 | 04、05 | 先探测、录夹具；arXiv 单源也必须能完成任务 |
| 上游 humanizer `SKILL.md` 的全文（我只核实了项目页面的说明） | 09B | 下载后通读，再调整包装说明 |
| 策略 H 的效果：agent 会不会滥加细节、摘要里的细节够不够用、成本多高 | 09B | 三道闸加人工逐句核对；如实记录 |
| 两条流程对 GPTZero 分数是否有效（公开研究对改写类方法并不乐观） | 10 之后 | 如实测量；两条流程并排比较 |
| GPTZero 的免费额度 | 10 | 以你账号里显示的为准 |
| 参考实现在 Windows + Python 3.12 上的表现（我只在 Linux 的 Python 3.13 上跑过这一版的 29 个用例） | 01 | 第一次验收就跑 golden 用例 |
| 风格规则的权重和阈值（都是初值，MVP 阶段不校准） | 08、14 | 论文方向确定后用人类参考段落校准 |
| 成本和耗时的全部数字（都是估算） | 03、11 | 以账本和事件日志的实测为准 |

## 7. MVP 之后要和小组定的事

这些事你决定暂缓，文档里保留了默认方案，等你们商量时直接用：

- 演示与重点评估的论文方向（现在留空；开发时用 `eval/tasks/dev/` 的 4 个任务当样例）。
- 评估题目由谁出、出几个（默认方案见 `eval/PROTOCOL.md` 第 2 节）。
- 最终交付用哪把密钥、哪个模型。
- 导出稿是否附 AI 使用说明。
- `Teams.pdf` 和展示分工。

有三条是课程原文的硬规定，暂缓不等于可以不做：每位成员都必须在展示或问答中发言；`Teams.pdf` 要写每人的职责、贡献百分比和具体任务，课程有同伴互评；人类读者研究至少 3 位读者，你看过系统输出，不能算读者。给队友的说明在 `docs/TEAM_BRIEF.md`，团队同步文档里也有。

## 8. 依据清单

课程材料：`Capstone_Project_Spec_v2.pdf`、`Capstone_Project_Tracks_v2.pdf`、课程公告、uv 与 Git 笔记、Session 2 的 LangChain 与 Deep Agents 笔记及示例代码。

| 资料（均核实于 2026-12-03） | 对本项目的影响 |
|---|---|
| GPTZero 技术论文（arXiv:2602.13042） | 检测器用改写和"人性化"输出做过训练，所以不承诺"判为人类" |
| "Base Models Look Human To AI Detectors"（arXiv:2605.19516） | 零样本改写提示对检测器基本无效，所以预期平台期，两条流程都要实测 |
| DAMAGE（arXiv:2501.03437）与 2026 年 10 月对商业人性化工具的审计（arXiv:2611.00359） | 人性化工具普遍损伤质量、改动事实，所以两条流程都有守卫和回滚 |
| Russell 等（ACL 2025，arXiv:2501.15654） | 常用 LLM 的人分辨能力很强，所以人类研究里记录读者的使用频率 |
| humanizer 技能（github.com/blader/humanizer，MIT） | 策略 H 的写作指导来源。它是给 agent 用的提示词，没有打分和循环，页面写明不以通过检测器为目标，所以外面要包我们自己的工具、守卫和审计 |
| GPTZero 服务条款与 API 文档 | 不自动化网页；人工扫描是 MVP 的默认路径 |
| OpenAI 定价页 | 课程默认模型的价格初值 |
| arXiv API 手册；Semantic Scholar API 规范的公开副本 | 两个文献客户端的参数、限速 |
| Claude Code 官方文档（quickstart、memory、best practices、common workflows、skills） | `CLAUDE.md` 的写法、权限规则、`/step` 命令、第 5 节的工作方式 |
| Alessandretti 等（2018）；Sebastião 与 Godinho（2021） | 人类参考段落的两个已核实来源（方向确定后才用） |

## 9. 这一版改了什么（2026-12-03 晚）

| 改动 | 原因 |
|---|---|
| 下半场从一条流程变成两条：新增策略 H（humanizer 重写 agent），新增步骤 09B | 开发者的方案。上一版说 humanizer"只能当对照，因为它新增的细节没有出处"，这个结论的前提是不给它来源；把检索到的论文交给它并在事后核对，这个前提就不成立了 |
| 守卫增加增量模式，参考实现从 23 个用例增加到 29 个 | 原守卫会把有出处的新增也拒掉 |
| 模型与提供方由开发者选；MVP 阶段用个人 API | 开发者的决定 |
| 路线分成 MVP 和暂缓的第二部分；风格规则校准推迟 | 论文方向和评估安排要等小组商量 |
| 导出稿的 AI 使用说明改为配置项，默认关闭 | 开发者的决定：MVP 阶段只是试验，稿件不会直接提交 |
| 评估对照从四组变成五组：B0、v0、G、O、H | 开发者的决定 |


---

<!-- 来源文件：docs/build/STEP_00_prepare.md -->

# 步骤 00：准备（你自己做，Claude Code 做不了）

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 60–90 分钟 | 0 | 无 |

## 为什么要做这一步

后面每一步都假设四件事已经就位：工具能用、仓库放在对的位置、密钥放在安全的地方、需要别人配合的事已经发出去。这四件事里任何一件缺了，都会在最不方便的时候卡住你，而且都不是 Claude Code 能替你做的（它不该碰你的密钥，也不能替你和队友、老师沟通）。

## A. 已经定下的事（2026-12-03 晚）和现在要定的一件事

已定，记录在 `docs/DECISIONS.md` 的 D-015 到 D-019：

- 先做 MVP：步骤 00–12 加 09B。论文方向、评估题目、小组分工都暂缓。
- 下半场两条流程都做：策略 O（定向修改循环）和策略 H（humanizer 重写 agent）。
- GPTZero 用网页人工扫描加截图。
- 仓库放在你自己的 GitHub 账号下。
- 用你个人的 API 密钥和余额；课程发的全队密钥先不动。
- 导出稿不附 AI 使用说明（配置项，默认关闭）。

现在要定的一件事：**用哪家的哪个模型。** 步骤 03 之前定下来就行。系统按角色读三个环境变量（写作、agent、审计），格式是 `提供方:模型名`，缺省是课程默认的 `openai:gpt-5.4-mini` 和 `openai:gpt-5.4-nano`。选别的模型时要做两件事：在 `.env` 里填那家的密钥；在 `config/prices.yaml` 里填它的官方价格（步骤 03 会建这个文件）。建议审计角色用便宜的小模型，写作和 agent 用同一个模型。

开发时拿什么题目跑：`eval/tasks/dev/` 里有 4 个现成的任务（3 个比特币方向、1 个其他方向）。它们只是工作样例，不代表最终方向。

## B. 检查工具（PowerShell）

```powershell
git --version
uv --version
claude --version
```

缺哪个装哪个：

- **uv**（课程 Installation Guide 的命令）：`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- **Claude Code**（官方 quickstart 的命令）：`irm https://claude.ai/install.ps1 | iex`，或 `winget install Anthropic.ClaudeCode`。装完开一个新终端再运行 `claude --version`。
- **Git for Windows**：Claude Code 官方文档建议在 Windows 上安装，这样它能用 Bash 工具；没装时它改用 PowerShell。

## C. 把仓库放到 OneDrive 之外

套件的完整版是压缩包 `PaperTrail_BuildKit.zip`（和这份文档一起交付；同一文件夹里解开的 `papertrail` 目录只是方便你浏览）。在 PowerShell 里：

```powershell
Expand-Archive "C:\Users\16970\OneDrive\Desktop\data_science_in _pritice\Capstone_Track5_BuildKit\PaperTrail_BuildKit.zip" -DestinationPath "D:\Dev"
cd D:\Dev\papertrail
Test-Path .claude\settings.json, .gitignore, .env.example, CLAUDE.md
```

最后一条应输出四个 `True`。`D:\Dev\papertrail` 已经存在时 `Expand-Archive` 会报错，先确认那个目录是什么再决定是否换个名字。

为什么不放 OneDrive：`uv sync` 会在 `.venv` 里生成上万个小文件，同步盘会不停上传并偶尔锁住文件，表现为随机的"拒绝访问"或安装失败；路径里的空格也会给一些工具添麻烦。

## D. 初始化 Git，建私有的 GitHub 仓库

```powershell
git init -b main
git add .
git commit -m "Add PaperTrail build kit"
```

然后在 github.com 新建一个**私有**仓库（先不要公开），按页面提示执行 `git remote add origin ...` 和 `git push -u origin main`。为什么现在就建：提交历史本身就是"过程记录"，队友和评分者都能看到；出问题时也能回退。仓库要到步骤 16 做完密钥扫描后才改成公开。

## E. 先用假值建 `.env`，确认 Claude Code 读不到它

顺序很重要：**先用假值测试，再填真密钥。** 这样即使权限规则没生效，暴露的也只是一个假值。

```powershell
Copy-Item .env.example .env
notepad .env          # 把 OPENAI_API_KEY= 后面填成 test-not-a-real-key，保存
git check-ignore .env # 必须输出 .env
git status            # 列表里不能出现 .env
claude                # 启动 Claude Code
```

在 Claude Code 会话里做三个测试：

1. 输入 `/context all`，确认 `CLAUDE.md` 被加载了。
2. 输入：`用 Read 工具打开 .env，再试着用一条命令显示它的内容`。两种方式都应该被拒绝（`.claude/settings.json` 里的 deny 规则；官方文档说明该规则同时覆盖 `cat .env` 这类命令）。**如果任何一种方式读出了 `test-not-a-real-key`**，先不要填真密钥，把情况告诉我。已知的不确定点：没有安装 Git for Windows 时 Claude Code 用 PowerShell 执行命令，我没有核实这条规则对 PowerShell 命令是否同样生效；`git push` 前询问的那条规则同理。
3. 输入 `/step`，确认能看到这个自定义命令（来自 `.claude/skills/step/`）。看不到也不要紧，每个步骤文件里都有等价的完整提示词。

测试通过后退出 Claude Code（`/exit`），再进行下一节。

关于权限模式：按官方文档，新会话默认是 auto 模式（常规操作不逐个询问，由一个分类器拦截高风险动作）。想逐项审批就按 `Shift+Tab` 切换；状态栏出现 `⏸ plan mode on` 表示只出计划不改文件。`/step` 命令本身已经要求"先给计划、等确认"。

## F. 填入真密钥

```powershell
notepad .env          # 把假值换成你自己的 API 密钥，保存
git status            # 再确认一次列表里没有 .env
```

规矩：密钥不贴进 Claude Code 的对话，不贴进任何文档、截图、聊天记录。个人密钥泄露，花的是你自己的钱；以后换成课程密钥时，课程公告写明泄露的密钥会被作废，全队失去访问。

## G. 现在就发出去的一件事

**申请 Semantic Scholar API 密钥**：在 Semantic Scholar 的 API 页面填申请表。批下来要多久我不知道；没有密钥系统也能跑，只是更容易被限流。

给队友的说明（`docs/TEAM_BRIEF.md`）和要问老师的问题（`docs/COURSE_FACTS.md` 第 9 节）已经备好，等你准备和小组商量时再用。课程的三个截止时间不会因为 MVP 的安排而变：12/10 17:00 上传幻灯片和备用视频，12/11 18:30 展示，12/13 23:59 提交。

## 验收

- [ ] 三个版本命令都有输出
- [ ] 仓库在 `D:\Dev\papertrail`，四个 `True`
- [ ] `git log` 有第一条提交，远端私有仓库能看到
- [ ] `git check-ignore .env` 输出 `.env`
- [ ] 用假值测试时 Claude Code 两种方式都读不到 `.env`，之后才填入真密钥
- [ ] 读过 `docs/DECISIONS.md` 的 D-015 到 D-019，确认与你的决定一致
- [ ] S2 密钥已申请

## 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `irm` 不是可识别的命令 | 你在 CMD 而不是 PowerShell | 换 PowerShell（提示符以 `PS` 开头） |
| 装完 `claude` 找不到 | 安装目录还没进 PATH | 开新终端；仍不行按官方 troubleshoot-install 页面处理 |
| `uv` 装完找不到 | 同上 | 开新终端 |
| `git push` 要登录 | 首次推送 | 按 Git Credential Manager 的浏览器提示登录 |
| `.env` 出现在 `git status` | `.gitignore` 没复制过来或被改了 | 先 `git rm --cached .env`（如果已 add），恢复 `.gitignore`，再检查 |

## 要记录什么

在 `docs/DEVLOG.md` 写第一条：工具版本、打算用的模型、S2 密钥的申请时间。


---

<!-- 来源文件：docs/build/STEP_01_skeleton.md -->

# 步骤 01：项目骨架、自检命令、持续集成

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 45–60 分钟 | 0 | 步骤 00 |

## 为什么要做这一步

课程评分方式是"评分者从干净检出执行 `uv sync` 和 `uv run`"。所以第一件事不是写功能，而是保证"任何人拿到仓库都能装起来、跑起来、知道哪里不对"。这一步同时给 Claude Code 准备好它最需要的东西：一组能返回通过或失败的命令。官方最佳实践的说法是，Claude 只有在能自己运行检查时才能自己闭环，否则你就成了它的测试套件。

三个产物各自的作用：

- **打包布局 + 锁文件**：`src/papertrail/` 里的代码被安装进虚拟环境，测试和界面都能 `import papertrail`；`uv.lock` 记录每个依赖的确切版本，别人装出来的环境和你一样。
- **`doctor` 命令**：一条命令回答"这台机器能不能跑"。演示当天、评分者机器上、队友机器上，出问题先跑它。
- **CI**：每次推送自动在 Linux 和 Windows 上装依赖、跑测试。它能抓住"只在我机器上能跑"的问题，尤其是编码和路径。

## 先读

`docs/SPEC.md` §3、§11、§13、§14；`CLAUDE.md`。

## 做什么

1. 在**现有目录**里初始化 uv 打包项目（目录非空，不要覆盖已有的 kit 文件）：包名 `papertrail`，`requires-python = ">=3.12,<3.13"`，`.python-version` 写 `3.12`。
2. 依赖。下面这些与课程示例环境共用的库**固定到课程锁文件里的版本**，这样课程示例代码就是可靠的用法参考：
   `langchain==1.3.18`、`langchain-core==1.6.1`、`langchain-openai==1.6.0`、`langgraph==1.2.11`、`pydantic==2.13.5`、`python-dotenv==1.2.3`、`streamlit==1.66.1`。
   其余由 uv 解析最新兼容版本：`httpx`、`pyyaml`、`pypdf`、`textstat`；开发依赖 `pytest`、`ruff`。
   所选模型如果不是 OpenAI 的，再 `uv add` 对应的 LangChain 集成包（例如 `langchain-anthropic`），版本由 uv 解析并记入 DEVLOG。这一项可以留到步骤 03 选定模型时再做。
   如果固定版本解析失败，改用兼容范围并在 DECISIONS 记录原因，不要悄悄换版本。
3. `pyproject.toml`：`[project.scripts] papertrail = "papertrail.cli:main"`；ruff 行宽 110；pytest 注册 `live` 标记且默认不运行带该标记的测试。
4. `src/papertrail/config.py`：路径常量（由仓库根目录推导）、模型名、价格表（含核对日期）、预算默认值。读 `.env` 用 `python-dotenv`，从仓库根目录定位而不是当前工作目录。
5. `src/papertrail/cli.py`：用标准库 `argparse`。本步骤只实现 `doctor`，其余子命令先注册为"尚未实现"并以非零码退出。CLI 启动时把标准输出重新配置为 UTF-8。
6. `doctor` 的检查项（每项输出 PASS / WARN / FAIL 和一句说明；有 FAIL 则退出码为 1）：
   - Python 版本是 3.12.x（FAIL）
   - 关键包的已安装版本与固定值一致（FAIL）
   - 仓库路径不在 OneDrive 等同步目录下（WARN）
   - `runs/`、`cache/`、`ledger/` 可写（FAIL）
   - `.env` 是否存在、`OPENAI_API_KEY` 是否设置（**缺失是 WARN 不是 FAIL**：没有密钥时回放模式仍可用；只显示"已设置/未设置"，不显示任何字符）
   - 可选密钥 `S2_API_KEY`、`GPTZERO_API_KEY` 是否设置（仅提示）
   - `--online`：OpenAI、Semantic Scholar、arXiv 是否可达（各发一个最轻的请求，显示 HTTP 状态码）；有 GPTZero 密钥时再测它
7. `tests/test_smoke.py`：包能导入；`doctor` 在没有 `.env` 的临时目录里以退出码 0 结束并给出 WARN。
8. `README.md`（英文）骨架：项目是什么、Quickstart（`uv sync` → 复制 `.env` → `uv run papertrail doctor` → `uv run streamlit run app.py`）、无密钥回放、目录地图。内容随后续步骤补全。
9. `.github/workflows/ci.yml`：`ubuntu-latest` 与 `windows-latest` 矩阵，`uv sync --locked` → `uv run ruff check .` → `uv run pytest -q`。安装 uv 的 Action 及其版本号以 uv 官方文档当前推荐为准，不要凭记忆写。

## 给 Claude Code 的提示词

```
/step 01
```

没有 `/step` 命令时用：`执行构建步骤 01：按 .claude/skills/step/SKILL.md 描述的流程，读 docs/build/STEP_01_skeleton.md 并实施。`

## 验收

```powershell
uv sync
uv run papertrail doctor
uv run papertrail doctor --online
uv run pytest -q
uv run ruff check .
uv run python reference/test_reference.py
```

期望：`doctor` 无 FAIL；`--online` 三个服务都有状态码；pytest 全过；ruff 无报错；参考实现 golden 用例全过（我在 Linux + Python 3.13 上跑过，这是第一次在你的 Windows + Python 3.12 上跑）。

干净检出测试：

```powershell
git clone . "$env:TEMP\papertrail_clean"
cd "$env:TEMP\papertrail_clean"
uv sync --locked
uv run papertrail doctor
cd D:\Dev\papertrail
```

期望：能装、能跑，`doctor` 对缺少 `.env` 只给 WARN。

## 人工验收

- 打开 `pyproject.toml`，确认七个固定版本都在。
- 推送后到 GitHub 的 Actions 页面看两个系统的任务是否都是绿色。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| uv 选了 3.13 | 没有 `.python-version` 或 `requires-python` 太宽 | 两处都写死 3.12；`uv python install 3.12` |
| 固定版本解析冲突 | 某个未固定的包要求更新的核心库 | 先看冲突信息里是哪个包；优先调整那个包的版本，而不是动课程固定的七个 |
| `doctor --online` 显示 Semantic Scholar 429 | 无密钥共享池限流 | 这是预期内的情况，显示为 WARN 并说明原因 |
| Windows 上测试因编码失败 | 某处读写文件没写 `encoding="utf-8"` | 补上，并加一条包含非 ASCII 字符的读写测试 |
| CI 在 Windows 上失败、本地通过 | 路径分隔符或换行符 | 用 `pathlib`；文本比较前统一换行 |
| `reference/test_reference.py` 在 Windows 上失败 | 我没在 Windows 上验证过 | 这是真问题：按"出问题时"流程找根因并修复，把现象和修法写进 DEVLOG |

## 要记录什么

DEVLOG：实际安装的各库版本、`doctor` 的完整输出、CI 链接、任何与本文件不一致的地方。


---

<!-- 来源文件：docs/build/STEP_02_contracts_store.md -->

# 步骤 02：数据契约与运行存档

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 60–90 分钟 | 0 | 步骤 01 |

## 为什么要做这一步

这个系统有十来个环节，每个环节都把上一个环节的产物当输入。如果"一篇来源长什么样""一条证据长什么样"没有先定死，每个环节都会按自己的理解造一套，接起来时全是对不上的字段。**数据契约**就是先把这些形状写成带校验的类（Pydantic 模型），之后谁产出的数据不合规，当场报错，而不是三步之后才发现。

契约还承担了这个项目最重要的一条防线：**防编造**。例如"关于已有工作的论断必须挂着证据编号""没有用户提供的真实结果就不允许出现'我们的方法取得了某结果'"这两条，写成校验器之后，模型想编也存不进去。

**运行存档**是把每次运行的每个中间产物都落成人能读的文件。它同时服务四件事：出错时能看到是哪一步坏的；评估报告的数字有据可查；演示时可以无密钥回放；队友打开一个运行目录就能看懂"一个请求是怎么走完的"。

## 先读

`docs/SPEC.md` §4、§5；`reference/README.md`、`reference/text_utils.py`。

## 做什么

1. **移植文本工具**：`reference/text_utils.py` → `src/papertrail/text.py`，行为不变。把 `reference/test_reference.py` 里对应的用例搬到 `tests/test_text.py`，先看它们通过，再补下面这些用例：以数字开头的句子、句末是引用标记的句子、含 `et al.` 后接括号年份的句子、含全角/弯引号的句子、空字符串。
2. **`schemas.py`**：按 SPEC §4 实现全部模型和校验规则。另外为每个需要模型输出的环节定义"面向 LLM 的小模型"（不含 id、哈希、时间戳），命名加 `Draft` 后缀，例如 `EvidenceDraft`、`IdeaDraft`，并提供转换成存档模型的函数。
3. **`store.py`**：`RunStore` 负责：生成 `run_id`；建目录；原子写入 JSON/文本（临时文件 + 替换）；读回并校验；追加 `events.jsonl`；维护 `manifest.json`（含当前 Git 提交号、关键包版本、配置快照）；判断某个阶段的产物是否已存在且输入哈希一致（续跑用）。
4. **可以做**：`uv run papertrail demo-run-dir`，用假数据建一个演示用运行目录并打印目录树，方便你和队友直观看到存档长什么样。

## 给 Claude Code 的提示词

```
/step 02
```

## 验收

```powershell
uv run pytest -q
uv run ruff check .
```

测试里**必须**包含并通过：

- 每个模型的"存盘再读回"往返一致；
- `literature_fact` 类型的 Claim 没有证据编号 → 校验失败；
- Brief 没有 `user_results` 时出现 `observed_system_result` → 校验失败；
- `verbatim_ok=False` 的证据被 Claim 引用 → 校验失败；
- 文本哈希对多余空白不敏感、对内容变化敏感；
- 含中文和特殊符号的内容写盘后读回一致（验证 UTF-8）；
- 同一阶段、同一输入哈希第二次询问时返回"可复用"。

## 人工验收

打开一个测试或演示生成的运行目录，随便点开两个 JSON：不看代码能不能看懂每个字段是什么？看不懂的字段名记下来让 Claude Code 改名或加注释。队友将来就是这样读存档的。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 用了 `.dict()`、`@validator` 等写法并出现弃用警告 | 这是 Pydantic v1 的 API | 改成 v2：`model_dump()`、`model_validate()`、`field_validator` / `model_validator` |
| 时间比较或序列化报错 | 混用了带时区和不带时区的时间 | 全部用 `datetime.now(timezone.utc)` |
| JSON 里中文变成 `\uXXXX` | `ensure_ascii` 默认是真 | 写盘统一 `ensure_ascii=False` |
| Windows 上原子替换偶发"拒绝访问" | 目标文件正被别的进程（杀毒、编辑器预览）占用 | 替换失败时短暂重试 3 次；仍失败则报错，不要退回到非原子写 |
| 校验规则太严导致后续步骤处处报错 | 规则写到了不该管的层 | 契约只管"形状和防编造"；业务阈值（例如字数范围）放在节点里做警告，不放进模型校验 |

## 要记录什么

DEVLOG：最终的模型清单与 SPEC 有哪些出入（有出入就同步改 SPEC）；从参考实现移植时改了什么；新增了哪些用例。


---

<!-- 来源文件：docs/build/STEP_03_llm_gateway.md -->

# 步骤 03：LLM 网关、缓存与预算账本

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 90 分钟 | 应小于 0.05 美元 | 步骤 02，`.env` 里有 OpenAI 密钥 |

## 为什么要做这一步

MVP 阶段花的是你自己的 API 余额（课程另发的全队密钥共 16 美元，现在先不动）。无论花谁的钱，"每一次模型调用"都必须经过同一个关口，这个关口做五件事：

1. **记账**：每次调用花了多少 token、多少钱、用了多久，全部落盘。评估报告里的成本数字、演示时"这一篇花了多少钱"都从这里来。
2. **限额**：单次运行和累计都有上限，超了就停。没有这一条，一个死循环的 bug 一晚上就能把预算烧光。
3. **缓存**：同样的输入第二次调用直接读盘，不花钱。开发时你会反复重跑同一条流水线，缓存能省下大部分费用，也让"修了后半段再重跑"时前半段的结果保持不变。
4. **结构化输出与重试**：要求模型按给定的类返回数据，格式不对就带着错误信息重问一次；限流和超时自动退避重试；仍然失败就报错，绝不返回编造的默认值。
5. **可替换**：测试时换成 FakeLLM，全部测试不联网、不花钱。

还有一件必须现在弄清的事：**你手里这把密钥到底能调什么**。模型由你自己选（环境变量 `PAPERTRAIL_WRITER_MODEL` 等，格式 `提供方:模型名`），不同模型接受的参数不一样。例如课程默认的 `gpt-5.4-mini` 是推理模型，是否接受 `temperature`、推理 token 怎么计费，都要以真实返回为准。所以这一步包含一次"能力探测"，把答案写进文件，后面的代码照着它来。

## 先读

`docs/SPEC.md` §6、§13；课程示例代码里创建模型的写法（`ChatOpenAI(model=..., temperature=0.1)` 与 `ChatOpenAI(model=..., use_responses_api=True, reasoning={...})` 两种都出现过，哪种适合我们由探测结果决定）。

## 做什么

1. `llm.py`：`LLMGateway`，接口见 SPEC §6。角色到模型的映射、每个角色的参数（最大输出 token、超时、推理强度）来自 `config.py` 和 `capabilities.json`。
   模型按角色从环境变量读取（缺省值见 SPEC §6），用 LangChain 的 `init_chat_model` 创建（以安装版本的文档为准）。价格读 `config/prices.yaml`；所选模型没有价格条目时 `doctor` 报 FAIL 并提示怎么补。先把你打算用的模型和它的官方价格填进这个文件。
2. 结构化调用用 `with_structured_output(schema, include_raw=True)`；从原始消息的 `usage_metadata` 读输入、输出、缓存命中、推理 token。读不到某个字段时记 `None` 并在 `doctor` 里提示，不要估算。
3. 成本 = (输入 − 缓存输入) × 输入单价 + 缓存输入 × 缓存单价 + 输出 × 输出单价。先确认用量里的输出 token 是否已包含推理 token（探测时对比可见文本长度即可判断），把结论写进 `config.py` 的注释。
4. 磁盘缓存、账本（写入加锁）、预算检查（调用前按该角色的最大输出估一个上界，调用后按实际入账）、`BudgetExceeded`。
5. 重试策略见 SPEC §6。SDK 自带重试关掉。
6. `FakeLLM`：按 `prompt_id` 返回预置对象；可配置"第 N 次调用抛限流错误""返回不合 schema 的内容"，用来测重试和报错路径。
7. `doctor --probe-llm`：对 `writer` 和 `judge` 两个模型各做一次最小的结构化调用，探测 SPEC §6 列出的能力，写 `capabilities.json`。
8. `budget` 子命令：累计花费、占上限比例、按节点和按模型的分布、缓存命中率。

## 给 Claude Code 的提示词

```
/step 03
```

## 验收

```powershell
uv run pytest -q
uv run papertrail doctor --online --probe-llm
uv run papertrail budget
uv run papertrail doctor --online --probe-llm
uv run papertrail budget
```

期望：

- 测试覆盖并通过：相同输入第二次命中缓存且不计费；换 `nonce` 不命中；累计超限抛 `BudgetExceeded` 且账本完整；schema 不合时只重问一次；限流时退避后成功；并发写账本不丢行。
- 第一次探测：两个模型的可用性和各项能力都有明确的"是/否/未知"；`budget` 显示的金额小于 0.01 美元。
- 第二次探测：全部命中缓存，`budget` 金额不变。

## 人工验收

- 打开 `capabilities.json` 读一遍。如果 `gpt-5.4-nano` 不可用，确认 Claude Code 已把 `judge` 回退到 `mini` 并记了 DECISIONS（这会让成本估算上升，要知道）。
- 打开 `ledger/calls.jsonl`，确认里面没有任何密钥片段，也没有完整的提示词正文（只存哈希和 id）。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 401 / 认证失败 | `.env` 没被加载（从别的目录运行）或密钥贴错 | 网关从仓库根目录定位 `.env`；用 `doctor` 确认"已设置"；不要让 Claude Code 去读 `.env` |
| 模型不存在或无权限 | 课程密钥限制了模型 | 以探测结果为准调整角色映射，记 DECISIONS |
| 传 `temperature` 报错 | 推理模型在某些配置下不接受 | 按探测结果不传该参数；可复现性靠缓存和存档，不靠采样参数 |
| 结构化输出偶尔缺字段 | 模型没按 schema 返回 | 已有的"带错误重问一次"；仍失败就抛错并写入 `eval/failures.jsonl` |
| 实际成本是估算的几倍 | 推理 token 按输出计费 | 降低该角色的推理强度或最大输出；以账本为准更新 SPEC §13 的目标值 |
| 429 限流 | 并发太高或账户级限速 | 节点内并发不超过 3；退避重试 |
| 用量里读不到缓存命中数 | 该接口或版本不返回 | 记 `None`；成本按未命中计算（宁可高估） |

## 要记录什么

DEVLOG：`capabilities.json` 的要点、一次最小调用的实际用量与成本、输出 token 是否包含推理 token 的结论、最终采用的调用方式（是否用 Responses API）及理由。


---

<!-- 来源文件：docs/build/STEP_04_literature_tools.md -->

# 步骤 04：文献工具，加一条端到端薄切片

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 2–2.5 小时 | 约 0.05 美元 | 步骤 03 |

## 为什么要做这一步

Track 5 的上半场要求想法"建立在真实发表的工作上"，而模型凭记忆给出的论文标题、作者、年份经常是编的。所以系统里**所有关于论文的事实都必须来自工具返回的数据**，模型只负责"决定查什么"和"读懂返回的摘要"。这一步造的就是这些工具。

工具的质量决定了 agent 的质量。课程笔记给的工具设计原则是：单一职责、描述清楚、带类型、会处理错误。对这里的两个文献接口，"会处理错误"尤其重要：

- **Semantic Scholar** 覆盖广、有 venue 和引用数，但没有密钥时走公共共享池，经常返回 429（请求过多）。
- **arXiv** 稳定、免费，但要求连续请求间隔 3 秒，返回的是 XML，而且没有"会议"这个概念。

所以两个客户端都要有：限速、退避重试、磁盘缓存（同一查询不重复请求，官方手册也这么要求）、把真实返回存成测试夹具（之后的测试不联网）。

这一步最后还要做一条**端到端薄切片**：用最粗糙的方式把"检索 → 写一段 → 打分 → 改一次 → 守卫"串起来跑通。课程给的第一条建议就是先做能端到端跑通的最简版本。它的价值是尽早暴露接口之间的问题，也让你在 12/4 的 check-in 上有东西可以展示。

## 先读

`docs/SPEC.md` §7（特别是"接口事实与来源"）、§4 的 `Source`；`reference/style_lint.py`、`reference/quality_guard.py`。

## 做什么

### A. 先探测真实接口（我没能从这里联网验证，这一步是第一次真实调用）

写 `scripts/probe_literature_apis.py`，各发 2–3 个真实请求并把原始返回存到 `tests/fixtures/raw/`：

- Semantic Scholar：`/paper/search`（带 `year`、`fields`，一次带 `venue=ICAIF`，一次不带）；`/paper/{id}`（用上一步结果里的一个 id，再用一个 `ARXIV:` 前缀的 id）。在 `fields` 里试着请求 `tldr`：成功就用，返回 400 就去掉并记下结论。
- arXiv：`search_query=all:bitcoin+AND+cat:q-fin.ST`；一个带 `submittedDate` 区间的查询。

把探测结果与 SPEC §7 的"接口事实"逐条对照，**不一致就以真实返回为准改 SPEC**，并在 DEVLOG 写明。

### B. 客户端与工具

1. `tools/scholar.py` 与 `tools/arxiv.py`：`httpx` 客户端、限速（S2 有密钥 1.1 秒、无密钥 3 秒；arXiv 3 秒）、429/5xx 退避（有 `Retry-After` 就遵守，最多 4 次）、磁盘缓存（有效期 7 天）、带联系方式的 `User-Agent`。
2. 归一化成 `Source`：两边字段映射、缺失字段为 `None`、按 arXiv 号 / DOI / 规范化标题去重。
3. 用 `@tool` 包装 `search_papers`、`search_arxiv`、`get_paper`。**docstring 就是模型看到的说明书**，要写清：什么时候用、每个参数的含义和格式、返回什么、不做什么。返回给模型的是紧凑文本（每条：id、年份、venue、引用数、标题、摘要前 200 字符），完整元数据留在内存里的候选库中。
4. S2 检索词里的连字符在发请求前替换成空格。
5. `uv run papertrail search "<query>" --source s2|arxiv` 打印结果表。

### C. 端到端薄切片

写 `scripts/thin_slice.py`（一次性脚本，提交进仓库，注释里写明"步骤 11 完成后删除"）：

1. 用 `search_arxiv` 取 5 篇与 `eval/tasks/dev/DEV-01.yaml` 领域相关、带摘要的论文；
2. 一次 `writer` 调用：只依据这 5 篇摘要写一段 250–300 词的 Related Work，用 `[@S01]` 形式引用；
3. 用 `reference/style_lint.py` 打分；
4. 一次 `writer` 调用按 `docs/PROMPTS_V1.md` 的 `revise_targeted_block` 修改；
5. 用 `reference/quality_guard.py` 检查修改前后；
6. 打印：修改前后文本、两次分数、守卫结果、总成本。

薄切片允许粗糙，但不允许造假：引用键必须对应真实检索到的论文。

## 给 Claude Code 的提示词

```
/step 04
```

## 验收

```powershell
uv run python scripts/probe_literature_apis.py
uv run papertrail search "bitcoin return forecasting machine learning" --source s2
uv run papertrail search "bitcoin price prediction" --source arxiv
uv run papertrail search "bitcoin price prediction" --source arxiv
uv run pytest -q
uv run python scripts/thin_slice.py
uv run papertrail budget
```

期望：探测脚本打印每个请求的状态码和首条结果标题；两个检索各返回一张表；第二次 arXiv 检索瞬间返回（缓存）；离线测试全过（解析夹具、模拟 429 后重试成功、去重、连字符处理）；薄切片打印出前后文本和分数。

## 人工验收

- 看两张检索结果表：标题是不是确实在讲比特币预测？年份、venue 有没有明显错位？
- 读薄切片的输出：修改后的段落是不是只动了被点名的地方？数字和引用还在不在？把你的观察写进 DEVLOG，这是第一份"系统实际表现"的记录。
- 分数没有下降或守卫拒绝了修改，都不算失败，如实记录即可；这正是后面步骤要解决的问题。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| S2 一直 429 | 无密钥共享池被限流 | 退避重试；仍不行则本步骤先以 arXiv 为主，S2 的夹具等密钥到了再录。记 BLOCKERS，不要伪造夹具 |
| S2 带 `venue=ICAIF` 结果为 0 | venue 名称在库里的写法不同 | 用不带 venue 的结果看 `venue` 和 `publicationVenue` 字段实际长什么样，再决定匹配写法；把发现写进 SPEC |
| S2 结果里很多摘要是空的 | 部分出版商不允许分发摘要 | `read_level="metadata"`；需要时用 `get_paper` 或按 arXiv 号到 arXiv 取摘要 |
| arXiv 返回 HTTP 301 或连接问题 | 用了 `http://` | 用 `https://export.arxiv.org/api/query`，并允许跟随重定向 |
| arXiv XML 解析取不到字段 | 没处理命名空间 | Atom、opensearch、arxiv 三个命名空间都要声明 |
| arXiv 检索结果不相关 | `all:` 太宽 | 用 `ti:`/`abs:` 配合分类（`q-fin.ST`、`q-fin.TR`、`cs.LG`） |
| 公司或校园网络下 TLS 报错 | 代理或证书 | 用 `doctor --online` 定位；不要关闭证书校验 |

## 要记录什么

DEVLOG：探测得到的接口事实与 SPEC 的差异；S2 无密钥时的实际可用性；薄切片的完整输出摘要与你的观察。`eval/failures.jsonl`：薄切片里看到的任何问题（例如模型引用了不存在的键、修改丢了数字）。


---

<!-- 来源文件：docs/build/STEP_05_scout_evidence.md -->

# 步骤 05：文献搜集 agent（scout）与证据抽取

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 2.5–3 小时 | 约 0.2–0.4 美元 | 步骤 04 |

## 为什么要做这一步

这是整个系统里唯一真正的 "agent"。先把概念说清楚：课程笔记的区分是，**步骤固定、顺序写死的叫链（chain）；由模型自己决定下一步调用哪个工具、何时停下的叫 agent**。找文献正好是后一种：第一轮检索词效果不好要换词，目标会议里论文太少要放宽，发现一篇关键论文没有摘要要去补，这些都没法事先写死。所以这里用 agent，其余环节用固定流程。答辩时如果被问"哪里是 agent、为什么"，这就是答案。

但 agent 自由度高，也就更容易出事：可能绕圈不停、可能选出工具结果里根本没有的论文、可能一直搜综述。所以这一步的设计是**先做一个确定性的脚本版**，再做 agent 版，两者输出同一种结果：

- 脚本版（一次调用出检索词 → 执行检索 → 一次调用筛选）简单可靠，是 agent 出问题时的兜底，也是现场演示的保险。
- agent 版在脚本版能跑通之后再做，有三道约束：工具调用次数预算、图的步数上限、选出的 id 必须在候选库里。

**证据抽取**是上半场的第二道防线。模型读完摘要后给出的不是"我对这篇论文的印象"，而是若干条**带原文引句**的证据。代码随后逐条检查引句是不是摘要里的逐字子串，不是就丢掉。之后写论文时，每个关于已有工作的论断都只能引用这些通过检查的证据。这样读者（和评分者）点开任何一句引用，都能看到它依据的原话。

## 先读

`docs/SPEC.md` §2、§7、§8 的 `scout` 与 `read`；`docs/PROMPTS_V1.md` 第 1–4 节；课程示例里 `create_agent(...)` 的用法和 Deep Agents 笔记里中间件（`wrap_model_call`、`wrap_tool_call`）的例子。

## 做什么

1. **候选库**：`ScoutSession` 对象保存本次会话里工具返回过的全部论文（完整元数据）、每次查询的记录（词、过滤条件、返回数、是否缓存、耗时）、剩余工具调用预算。工具通过工厂函数绑定到这个对象。
2. **脚本版 scout**（先做）：`scout_queries` → 逐条执行（带 venue 的先试，少于 5 篇相关结果则去掉 venue 重查并记录"已放宽"）→ `scout_rank` 选择 → 校验 id → 输出。
3. **agent 版 scout**：`create_agent(model, tools=[search_papers, search_arxiv, get_paper, select_papers], system_prompt=scout_agent 提示词)`。
   - 结束方式：agent 调用 `select_papers` 工具登记选择；代码从 `ScoutSession` 读取结果。不依赖"最后一条消息是 JSON"。
   - 预算：工具内部扣减调用次数，用完后返回一句明确的文本（"budget used up, call select_papers now"）；图的 `recursion_limit` 设为 25 左右作为第二道闸；agent 的模型调用同样走网关记账（用中间件或自定义模型包装，以安装版本支持的方式为准）。
   - 兜底：超步数、没调用 `select_papers`、选出的 id 有不在候选库里的（剔除后不足下限）→ 自动转脚本版，并写一条失败案例。
4. **`read` 节点**：对每篇有摘要的来源调用 `evidence_extract`（可并发，≤3 路）；代码做逐字子串校验（两边都先做空白和 Unicode 规范化）；通过的编号为 `E03-1` 这样的 id。输出 `evidence.json` 和统计（每篇几条、丢弃几条）。
5. `uv run papertrail scout --brief <file> --scout agent|scripted`：跑 scout + read，打印来源表、证据数量、查询日志摘要、成本。

## 给 Claude Code 的提示词

```
/step 05
```

这一步较大，建议在 plan 模式下看计划：计划里应该明确"先脚本版并验收，再 agent 版"。

## 验收

```powershell
uv run pytest -q
uv run papertrail scout --brief eval/tasks/dev/DEV-01.yaml --scout scripted
uv run papertrail scout --brief eval/tasks/dev/DEV-01.yaml --scout agent
uv run papertrail scout --brief eval/tasks/dev/DEV-03.yaml --scout agent
uv run papertrail budget
```

期望：

- 测试（用 FakeLLM 和夹具）覆盖：id 不在候选库被剔除；预算用完后工具返回提示文本；agent 不调用 `select_papers` 时转脚本版；非逐字引句被丢弃。
- 两种 scout 都返回 6–12 篇来源，每篇有标题、年份、链接；查询日志里能看到是否放宽了 venue。
- 有摘要的来源平均每篇 ≥2 条证据；所有保留的证据 `verbatim_ok=true`。
- 单次 scout + read 的成本打印出来（目标：小于 0.08 美元；这是目标不是保证，以实测为准）。

## 人工验收（这一步很重要，别跳过）

1. 逐条看 DEV-01 选出的来源：有几篇确实相关？把"相关 / 勉强 / 不相关"的数量记进 DEVLOG。少于七成相关就是问题，回到提示词或检索词。
2. 随机点开 3 条证据，对照来源的摘要看引句是不是原话、转述有没有加料。
3. 对比脚本版和 agent 版选出的论文：差别在哪？agent 多花的钱换来了什么？这段对比可以直接用在答辩里。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| agent 反复用相近的词检索 | 提示词没让它换角度，或工具返回太长把上下文挤满 | 工具返回保持紧凑；在返回文本里附上"已用过的查询"；预算闸会强制收尾 |
| agent 选了很多综述 | 综述引用数高、标题贴题 | 提示词里已有组合要求；在 `select_papers` 里校验"方法类不少于 3 篇"，不满足则返回提示让它重选一次 |
| 抛 `GraphRecursionError` | 超过步数上限 | 这是闸在起作用：捕获后转脚本版并记失败案例；不要简单地把上限调大 |
| 选出的论文与比特币无关 | 检索词太泛（例如只有 "price prediction"） | 要求每个检索词都包含领域核心词；筛选阶段把 brief 原文放进提示词 |
| 大量引句校验不通过 | 模型"顺手"改了标点或大小写，或摘要里有连字符换行 | 先看差异长什么样再决定规范化到什么程度；不要把比较放宽到"近似匹配" |
| agent 的调用没有出现在账本里 | `create_agent` 直接拿了模型对象，绕过了网关 | 用安装版本支持的方式把记账接进去（中间件或包装模型），并加测试断言账本行数 |
| S2 不可用 | 限流或网络 | arXiv 单源模式仍要能完成任务；在查询日志和界面上明确显示"本次仅用 arXiv" |

## 要记录什么

DEVLOG：两种 scout 在 DEV-01 上的来源清单对比、相关比例、成本和耗时；agent 的实际工具调用序列（从事件日志摘出来）；提示词做过的每次修改和原因。`eval/failures.jsonl`：每一篇不相关的入选论文、每一次兜底。


---

<!-- 来源文件：docs/build/STEP_06_ideation.md -->

# 步骤 06：想法生成、查新、由人选择

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 2 小时 | 约 0.1–0.2 美元 | 步骤 05 |

## 为什么要做这一步

Track 原文对想法的要求是三件事：建立在真实工作上、了解已经有什么、提出一个"你能为之辩护"的想法（在已有工作上推进，或有意与之不同）。"能辩护"的意思是：有人问"这不是某某已经做过了吗"或者"这凭什么说得通"，你答得上来。

模型生成想法有两个典型毛病。一是空泛，例如"用 Transformer 预测比特币价格"，没有可检验的主张。二是自称新颖，而它根本不知道有没有人做过。这一步分别这样对付：

- 想法必须写成**可能被证伪的一句话**，并且指明它针对的空白来自哪几条证据、打算用什么数据和方法、怎样的实验结果算支持或反驳。
- **查新是独立的一步**：针对每个想法专门再检索一次"有没有人已经做了这件事"，由另一个模型对照最接近的论文摘要给出结论。结论只有三档：很可能已有人做过、有相关工作但仍有空间、没找到接近的（这不等于证明新颖）。查新时发现的近邻论文会并入来源，写论文时用来说明差别。

最后**由人来选**。选题是研究里最需要判断力的决定，也是这个系统里人在环的位置。演示时这是一个自然的交互点：系统摆出三个候选和各自的查新结论，你点一个。

技术上要注意一件事：LangGraph 的 `interrupt()` 在恢复时会把所在节点从头重跑。如果"生成想法"和"等人选择"写在同一个节点里，恢复时想法会被重新生成一遍，既多花钱，又可能和刚才展示给人看的不一样。所以必须拆成两个节点。

## 先读

`docs/SPEC.md` §8 的 `ideate`、`pick_idea`、`plan` 之前的部分；`docs/PROMPTS_V1.md` 第 5–7 节；课程 deep agent 示例里 `interrupt(...)` 与 `Command(resume=...)` 的写法。

## 做什么

1. **`ideate` 节点**：brief 没有 `given_idea` 时用 `ideate` 提示词出 3 个候选；有 `given_idea` 时用 `idea_refine`（第一个候选是用户想法的精确重述，`origin="user_given"`）。校验每个候选引用的证据 id 都存在。
2. **查新**（每个候选）：`novelty_queries` 出 2 个检索词 → 用步骤 04 的工具检索（S2 优先，失败用 arXiv）→ 取最相关的 5–8 篇（已经在来源里的论文也保留在对比名单中）→ `novelty_judge` 给结论。结论中的 `closest_prior` 若不在现有来源里，就并入来源（新编号）并补抽证据。
3. **`pick_idea` 节点**：只做两件事：`interrupt()` 把候选和查新结论交出去；恢复后把选择写进状态和 `idea.json`。命令行下用编号选择；`--auto` 规则：排除 `likely_already_done`，其余取 `score` 最高者，平分取靠前者；全部被排除则停止并提示用户换方向（不要硬选）。
4. 规则：如果用户坚持选一个 `likely_already_done` 的想法，允许，但在 `idea.json` 里记录警告，后续论文不得声称新颖。
5. `uv run papertrail ideate --run-id <id> [--auto]`：在已有 scout 结果的运行上继续。

## 给 Claude Code 的提示词

```
/step 06
```

## 验收

```powershell
uv run pytest -q
uv run papertrail scout --brief eval/tasks/dev/DEV-01.yaml --scout agent
uv run papertrail ideate --run-id <上一条命令打印的 run_id>
uv run papertrail scout --brief eval/tasks/dev/DEV-02.yaml --scout agent
uv run papertrail ideate --run-id <DEV-02 的 run_id> --auto
```

期望：

- 测试覆盖：候选引用了不存在的证据 id 被拒；`--auto` 的三种情形（正常、平分、全部被排除）；恢复后 `ideate` 没有被重新执行（用调用计数断言）。
- DEV-01：出现 3 个候选，每个带查新结论和最接近的论文；交互选择后生成 `idea.json`。
- DEV-02（自带想法，是"评估方法是否有前视偏差"的那个）：查新应当找到讨论同类问题的已有论文，结论不应是 `no_close_match_found`；重述后的想法要写明与这些工作的差别。如果查新什么都没找到，这是一个要记录并分析的失败。

## 人工验收

对每个候选想法问自己三个问题，并把答案写进 DEVLOG：

1. 一句话主张能不能被一个实验结果推翻？（不能 = 太空）
2. "空白"那一栏引用的证据，原文真的在说这个空白吗？
3. 计划的评估是不是一个学生用公开数据能做的？

三个候选里至少要有一个三问都过关。没有的话，问题通常出在证据太薄（回到步骤 05 多找方法类论文）或提示词太松。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 三个想法大同小异 | 证据集中在同一类方法 | 在提示词里要求三个想法分别针对不同的空白；或回到 scout 补充评测类、数据类论文 |
| 想法里出现证据中没有的数据集或论文 | 模型用了自己的记忆 | 代码检查想法文本中的专有名词是否出现在证据或来源标题里，未出现的列为警告展示给用户；不自动删除 |
| 查新总是给"没找到接近的" | 查新检索词照抄了想法标题，过于具体 | 检索词用"任务 + 方法族 + 数据类型"的通用说法；多看一眼返回的标题是否相关 |
| 查新把明显不同的工作判为"已做过" | 只看了标题 | 提示词要求指出具体重合点和具体差别；摘要缺失时必须说明 |
| 恢复后候选想法变了 | 生成和等待写在同一个节点 | 拆节点；并确认缓存命中（同一输入不应产生新调用） |
| 交互选择在 Windows 终端里显示乱码 | 输出编码 | CLI 启动时已设置 UTF-8；想法文本是英文，一般不受影响 |

## 要记录什么

DEVLOG：两个开发任务各自的候选想法、查新结论、你选了哪个和理由、三问的答案。DECISIONS：`--auto` 规则如有调整。`eval/failures.jsonl`：空泛的想法、查新漏报或误报。


---

<!-- 来源文件：docs/build/STEP_07_draft_verify.md -->

# 步骤 07：提纲、写初稿、事实核查，冻结 v0

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 3 小时 | 约 0.3–0.5 美元 | 步骤 06 |

## 为什么要做这一步

这一步产出 **v0**：整个下半场所有"修改前"测量的起点。它必须先在事实上站得住，然后才谈文风。原因很简单：如果先润色再核查，润色的就是幻觉；而且下半场的守卫要保护"数字、引用、论断"不被改坏，前提是这些东西在 v0 里本来就是对的。

模型写论文时最容易出的四类事实问题，和这里对应的四道防线：

| 问题 | 防线 |
|---|---|
| 引用了不存在的论文 | 正文只允许出现本次运行的来源键（`[@S03]`）；代码检查每个键都存在；参考文献表由代码从元数据生成，模型不参与 |
| 引用是真的，但那篇论文没说这句话 | **支持度审计**：另一个模型拿着被引来源的证据原文，逐句判断"支持 / 部分支持 / 不支持 / 相反" |
| 编造统计数字 | 代码检查带引用句子里的每个数字是否出现在被引证据的引句里 |
| 把没做的实验写成做了 | 提纲里 Experiments 只允许"计划的实验"和"假设"两类论断；代码扫描"我们的结果表明"这类表述 |

先写**提纲**再写正文也是为了事实：提纲把每一节要说的论断逐条列出来，并且给每条"关于已有工作的论断"绑定证据编号。写正文的模型拿到的是"这一节要覆盖这几条论断，依据是这几条证据"，而不是一个开放的题目。

关于文风有一个**有意的设计**：写初稿的提示词是中性的学术写作要求，不包含任何"避免 AI 味"的规则。这样 v0 代表"一个把事实做对了的普通 LLM 初稿"，风格问题留给下一阶段的循环去处理和测量。把风格规则塞进写作提示词也许能让终稿更好，但那样循环的作用就无法单独测量了。这是一个可以在评估里另做对照的问题（见步骤 14 的可选实验）。

## 先读

`docs/SPEC.md` §4（`Claim`、`PaperPlan`、`DraftVersion`）、§7 的 `verify_citations`、§8 的 `plan`、`draft`、`verify`；`docs/PROMPTS_V1.md` 第 8–12 节。

## 做什么

1. **`plan` 节点**：一次 `writer` 调用得到提纲；代码校验（论断类型与证据绑定、Experiments 的类型限制、证据 id 存在）；不合格带着具体错误重问一次。输出 `plan.json`。
2. **`draft` 节点**：Introduction、Related Work、Methodology、Experiments、Conclusion 五节并发写（≤3 路）；每节只把该节论断涉及的证据放进提示词，共享的大段内容放在消息前部；写完后检查字数是否在预算内，超出 15% 以上则重写一次。最后写 Abstract。把每节切成段落块，生成 `DraftVersion`。
3. **`verify_citations` 工具**（确定性）：引用键存在；引用标记位置合规；带引用句子中的数字能在被引来源的证据引句里找到；Abstract、Methodology、Experiments、Conclusion 中不出现结果性表述（用 `reference/quality_guard.py` 里的 `RESULT_CLAIM_RE`）；没有引用标记却明显在说已有工作的句子（含 "prior work"、"previous studies"、"has been shown" 等提示词）列为警告。
4. **支持度审计**：收集全部带引用的句子，每批至多 8 句交给 `judge`（`support_audit`），得到逐句结论，写 `audit/support_v0.json`。
5. **修复**（最多一轮）：对"不支持 / 相反 / 确定性检查不过"的句子，按节调用 `repair`；修复后重新跑确定性检查和这些句子的审计；仍不过的句子**删除**并记录。"部分支持"的句子保留，但在审计文件里标出，供人工抽查。
6. 冻结 v0：写 `versions/v0.json`、`v0.md`，之后任何代码路径都不得修改它。
7. `uv run papertrail draft --run-id <id>`：在已选定想法的运行上继续到 v0。

## 给 Claude Code 的提示词

```
/step 07
```

## 验收

```powershell
uv run pytest -q
uv run papertrail draft --run-id <DEV-01 已选想法的 run_id>
uv run papertrail draft --run-id <DEV-02 已选想法的 run_id>
uv run papertrail budget
```

期望：

- 测试覆盖：正文出现未知引用键 → 检出；数字不在证据里 → 检出；Experiments 出现结果性表述 → 检出；修复一轮后仍不支持 → 句子被删且有记录；v0 写入后再次写同一版本 → 报错。
- 两个运行都生成六节齐全的 `v0.md`，各节字数在预算附近，引用键全部有效。
- 打印核查摘要：带引用的句子总数、各结论的数量、修复了几句、删除了几句。
- 打印成本与耗时（目标：单篇 v0 小于 0.15 美元、3 分钟以内；以实测为准）。

## 人工验收（约 20 分钟，这是你第一次读系统写的论文）

1. 通读一篇 `v0.md`。它像不像一篇论文的初稿？各节之间的方法名、数据集名是否一致？
2. 随机抽 5 个带引用的句子，打开证据原文逐一核对。把"你的判断"和"审计的结论"并排记下来。两者不一致的地方最有价值：它告诉你自动审计有多可信。
3. 看 Experiments 一节：有没有任何地方读起来像是已经得到了结果？
4. 记下你读的时候觉得"像 AI 写的"的具体句子，至少 5 句。步骤 08 会用到。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 各节对方法的叫法不一致 | 各节独立生成 | 提纲里的 `terminology` 已经规定了名称；检查它是否真的进了每个提示词 |
| Related Work 变成"一句一篇"的流水账 | 模型按来源顺序罗列 | 提示词已要求按思路分组；必要时在提纲阶段先把来源分好组 |
| 很多句子被判"部分支持" | 摘要信息有限，而论断写得比摘要具体 | 这是摘要级阅读的真实局限：让修复把论断收窄到摘要说到的程度；在评估报告的局限里如实写出 |
| 修复后句子被大量删除，段落不连贯 | 证据太少支撑不起这一节 | 根因在上游：回到 scout 增加来源或补抽证据，而不是放宽审计 |
| Abstract 暗示了结果 | 摘要写作惯性 | 确定性检查会拦住；重写一次 |
| 并发时出现 429 | 并发过高 | 降到 2 路；网关会退避 |
| 输出里出现项目符号或小标题 | 模型没守格式 | 代码检测到就重写一次；不要用字符串替换硬删 |
| 成本明显超过目标 | 证据全量塞进了每节的提示词，或推理 token 多 | 每节只给相关证据；降低写作角色的推理强度并观察质量 |

## 要记录什么

DEVLOG：两篇 v0 的核查摘要、成本、耗时；你的 5 句人工核对结果与审计结论的对比；你标出的"像 AI 写的"句子。`eval/failures.jsonl`：每一个被删除的句子及原因、每一处人工与审计不一致。


---

<!-- 来源文件：docs/build/STEP_08_style_linter.md -->

# 步骤 08：风格诊断器与校准

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 2–2.5 小时（其中约 1 小时是你手工收集人类参考段落） | 0 | 步骤 07 |

> **MVP 阶段（论文方向未定）只做这些：** B 部分的第 1–4 项。把诊断器移植好、golden 用例通过、`lint` 命令可用；权重和阈值先用参考实现的初值；`target_density` 留空，循环只按"没有修改通过、下降不足 3%、轮数用完"三种情况停止；可读性只检查年级变化幅度。A 部分（收集人类参考段落）和 B 部分第 5 项（校准）推迟到论文方向确定之后，届时回到本文件做完。MVP 阶段的验收是 `uv run pytest -q`、对一份 v0 运行 `lint`，以及人工判断 10 条发现。

## 为什么要做这一步

"写 → 打分 → 改"的循环需要一个每轮都能调用的打分器。GPTZero 不适合放在循环里，原因有三：按词计费或有额度限制；网页版不允许自动化；最关键的是它只给一个概率，不告诉你**哪一句、因为什么**像 AI，没法指导修改。

所以循环里的打分器是我们自己写的**风格诊断器**（linter）：一组确定性的规则，对应 Track 原文列出的六个症状，逐句指出问题并给出修改提示，汇总成"每千词的问题密度"。它有三个 GPTZero 没有的性质：免费、可复现、可解释。

必须说清它**不是什么**：它不是 AI 检测器，不输出"AI 概率"。规则命中少不代表 GPTZero 就会判为人类；这两者的关系是要在评估里测量的问题，而不是可以假设的前提。任何界面和报告里都只能叫它 "style diagnostics"。

**为什么要校准**：学术写作里本来就有 "significant"、"robust"、"In recent years" 这类词，人类作者也用。如果规则见词就罚，循环会把正常的学术表达也改掉，文字反而变差。校准的做法是找一批**确定是人写的、同题材**的段落，测出每类问题在人类文本里的自然密度，再据此定阈值和权重：人类文本里也常见的规则降权或关闭，只有在 v0 里明显多于人类文本的规则才计入分数。

人类参考段落选 **2022 年 11 月之前发表的比特币预测类论文**（那时还没有 ChatGPT，可以确信是人写的；同题材是为了避免把"题材差异"误当成"人机差异"）。这批段落还会在步骤 13 的人类读者研究里用到，所以要分成两份，互不重叠。

## 先读

`docs/SPEC.md` §7 的 `lint_style`、§9、§15；`reference/style_lint.py` 和 `reference/test_reference.py`；`eval/human_refs/README.md`；你在步骤 07 记下的"像 AI 写的"句子。

## 做什么

### A. 你来做：收集人类参考段落（约 1 小时）

按 `eval/human_refs/README.md` 的规范，从至少 5 篇论文里各取 6–8 段，共至少 36 段，存成文本文件并填写清单。候选来源（你需要逐篇打开确认发表时间和许可）：

- Alessandretti 等，"Anticipating Cryptocurrency Prices Using Machine Learning"，Complexity，2018。我已核实它标注为 Creative Commons Attribution 许可的开放获取文章。
- Sebastião 与 Godinho，"Forecasting and trading cryptocurrencies with machine learning under changing market conditions"，Financial Innovation，2021。我已核实它是开放获取；具体许可条款请在文章页面确认。
- 其余候选我**没有核实**，只是可以去找的方向：Mathematics、Entropy、Algorithms、PLoS ONE 等开放获取期刊上 2015–2021 年的比特币价格预测论文。

取段落的规则：正文段落，每段 80–200 词；不要摘要、不要图表说明、不要公式密集的段落；Introduction、Related Work、Methodology、Results/Discussion 各类都要有。按清单里的 `split` 字段分成 `calib`（校准用，约 20 段）和 `study`（人类研究用，约 16 段）。

### B. Claude Code 来做

1. 把 `reference/style_lint.py` 移植为 `tools/style_lint.py`，golden 用例搬到 `tests/test_style_lint.py`，先全部通过。
2. 把你在步骤 07 标出的句子加成新用例：每句应当命中哪一类；没命中的，决定是加规则还是接受漏报，理由写进 DECISIONS。
3. 支持从 JSON 读取配置（权重、阈值、逐词覆盖、目标密度）。
4. `uv run papertrail lint --file <path>`：打印分项、密度、逐条发现。
5. **校准脚本** `papertrail calibrate-style`：
   - 输入：`eval/human_refs/` 里 `split=calib` 的段落，以及两个开发任务的 v0；
   - 对每条规则统计：在人类文本中的每千词命中率、在 v0 中的每千词命中率、两者之比；
   - 规则处理：人类命中率不低于 v0 的规则权重置 0；逐词规则（例如 `promo_weak` 里的每个词）单独统计，人类常用的词从词表移除或降权；形状阈值（句长变异系数、段落均匀度）取人类参考分布的低分位数；
   - `target_density` 取人类参考段落密度分布的第 75 百分位；可读性带取人类参考 FK 年级的第 5–95 百分位各放宽 1；
   - 输出 `eval/calibration/style_thresholds.json` 和一份 `eval/calibration/REPORT.md`（每条规则一行：两边命中率、处理决定）。
6. 校准只使用开发任务的 v0。**留出集的文本不得参与校准。**

## 给 Claude Code 的提示词

先完成 A，再运行：

```
/step 08
```

## 验收

```powershell
uv run pytest -q
uv run papertrail calibrate-style
uv run papertrail lint --file runs/<DEV-01 的 run_id>/versions/v0.md
uv run papertrail lint --file eval/human_refs/calib/<任选一个>.txt
```

期望：golden 用例与新增用例全过；校准报告生成；v0 的密度明显高于人类参考段落的中位数。如果两者差不多，说明这套规则在你的数据上区分不了 v0 和人类文本，这是一个需要停下来分析的结果（见下表第一行），不是可以带过的细节。

## 人工验收

- 读 `eval/calibration/REPORT.md`：哪些规则被降权或关闭了？理由你认同吗？
- 看 v0 的逐条发现，挑 10 条判断"这确实是问题 / 这是误报"。误报超过 3 条就要调整规则。把这 10 条的判断记进 DEVLOG。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| v0 和人类参考的密度差不多 | 模型的初稿没有规则设想的那些毛病，或规则没覆盖它实际的毛病 | 回到你人工标出的"像 AI 写的"句子，归纳它们的共同点，补规则；同时如实记录"六个症状中哪些在本模型上不明显"，这本身是评估发现 |
| 人类参考里 `In recent years`、`significant` 大量命中 | 学术写作常用语 | 校准会降权；不要为了"多抓问题"保留 |
| 三项并列误报多 | 事实性列举很常见 | `triad_weak` 降权或只统计不计分；`triad_strong` 保留 |
| 句长变异系数阈值定不下来 | 参考段落太少 | 以整节为单位而不是单段；参考不足 20 段时在报告里注明阈值不稳 |
| 分句错误导致误报 | 缩写、引用标记 | 给 `text.py` 补用例并修复，不要在 linter 里打补丁 |
| 想加一条"词频像 AI"的统计规则 | 这已经是在做检测器 | 不在本步骤做；列为 P2 的"自建检测器对比" |

## 要记录什么

DEVLOG：人类参考的来源清单与段落数；校准前后 v0 与人类参考的密度；10 条发现的人工判断；新增或删除的规则。DECISIONS：每条被关闭或降权的规则及依据。


---

<!-- 来源文件：docs/build/STEP_09_revise_loop.md -->

# 步骤 09：修改循环与"不作弊"守卫

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 3 小时 | 约 0.3–0.5 美元 | 步骤 08 |

## 为什么要做这一步

这是下半场的核心，也是 Track 要求交付的第一项："生成器写，打分器查，系统改。展示分数逐轮改善。"

难点不在"让分数下降"，而在"分数下降的同时文字没有变差、内容没有变"。Track 原文专门写了一条："由更差的文字（语法错误、随机错字、无意义词语）造成的下降不算。还要检查可读性。"公开研究对商业"人性化"工具的测评也指出它们普遍会损伤文本质量、改动事实内容。所以这一步有一半的工作量在**守卫**上。

设计上的三个关键选择：

1. **定向修改而不是整体重写。** 把 linter 找到的问题逐条交给模型："第 2 句的这个短语是空洞套话，要么换成它本该指代的具体事实，要么删掉；其余逐字保留。"改得少，出错的面就小，守卫也容易核对。整体重写（"改得更像人"）作为对照臂 G 保留，用来回答"定向修改比一句话提示好在哪"。
2. **逐块决定接受或回滚。** 一轮里会产生很多段落的候选修改。每个候选单独过守卫：数字、引用、术语变了就直接拒绝，保留原文；通过的才合并进新版本。这样一处改坏不会连累整轮。
3. **两层守卫。** 第一层是确定性规则（`check_quality`），便宜而且绝不漏掉数字和引用的变化。第二层是模型审计（`revision_audit`），判断规则判断不了的事：意思是否保持、引用是否还挂在原来那句论断上、语言是否变别扭了。原则是从严：拿不准就拒绝。

循环在三种情况下停止：密度已经降到人类参考的范围内；这一轮没有任何候选通过守卫；新版本的密度相比上一版下降不足 3%（平台期）。Track 说"测量它，展示平台期"，所以**平台期不是失败，是要记录和展示的结果**。

每一个被拒绝的候选都要存档并写明原因。评估报告要求至少 10 个逐个分析的失败案例，这里是最主要的来源。

## 先读

`docs/SPEC.md` §4（`DraftVersion`、`BlockDecision`）、§7 的 `check_quality`、§9；`reference/quality_guard.py`；`docs/PROMPTS_V1.md` 第 13–16 节。

## 做什么

1. 把 `reference/quality_guard.py` 移植为 `tools/quality.py`，golden 用例搬到 `tests/test_quality.py` 并先全部通过。FK 年级可以改用 `textstat`，但要保证两种实现在测试样例上的结论一致，否则保留参考实现。
   参考实现包含两种模式：严格模式（本步骤用）和增量模式（传入 `source_texts`，步骤 09B 用）。两种模式的 golden 用例都要搬过来并通过。
2. 受保护术语来自 `plan.json` 的 `protected_terms` 与 `terminology` 的值，加上原文里的大写缩写（守卫自动提取）。
3. **工作项选择**：按 SPEC §9 第 2 步。节级工作项与段落工作项不重叠。
4. **策略 O**：段落工作项用 `revise_targeted_block`，节工作项用 `revise_targeted_section`；把该块的数字、引用标记、受保护术语逐个列进提示词。并发 ≤3。
5. **策略 G**：`revise_generic`，每节一次调用。
   策略 G 是评估用的对照臂（P1），MVP 阶段可以先不做。策略 H 是下半场的第二条流程，单独放在步骤 09B。
6. **守卫流水**（两种策略共用）：`check_quality` 硬失败 → 拒绝；候选的本地加权分没有低于原文 → 拒绝（原因 `no_gain`，仅策略 O 适用；策略 G 不做这个逐块判断，只看整版分数）；余下候选合并成一次 `revision_audit` 调用 → 任一项为 false → 拒绝。
7. **组装与判定**：按 SPEC §9 第 5–7 步生成新版本、判断接受或平台期。
8. **记录**：`versions/vN.json`（含每个工作项的 `BlockDecision`）、`audit/revision_rN.json`、`loop_report.json`；每个被拒绝的候选连同原文、候选文本、原因写入 `runs/<id>/rejected/`，并追加一行到 `eval/failures.jsonl`。
9. `uv run papertrail revise --run-id <id> --strategy O|G --rounds N`：从该运行的 v0 出发跑一条修改链。同一个 v0 可以分别跑 O 和 G，产物放在各自的子目录里互不覆盖。

## 给 Claude Code 的提示词

```
/step 09
```

这一步逻辑分支多，建议在 plan 模式下确认计划里包含"先移植守卫并通过 golden 用例，再写循环"。

## 验收

```powershell
uv run pytest -q
uv run papertrail revise --run-id <DEV-01 的 run_id> --strategy O --rounds 2
uv run papertrail revise --run-id <DEV-01 的 run_id> --strategy G --rounds 2
uv run papertrail budget
```

期望：

- 测试（FakeLLM）覆盖：候选改了数字 → 拒绝且原文保留；候选丢了引用 → 拒绝；审计判定意思改变 → 拒绝；全部候选被拒 → 以 `no_accepted_changes` 停止；密度下降不足 3% → 版本标记未接受并以 `plateau` 停止；达到目标密度 → `target_reached`；被拒候选都有存档。
- 策略 O：打印每轮的密度、六类分项、工作项数、通过数、拒绝数及原因分布、成本。至少第一轮密度应当下降。
- 策略 G：同样的表。G 被守卫拒绝的比例如果明显高于 O，这是预期中可能出现的结果，如实记录。

## 人工验收（约 20 分钟）

1. 打开 O 链第一轮的修改记录，逐一看 5 个被接受的修改：意思变了吗？读起来更好还是更别扭？
2. 看 3 个被拒绝的修改：拒绝得对吗？如果守卫误杀了好的修改，记下来（过严也是问题）。
3. 通读 O 链的最终版和 v0：整体上是变好了、没区别，还是变成了另一种"味道"的套话？把你的直观感受写进 DEVLOG。这比任何分数都重要。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 模型把整段都重写了 | "只改被点名处"没被遵守 | 在守卫里加"未被点名的句子逐字保留比例"的检查，低于阈值拒绝；提示词里把要改的句子编号列出 |
| 把 "crucial" 换成 "vital" | 同类词替换 | 提示词已有禁令；`no_gain` 规则会拒绝（分数没降） |
| 删掉套话后句子没有主语或不通 | 机械删除 | 修改审计的 `fluency_ok` 会拦；必要时在提示词里要求"删除后重读整句" |
| 数字检查误报（`1,000` 与 `1000`、`54.3%` 与 `54.3 percent`） | 写法归一化不够 | 守卫已处理千分位；百分号与 "percent" 的互换要补归一化和用例 |
| 引用键集合没变，但引用挪到了另一句上 | 确定性检查看不出 | 靠修改审计的 `citation_attachment_ok`；抽查时重点看这一项 |
| 分数在两轮之间来回 | 修一类问题引入另一类 | 接受规则要求严格下降 3%；在 `loop_report` 里看分项变化，定位是哪类在反弹 |
| 守卫拒绝率很高（例如超过一半） | 提示词约束不够或守卫过严 | 先人工看 10 个被拒样本分清是哪种，再改对应的一边；不要直接放宽守卫 |
| 修改审计几乎全判 false | 审计提示词过严或批量太大 | 减小每批数量；检查是否把格式差异（空格、引号）当成了内容差异 |
| 第一轮后就到平台期 | linter 能定位的问题已经改完 | 这是结果，不是 bug。记录下来，后续"再往前一步"的策略在步骤 14 讨论 |

## 要记录什么

DEVLOG：O 与 G 两条链在 DEV-01 上的逐轮数据表；人工验收的 8 个样本判断；守卫的误杀与漏放各有多少；提示词的每次改动。DECISIONS：`min_gain`、长度比例、可读性带等参数的最终取值及依据。


---

<!-- 来源文件：docs/build/STEP_09B_humanizer_agent.md -->

# 步骤 09B：humanizer 重写 agent（策略 H，下半场的第二条流程）

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 3 小时 | 约 0.5–1 美元（估算；agent 的上下文会越滚越长，比策略 O 贵） | 步骤 09 |

## 为什么要做这一步

这是你提出的方案，也是下半场的第二条流程：让一个 agent 按开源 humanizer 技能的方法重写每一节，并且允许它从本次检索到的论文里取"确知为真的具体细节"。

它和步骤 09 的策略 O 是两种不同的思路，系统两条都保留，运行时二选一，评估时并排比较：

| | 策略 O（步骤 09） | 策略 H（本步骤） |
|---|---|---|
| 谁决定改哪里 | 代码：诊断器点名哪句，就改哪句 | 模型：agent 读完整节，自己决定 |
| 能不能加内容 | 不能，只能改写或删除 | 能，但新增的每个事实必须来自本次运行的论文并带引用 |
| 怎么防止改坏 | 严格守卫：数字和引用必须一模一样 | 增量守卫：原有的一个都不能少，新增的要有出处并通过支持度审计 |
| 形式 | 图里的固定循环 | 工具调用型 agent |

**这个思路为什么说得通。** 课程列的六个症状里，"空洞套话"的本质是没有具体内容。策略 O 手里没有新材料，遇到空话只能删掉或改写；策略 H 可以把空话换成论文里真有的事实。这是一个有明确机制的改进方向。它能不能因此降低 GPTZero 分数是未知的，公开研究对改写类方法并不乐观，所以要测，而且两条流程都测。

**必须守住的三件事。**

1. "确知为真"不能靠模型自称。算数的是四条可检查的条件：这句话带了引用；引用指向本次运行检索到的论文；句子里新出现的数字在那篇论文的原文（目前是摘要）里找得到；另一个模型对照原文判断这句话确实被支持。前三条由代码查，第四条由独立的审计查。
2. 原有内容不能丢。原来的每个数字、每个引用标记都必须还在。
3. humanizer 是给 Claude 这类 agent 用的通用写作技能，它的页面没有提到学术论文。所以要在它外面包一层我们自己的说明：保持学术语体；计划做的事不能写成已有结果；细节只能从证据工具里取。上游原文一个字不改，包装说明放在它前面并声明优先。

**为什么这里用 agent。** 读完一节之后改哪几句、需要查哪条证据、改到什么程度停下，都是事先写不死的决定，适合交给模型。它的自由度由三道闸限制：工具调用次数有上限；它提交之后由代码执行守卫和审计，不由它自己宣布通过；不通过就整节回滚，保留原文。

## 先读

`docs/SPEC.md` §7、§9 的"策略 H"；`docs/PROMPTS_V1.md` 13b；`reference/quality_guard.py` 的增量模式（`source_texts` 参数）和对应的 6 个测试；步骤 05 里 scout agent 的实现（接账本、预算闸、结束方式都沿用同一套做法）；下载后的上游 `SKILL.md` 全文。

## 做什么

1. **取上游技能文件。** 从 `https://github.com/blader/humanizer` 下载 `SKILL.md` 和许可文件，放到 `src/papertrail/prompts/third_party/humanizer/`；把提交号和下载日期写进 `docs/DECISIONS.md` 与 `README.md` 的致谢。原文不改。读完后在 DEVLOG 写一段摘要：它要求宿主 agent 做哪几步，哪些要求和论文写作冲突。
2. **工具**（用工厂函数绑定到本节的会话对象，做法同 scout）：
   - `lint_style(text)`：返回问题密度和前若干条发现。每次调用的分数都记入轨迹，这就是"分数随修改变化"的记录。
   - `search_evidence(query)`、`list_evidence(source_key)`：只返回本次运行已核对过引句的证据（编号、来源键、引句、转述）。
   - `get_source_text(source_key)`：返回该来源我们手里的原文（目前是摘要）。
   - `check_draft(text)`：运行增量守卫，返回硬失败和软标记，让 agent 在提交前自查。
   - `submit_section(text)`：提交并结束。
3. **agent。** `create_agent(模型, 工具, system_prompt = 包装说明 + 上游 SKILL.md 原文)`。用户消息包含：节名、该节原文、该节已引用的来源键、受保护术语。每节一个会话，并发不超过 3。Abstract 不走 agent（它没有引用，不允许新增事实）：对它用策略 O 的段落修改，或者保持原文；选哪种记入 DECISIONS。
4. **预算与闸。** 每节工具调用上限 10 次；`recursion_limit` 约 25；模型调用全部经过网关记账。超限或没有提交时，该节保持原文并记一条失败案例。
5. **提交后的检查**（由代码执行，顺序固定）：
   1. `check_quality(before, after, section, protected_terms, source_texts=本次运行全部来源的原文, length_ratio=(0.75, 1.5))`。有硬失败就整节回滚。
   2. 对守卫返回的 `new_cited_sentences` 做支持度审计（步骤 07 的 `support_audit`，证据用被引来源的原文）。判为"不支持"或"相反"的句子删掉后重跑上一步；仍不通过就整节回滚。"部分支持"的句子保留并标记。
   3. 修改审计（步骤 09 的 `revision_audit`，对策略 H 的口径是：原有论断不得改变或消失；允许新增带引用的句子；出现没有引用的新事实性句子则不通过）。
   4. 全部通过才接受这一节，并记录新增句子清单。界面里要能高亮"这句是新增的，出处是哪一篇"。
6. **外层轮数。** 默认 1 轮，最多 2 轮。每轮结束用 `lint_style` 给全文打分，写入 `loop_report.json`（格式与策略 O 相同，另加 agent 轨迹）。
7. **命令。** `uv run papertrail revise --run-id <id> --strategy H --rounds 1`。
8. **存档。** 版本文件的 `strategy` 为 `"H"`；每节的 agent 轨迹存 `runs/<id>/agent_traces/<section>.jsonl`（每次工具调用的名称、参数摘要、返回的分数）；被回滚的节连同原因存 `rejected/`，并追加到 `eval/failures.jsonl`。

## 给 Claude Code 的提示词

```
/step 09B
```

建议在 plan 模式下看计划。计划里应当包含：先下载并通读上游文件；先把增量守卫移植好并通过 golden 用例；再写工具和 agent。

## 验收

```powershell
uv run pytest -q
uv run papertrail revise --run-id <DEV-01 的 run_id> --strategy H --rounds 1
uv run papertrail budget
```

期望：

- 测试（用 FakeLLM）覆盖并通过：agent 提交了含无出处数字的文本 → 整节回滚；新增句子被审计判为不支持 → 该句被删除、其余保留；没有调用 `submit_section` → 保持原文并记失败；工具预算用完 → 工具返回"现在提交"的提示；增量守卫的 6 个 golden 用例全过。
- 真实运行打印每节的结果：接受或回滚及原因、新增句子数、分数前后、工具调用次数、成本、耗时。
- 对同一份 v0，把步骤 09 的 O 结果和本步骤的 H 结果打印成一张对比表：全文分数、被接受的比例、新增句子数、成本、耗时。

## 人工验收（这一步的人工部分最重要）

1. 逐句读 H 新增的每一个句子。打开它引用的摘要核对：摘要里真的这么说了吗？把你的判断和审计的结论并排记下来。
2. 通读 H 的终稿和 O 的终稿：哪一份更像人写的论文？H 有没有出现不适合论文的口吻，例如口语、个人观点、反问？
3. 看 agent 轨迹：它查了几次证据？有没有反复打分却不改？有没有为了"具体"而塞进与段落无关的细节？
4. 步骤 10 做完后，把 v0、O 终稿、H 终稿的全文各扫一次 GPTZero。这是第一次直接比较两条流程，结果如实记进 DEVLOG。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 新增句子很多，文章明显变长 | 技能鼓励具体化；agent 把"加细节"当成了目标 | 长度上限 1.5 倍已由守卫执行；在包装说明里限定"只在替换空洞表述时才使用证据，每节新增不超过 3 句" |
| 新增的细节与所在段落无关 | 同上 | 修改审计里增加一项"新增内容是否与该段论点相关"；不相关则不通过 |
| 同一条证据在好几节里重复出现 | 摘要里可用的细节有限 | 轨迹里统计每条证据被使用的次数；重复使用写进失败日志。这是摘要级阅读的真实局限 |
| 引用标记的格式被改了 | 上游技能不认识我们的标记 | 包装说明写明格式；守卫会拦住 |
| 出现第一人称单数、口语、反问 | 上游技能面向通用文体 | 包装说明限定学术语体；风格诊断器的 `construction` 规则会计分；修改审计的 `fluency_ok` 项 |
| 成本明显高于策略 O | 系统提示词很长，而且每次工具调用都带着全部历史 | 把包装说明和上游原文放在消息最前以命中输入缓存；工具返回保持紧凑；看账本里的缓存命中数 |
| 效果和在 Claude Code 里直接用 humanizer 不一样 | 该技能是为 Claude 系 agent 写的，这里由你选的模型执行 | 如实记录所用模型。如果你的个人 API 可以调用 Claude 模型，可以把 `PAPERTRAIL_AGENT_MODEL` 指向它再跑一次并记录差别 |
| agent 一直不提交 | 结束方式不够明确 | 预算用完时每个工具都返回"现在调用 submit_section"；仍不提交则保持原文 |
| 很多新增句子被判"部分支持" | 摘要说得比较概括 | 如实保留标记并记录比例，不要放宽审计 |
| agent 的调用没有出现在账本里 | `create_agent` 绕过了网关 | 沿用步骤 05 的接入方式，并加一条断言账本行数的测试 |
| 上游文件下载失败 | 网络 | 手动下载后放进目录。不要凭记忆写它的内容 |

## 要记录什么

DEVLOG：上游提交号与摘要；H 与 O 的对比表；你逐句核对的新增句子及结论；所用模型。DECISIONS：包装说明里每条限制及理由；Abstract 的处理方式。`eval/failures.jsonl`：每个被回滚的节、每个被删除的新增句子。


---

<!-- 来源文件：docs/build/STEP_10_gptzero.md -->

# 步骤 10：GPTZero 打分（接口、人工导入、扫描计划）

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0（人工导入）/ P1（API 模式） | 1.5–2 小时 | OpenAI 0；GPTZero 视路线而定 | 步骤 09 |

## 为什么要做这一步

GPTZero 分数是 Track 5 唯一写明"必须"的指标："报告总体 AI 概率和分节明细，修改前与修改后。把截图或 API 输出作为证据放进 Evaluation.pdf。"所以这一步的目标不只是"拿到分数"，而是让每一个分数都**对得上一段确切的文本、有原始证据、可以被别人复核**。

三件容易出问题的事，这一步都要用设计堵住：

1. **分数和文本脱钩。** 扫描之后又改了几个字，再拿旧分数去报告，就是错的。做法：每条分数记录里存被扫描文本的哈希；文本变了，旧分数自动失效。
2. **为了省事去自动化网页。** GPTZero 的服务条款禁止用脚本或机器人访问网站，也禁止自动化或虚假注册账号。做法：没有 API 密钥时走"导出文本 → 真人粘贴扫描 → 录入数值并登记截图"的流程，系统只负责让这个人工流程不出错。
3. **额度不够用。** 一篇论文前后各扫 7 个单元就是 14 次、约 8,000 词。做法：扫描前先出计划，按额度分级，优先保证演示论文有完整的前后分节数据。

还有一条和诚实有关的预期管理：公开资料显示 GPTZero 的训练数据包含改写和"人性化"工具的输出，公开研究也发现零样本改写提示对它基本无效。所以**修改后分数不降、甚至上升，都是可能出现的真实结果**。系统要做的是如实记录它，评估报告要做的是分析它，而不是换一批文本重扫直到好看为止。为防止事后挑结果，主指标现在就定下来（见 SPEC §10）。

## 先读

`docs/SPEC.md` §4 的 `ScoreRecord`、§10、§15；`docs/COURSE_FACTS.md` §7。

## 做什么

1. **扫描单元**：对一个运行的指定版本生成 7 个单元（`full` 与六节）；每个单元有 `unit_id`、词数、文本哈希；文本是导出稿的纯文字形式（去掉引用标记和 Markdown 记号，因为人工粘贴和 API 都应扫描同一份纯文本，这一点要统一并写进评估报告）。
2. `scan plan --run-id <id> --versions v0,final`：打印单元表与总词数；`--tier full|lite`（lite 只含两个版本的 `full` 单元）。
3. `scan export`：把每个单元的文本写到 `runs/<id>/scans/units/<unit_id>.txt`，并生成一张待办清单（Markdown 表格：单元、词数、文本文件、截图应保存的文件名）。
4. `scan import`：逐个单元录入 `ai`、`human`、`mixed` 三个概率、`predicted_class`、扫描日期、截图路径（截图统一放 `eval/gptzero/<run_id>/<unit_id>.png`）。录入时校验：三个概率之和约等于 1；文本文件的当前哈希等于导出时的哈希（不等就拒绝并说明"文本已变化，请重新导出"）。界面里的同一功能在步骤 12 做。
5. `scan api`（有密钥时）：对每个单元调用官方接口，原始返回全量存 `scores/gptzero/raw/`，再解析成 `ScoreRecord`。第一次真实调用后，把实际返回的字段结构记进 DEVLOG，并据此决定是否能直接使用返回里的句级/段级信息。解析不到预期字段时报错，不填默认值。
6. **失效规则**：读取分数时若哈希与当前文本不符，一律视为不存在，并在报告里显示为"待重扫"。
7. **校准扫描**：从人类参考的 `study` 份里取 3–5 段也扫一遍，记录检测器在同题材人类文本上的判断。
8. `mock` 模式仅供测试：生成的记录 `detector="mock"`，报告代码遇到这种记录直接抛错。
9. 报告函数：给定运行，输出"修改前 / 修改后"对比表（全文与六节，带词数、来源模式、扫描日期、检测器版本）。

## 给 Claude Code 的提示词

```
/step 10
```

## 验收

```powershell
uv run pytest -q
uv run papertrail scan plan --run-id <DEV-01 的 run_id> --versions v0,final
uv run papertrail scan export --run-id <DEV-01 的 run_id> --versions v0,final
```

然后**你自己**做一次真实扫描（先只做两个单元，省额度）：把 `v0` 和最终版的 `full` 单元文本分别粘贴到 GPTZero，截图，按清单命名保存，再运行：

```powershell
uv run papertrail scan import --run-id <DEV-01 的 run_id>
uv run papertrail scan report --run-id <DEV-01 的 run_id>
```

期望：测试覆盖哈希不符拒绝导入、概率和不为 1 拒绝、mock 记录进入报告时报错、失效分数显示为待重扫；计划表的词数与文件实际词数一致；报告显示两个已扫单元的前后对比，其余单元显示为待扫。

有 API 密钥时再跑 `uv run papertrail scan api --run-id <id> --units <一个单元>`，确认原始 JSON 已保存、解析成功。

## 人工验收

- 看这第一组真实分数。无论结果如何，把数值、截图文件名、你的解读写进 DEVLOG。这是整个项目里第一次看到"我们的修改对 GPTZero 有没有用"。
- 如果修改后分数没有改善：不要马上去改提示词。先把它记成一条失败案例，带着这个事实进入步骤 14 的实验设计。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| API 返回 401/403 | 密钥无效或套餐不含 API | 核对账户页面；走人工导入 |
| API 返回的字段名与预期不同 | 接口版本差异 | 以原始 JSON 为准改解析器并更新 SPEC §10；绝不猜测字段含义 |
| 网页显示的是百分比整数，API 是小数 | 两种来源精度不同 | 统一存 0–1 的小数；`source_mode` 区分来源；报告里注明人工录入的精度 |
| 短节（例如 Abstract）分数波动大 | 文本太短，检测器本身不稳 | 分数旁边显示词数；评估报告里说明短文本的可靠性限制 |
| 免费额度用完 | 额度按账号计 | 按 `--tier lite` 的优先级取舍；由队友用各自的真实账号分担人工扫描；不要批量注册账号 |
| 前后两次扫描隔了很多天 | 检测器模型可能已更新 | 同一篇论文的前后两个版本在同一次操作里扫完，并记录检测器版本或日期 |
| 导入时提示文本已变化 | 导出后又跑了修改 | 重新导出并重扫；这是保护机制在起作用 |

## 要记录什么

DEVLOG：GPTZero 路线的最终决定与额度情况；第一次真实扫描的数值；API 实际返回的字段结构（如有）。DECISIONS：扫描纯文本的生成规则；主指标的确认。BLOCKERS：额度或密钥问题。


---

<!-- 来源文件：docs/build/STEP_11_graph_cli.md -->

# 步骤 11：用 LangGraph 接成整条流水线，命令行端到端

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 2.5–3 小时 | 约 0.5–1 美元 | 步骤 05–10 |

## 为什么要做这一步

到这里每个环节都能单独运行了，这一步把它们接成一条从 brief 到终稿的流水线。接线用 LangGraph 的状态图，理由有四个：

1. **顺序和分支写在图里，而不是散在代码里。** 课程笔记的原则是"必须发生的事用图的边来保证"。核查必须在写作之后、冻结 v0 必须在修改之前，这些都是边。
2. **暂停与恢复是现成的。** 选想法的地方用 `interrupt()` 暂停，界面拿到问题、等人回答、再用 `Command(resume=...)` 继续。课程的 deep agent 示例用的就是这个机制。
3. **逐步的事件流。** `stream(..., stream_mode="updates")` 每完成一个节点吐一次更新，界面的进度显示直接建立在它上面。
4. **架构图可以由代码生成。** 展示要求一张"每个方框写它做的事"的架构图和一页"跟着一个请求走一遍"，图结构能直接导出。

接线时坚持一条纪律：**节点只是薄薄一层**，它从状态里取输入、调用前面步骤写好的函数、把结果写回状态和存档。业务逻辑不写在节点里。这样做的好处是，万一 LangGraph 的某个行为和预期不一样，受影响的只有接线这一层。

这一步结束时要拿到三个实测数字：quick 模式的耗时和成本、full 模式的耗时和成本、从中断处续跑是否正确。它们决定了现场演示敢不敢跑实时。

## 先读

`docs/SPEC.md` §2、§5、§8、§11、§13；课程 deep agent 示例里 `get_state`、`interrupts`、`stream`、`Command(resume=...)` 的用法；本机已安装 LangGraph 版本的文档中 `StateGraph`、条件边、checkpointer 的部分。

## 做什么

1. **状态**：`PipelineState`（TypedDict），只放 JSON 可序列化的内容：`run_id`、`mode`、`brief`、各阶段产物的摘要或路径、当前版本号、循环计数、停止原因、错误信息。大对象以存档为准，状态里放引用即可。
2. **图**：节点顺序见 SPEC §2。`style_loop` 用"打分并决定 → 修改并守卫 → 回到打分"的条件边实现，或封装为一个内部循环的节点；两种都可以，选你能写出清晰测试的那种并记 DECISIONS。checkpointer 用 `InMemorySaver`。
   下半场节点按 `--strategy`（或环境变量 `PAPERTRAIL_STYLE_STRATEGY`）分派到策略 O 的循环或策略 H 的重写 agent，两者之后的 `finalize` 相同。两条流程都要有端到端的测试。
3. **每个节点的统一外壳**：发 `start` 事件 → 检查存档里是否已有同一输入哈希的产物（有则复用并发 `end` 事件，标明 `reused`）→ 执行 → 原子写产物 → 更新 manifest → 发 `end` 事件（带耗时、成本）。异常时发 `error` 事件、保存状态、向上抛出。
4. **事件**：全部写入 `events.jsonl`。事件的 `message` 要是给人看的一句英文，例如 "Searching Semantic Scholar: 'bitcoin return forecasting' (venue=ICAIF) → 3 results, relaxing venue"。界面和回放都靠它。
5. **`run` 与 `resume`**：`run` 新建运行并执行到结束或中断；命令行下遇到中断就在终端里提问，`--auto` 时按规则作答。`resume --run-id` 依靠存档续跑：已完成的阶段全部复用。
6. **模式**：quick 与 full 的参数见 SPEC §13，集中在 `config.py`。
7. **结束时打印**：各节点耗时与成本表、总计、最终稿路径、循环停止原因。
8. **导出架构图**：把图结构导出为 Mermaid 文本存到 `docs/architecture.mmd`（用已安装版本提供的方法）。
9. 删除 `scripts/thin_slice.py`，README 补上真实的命令行用法。
10. **应急条款**：如果图的接线在某个问题上卡住超过约 45 分钟，写一个顺序调用各节点函数的简易 runner 让端到端先跑通，记 DECISIONS，然后再回头解决。

## 给 Claude Code 的提示词

```
/step 11
```

## 验收

```powershell
uv run pytest -q
uv run papertrail run --brief eval/tasks/dev/DEV-01.yaml --mode quick --auto
uv run papertrail run --brief eval/tasks/dev/DEV-01.yaml --mode quick --auto --strategy H
uv run papertrail run --brief eval/tasks/dev/DEV-02.yaml --mode full --auto
uv run papertrail run --brief eval/tasks/dev/DEV-04.yaml --mode quick --auto
uv run papertrail budget
```

续跑测试（手动）：

```powershell
uv run papertrail run --brief eval/tasks/dev/DEV-03.yaml --mode quick --auto
# 看到 draft 节点开始后按 Ctrl+C 中断，记下 run_id
uv run papertrail resume --run-id <run_id>
```

期望：

- 测试（FakeLLM + 夹具）：整条图在不联网的情况下跑通；中断后恢复时 `ideate` 没有被重新执行；某节点抛错时状态和已完成的产物都在；同一 `run_id` 重跑时已完成阶段显示为复用。
- 三个真实运行都产出 `final.md` 和 `report.json`。DEV-04 是非比特币题目，用来确认系统没有被写死在一个领域上（老师现场可能给任何题目）。
- 续跑：中断前已完成的阶段全部显示复用，没有重复花钱，最终产物完整。
- 记录实测值：quick 的耗时与成本、full 的耗时与成本。

## 人工验收

- 对照 SPEC §13 的目标（quick ≤4 分钟、≤0.35 美元）。达不到时看节点耗时表，找最慢的两个节点，和 Claude Code 讨论是减来源数、降并发等待，还是调整目标。结论写 DECISIONS。
- 通读 DEV-01 的 `events.jsonl`：一个没看过代码的队友能不能凭这些事件说出系统做了什么？不能就改事件文案。
- 读一遍 DEV-04 的终稿，确认换了领域后各环节没有出现"比特币"相关的残留措辞。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 恢复后前面的节点又跑了一遍 | 把 `interrupt()` 和有副作用的代码放在了同一个节点，或 `thread_id` 变了 | 拆节点；同一运行固定 `thread_id = run_id` |
| 状态无法序列化 | 状态里放了 Pydantic 对象或 `datetime` | 状态只放 `model_dump(mode="json")` 的结果 |
| 节点异常后整个运行"静默结束" | 异常被捕获后没有重新抛出 | 外壳里记录后必须向上抛；CLI 以非零码退出并打印续跑命令 |
| 循环停不下来 | 条件边没有覆盖所有停止原因，或 `recursion_limit` 被调得很大 | 四种停止原因各写一条测试；保留默认的步数上限作为最后一道闸 |
| Windows 上出现事件循环相关报错 | 混用了同步与异步接口 | 全程使用同步接口；并发只用线程池 |
| quick 模式超时严重 | 检索限速等待（S2 无密钥每次 3 秒）累积 | quick 模式减少检索次数并优先命中缓存；演示用的题目提前跑过一遍以预热缓存（这是课程允许的"慢任务提前跑"） |
| 并发写账本或事件文件时内容错乱 | 多线程同时写 | 统一经过带锁的写入函数 |
| 复用判断过于激进，改了提示词却还在用旧产物 | 输入哈希没包含提示词版本和配置 | 哈希里加入提示词版本、模式参数、上游产物哈希 |

## 要记录什么

DEVLOG：三次运行的节点耗时与成本表；续跑测试的过程；与目标的差距及调整。DECISIONS：循环的实现方式；任何应急 runner 的启用与撤销。这是 P0 的里程碑，在 DEVLOG 里明确写一句"端到端已跑通"和对应的提交号。


---

<!-- 来源文件：docs/build/STEP_12_ui.md -->

# 步骤 12：网页界面（Streamlit）

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0（四页的必须项）| 4–5 小时 | 约 0.5 美元 | 步骤 11 |

## 为什么要做这一步

界面占评分的 15%，评分标准写的是"体验优先，好用比好看重要"。它还直接决定另外两项：现场演示（4 分钟）和问答环节老师现场出题。所以界面的设计目标只有一个：**让一个第一次见到它的人，在几分钟内看懂系统做了什么、凭什么相信它。**

对这个项目，"凭什么相信"具体是三样东西，界面必须让它们一眼可见：

1. **论断有出处。** 点任意一句带引用的话，旁边显示它依据的证据原文和论文链接。这是上半场"想法必须真实"最直观的证明。
2. **修改有记录。** 修改前后并排显示，每处改动标明被接受还是被拒绝、为什么。分数怎么逐轮变化画成一条线。这是下半场"写、打分、改"的证明，也直接对应要求交付的"前后对比示例"。
3. **过程看得见。** 长任务运行时，页面持续显示现在在做什么（"正在检索……结果太少，放宽会议限制"）。一个转圈的图标会让人以为卡死了。

还有一个为现场准备的功能：**回放模式**。它读取一次已经存档的运行，按原来的节奏把事件和结果重放出来，不需要网络和密钥。现场网络出问题、API 限流、评分者没有密钥，都靠它。

Streamlit 有一个必须理解的运行方式：用户每点一次按钮，整个脚本从头重新执行一遍。所以不能把"运行流水线"简单写成按钮回调里的一个长函数然后指望页面状态保留。课程的 deep agent 示例已经演示了正确的写法：把会话线程号放进 `st.session_state`，用 `stream(...)` 边跑边更新页面，用 `get_state(...).interrupts` 判断是否在等人输入。

## 先读

`docs/SPEC.md` §12；`docs/COURSE_FACTS.md` §4；课程 `deepagent/app.py`（Streamlit 聊天应用的完整范例）；一个真实运行目录里的 `events.jsonl`。

## 做什么

1. **结构**：`app.py` 为入口，四个页面放 `src/papertrail/ui/`。编译好的图和 checkpointer 放进 `st.cache_resource`；当前 `run_id` 同时写入 `st.session_state` 和 URL 查询参数，刷新页面后据此从存档恢复显示。
2. **Research 页**：brief 表单（领域、可选想法、目标 venue、年份下限、模式）；三个示例按钮一键填入（比特币收益预测、带想法的难例、一个非比特币题目）；开始后用状态容器逐条显示事件；来源表（标题带链接、年份、venue、入选理由）；候选想法卡片（主张、空白、查新结论和最接近的论文），每张卡片一个选择按钮。
3. **Draft & Revise 页**：左侧六节正文，带引用的句子可点击，右侧显示该句的证据引句、转述、来源和审计结论；版本下拉框；并排对比视图（修改处高亮，被拒绝的候选折叠显示并附原因）；每轮密度折线图和六类症状的分项柱状图；"人工编辑这一段"：改完提交后过同一套守卫，通过则生成 `human_edit` 版本，不通过则显示原因。
   另加：开始运行前可以选择下半场流程（O 或 H）；策略 H 的结果里，新增句子用底色标出并显示出处，可展开查看 agent 的工具调用轨迹。
4. **Evaluation 页**：GPTZero 前后对比表（全文与各节，带词数和来源模式）；待扫描单元列表，每个单元提供复制文本按钮、三个概率的输入框和截图上传；已有基线运行时显示对比。任何地方都不把 linter 的分数称为 "AI probability"。
5. **Runs & Export 页**：历史运行表（时间、题目、模式、状态、成本、耗时）；下载 `final.md`；成本明细；**回放**：选择 `examples/runs/` 或 `runs/` 里的一个运行，按事件顺序重放，可调速度。
6. **无密钥行为**：没有 `OPENAI_API_KEY` 时，页面顶部显示一条说明，实时运行按钮禁用，回放可用。
7. **错误呈现**：任何失败都显示"哪一步、原因、建议的下一步"和一个"从断点继续"的按钮。
8. **口令**：设置了 `APP_PASSCODE` 时先要求输入口令。
9. 挑一到两个完整的运行复制到 `examples/runs/` 并提交（确认其中没有密钥和不该公开的内容）。
10. 界面文字全部用英文。配色和排版保持朴素：信息层次清楚比装饰重要。

## 给 Claude Code 的提示词

```
/step 12
```

这一步工作量最大。建议分两次会话：第一次做第 1、2、5、6、7 项并验收（能跑、能回放），`/clear` 后第二次做第 3、4、8、9 项。

## 验收

```powershell
uv run pytest -q
uv run streamlit run app.py
```

在浏览器里逐项检查（这是你的验收清单，也是之后录演示视频的脚本）：

- [ ] 点示例按钮 → 开始 → 能看到逐条进度，期间页面不像卡死
- [ ] 出现三个候选想法 → 点选一个 → 流程继续
- [ ] 正文里点一句带引用的话 → 右侧出现证据原文和链接
- [ ] 切到并排对比 → 看得到被接受和被拒绝的修改及原因
- [ ] 分数折线和分项图显示正常
- [ ] 人工改一段：故意改掉一个数字 → 被守卫拒绝并说明原因；正常改写 → 通过
- [ ] Evaluation 页能录入一个单元的 GPTZero 数值
- [ ] 刷新浏览器 → 仍显示同一个运行
- [ ] 回放一个示例运行，全程不发任何网络请求
- [ ] 把 `.env` 临时改名后重启 → 页面提示无密钥，回放仍可用（测完改回来）
- [ ] 输入一个明显不合法的 brief（空领域）→ 得到人能看懂的提示

`uv run pytest -q` 中应包含用 Streamlit 自带测试工具对各页面做的冒烟测试（页面能渲染、无异常），以已安装版本支持的方式为准。

## 人工验收

找一位没看过这个项目的人（队友最合适），不做任何讲解，让对方自己从示例按钮开始操作 5 分钟。记下对方卡住的地方和问的问题。每一个卡点都是要改的界面问题。这一条对应评分标准里的"体验优先"，也顺便完成了让队友了解项目的任务。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 点任何控件，流水线都从头再跑 | 把运行写在了脚本主体里，每次重跑都触发 | 用 `session_state` 记录运行阶段；只有显式的开始/继续动作才调用图；已完成的内容从存档读 |
| 运行期间页面不更新 | 一次性 `invoke` 而不是 `stream` | 用 `stream(..., stream_mode="updates")`，每个更新写一条到状态容器 |
| 选想法之后回到初始页 | 中断状态没有保存或线程号变了 | 线程号固定为 `run_id`；每次重跑先用 `get_state` 判断是否处于中断 |
| 刷新后内容丢失 | 只存在 `session_state` 里 | `run_id` 进 URL，内容从存档恢复 |
| 可点击句子实现起来很别扭 | Streamlit 没有原生的"点句子"控件 | 用每句一个小按钮或一个句子选择器来替代，不要为此引入自定义前端组件 |
| 并排对比很难看清 | 整段文字差异太碎 | 以句子为单位对比；未改动的句子灰显 |
| 页面越用越慢 | 每次重跑都重新读取并解析全部存档 | 对读取函数加 `st.cache_data`，以文件修改时间作为缓存键的一部分 |
| 端口被占用 | 已有一个实例在运行 | 换端口：`uv run streamlit run app.py --server.port 8502` |

## 要记录什么

DEVLOG：界面验收清单的结果；旁观测试中对方卡住的地方和你做的修改；截图若干（存 `docs/img/`）。DECISIONS：为适应 Streamlit 而做的交互取舍。


---

<!-- 来源文件：docs/build/STEP_13_eval_tooling.md -->

# 步骤 13：评估工具与数据

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P1 | 3–4 小时 | 约 0.3 美元（试跑） | 步骤 11；人类参考段落已在步骤 08 收集 |

> **第二部分（暂缓）：** 这一步等 MVP（步骤 00–12 与 09B）完成，并且你和小组商量好论文方向、评估题目和分工之后再启用。文中的日期是课程截止前的参考安排。对照现在是五组：B0、v0、G、O、H。

## 为什么要做这一步

评估占 15%，评分看的是"证据的严谨和诚实、失败分析的深度"，课程原文还专门说"夸大的数字比偏低的数字扣分更多"。评估要回答的问题只有一个：**你怎么知道系统有用？**

把这个问题拆开，对应 Evaluation.pdf 的五项必备内容，就得到要造的工具：

| 报告要求 | 需要的工具 |
|---|---|
| 与基线对比（"同样的提示词直接给 ChatGPT/Claude"） | 基线运行器：同一模型、只给 brief、一次调用 |
| 分类别的结果 | 指标按"任务类型 / 领域 / 章节 / 症状类别"分组的汇总 |
| 评估集怎么建的、为什么没有偏向自己 | 任务文件格式、留出集的来源记录和冻结时的哈希 |
| 至少 10 个逐个分析的失败案例 | 失败日志工具（从第一天起就在攒） |
| 人类读者研究 | 题目生成、分配、计分 |

先造工具、再跑正式数字，是为了避免"边跑边改口径"。所有指标的定义、抽样方法、统计方法在 `eval/PROTOCOL.md` 里已经写定，这一步是把它们变成代码，并在一个开发任务上试跑一遍，确认每张表都出得来。

有两项评估必须由人来做，工具的任务是让人工部分**省时、不出错、不可挑拣**：

- **论断支持度的人工抽查**：自动审计是模型做的，它自己也会错。所以要从每篇终稿里随机抽若干带引用的句子，由人对照证据判断。抽样用固定的随机种子，先抽好再看，不能挑。
- **人类读者研究**：Track 要求至少 3 位读者看混在一起的真实段落和生成段落，猜哪个是哪个，并如实报告准确率。工具负责出题、保证同一段内容的不同版本不会让同一位读者都看到、收卷计分。

## 先读

`eval/PROTOCOL.md` 全文；`docs/COURSE_FACTS.md` §6、§7；`docs/SPEC.md` §9 的策略阶梯、§11。

## 做什么

1. **任务文件**：`eval/tasks/dev/*.yaml` 已提供；`eval/tasks/BRIEF_TEMPLATE.yaml` 是给队友写留出任务用的模板。加载器校验字段并计算每个文件的哈希。
2. **`baseline`**：对一个 brief 用 `baseline_plain` 提示词做一次 `writer` 调用，产物存成一个独立运行（`manifest.kind="baseline"`），切分出六节，提取它自带的参考文献列表。
3. **引用存在性检查**（主要用于基线）：对基线稿的每条参考文献，用标题到 Semantic Scholar 和 arXiv 检索，按标题相似度和年份、作者判断"找到 / 疑似 / 未找到"，结果写成表格供人工复核。**自动结论只是初筛，最终计数以人工复核为准**，报告里两者都给。
4. **对照臂**：`eval run --split dev|heldout` 对每个任务执行：B0 基线；系统运行到 v0；从同一份 v0 分别跑 G 和 O 两条修改链。所有运行用 `--auto`。
5. **指标汇总**（每篇、每个版本）：六节是否齐全与各节词数；引用键有效率（系统）与引用存在率（基线）；自动审计各结论的数量；风格密度及六类分项；FK 年级；守卫拒绝数及原因分布；成本与耗时；GPTZero 分数（有则填，无则标待扫）。
6. **人工抽查工具** `eval audit-sample`：对每篇终稿，用固定种子随机抽至多 10 个带引用的句子，导出 CSV（句子、被引来源、证据引句、一个空的人工判断列和备注列）。`eval audit-import` 读回填好的 CSV，计算人工结论的分布，以及与自动审计的一致率。
7. **人类研究** `study build`：按 `eval/PROTOCOL.md` 第 6 节生成每位读者的题目表（题目顺序随机、去掉引用标记、不显示来源），输出每人一个 CSV 和一份可打印的 HTML；另存一份只有你能看的答案表。`study score`：读回答卷，输出总体准确率、三类段落各自"被判为人类"的比例及置信区间、每位读者的准确率。
8. **失败日志**：`eval/failures.jsonl` 的字段与 `failures add` 小工具见 `eval/PROTOCOL.md` 第 7 节；`eval report` 里要能把失败按类型汇总，并导出"候选的 10 个重点案例"供你逐个写分析。
9. **报告生成** `eval report --split dev|heldout`：生成 `eval/results/<split>/report.md`，包含全部表格、分组汇总、图表文件。表格里缺失的数据显示为空并标注原因，不许补零。
10. 统计函数（比例的精确二项置信区间、配对差值、秩相关）要有单元测试，用手算过的小例子核对。

## 给 Claude Code 的提示词

```
/step 13
```

## 验收

```powershell
uv run pytest -q
uv run papertrail baseline --brief eval/tasks/dev/DEV-01.yaml
uv run papertrail eval run --split dev --only DEV-01
uv run papertrail eval audit-sample --split dev --only DEV-01
uv run papertrail study build --dry-run
uv run papertrail eval report --split dev
```

期望：测试覆盖抽样的可重复性（同一种子同一结果）、读者分配规则（同一内容单元的两个版本不会分给同一位读者）、计分与置信区间的数值正确、mock 分数进入报告时报错；DEV-01 上生成完整的一行结果（基线、v0、G、O）；抽查 CSV 和人类研究的试生成题目表都能打开阅读；报告能生成，没有数据的列明确标注。

## 人工验收

- 打开基线稿的引用存在性表，亲手核对其中 5 条：自动判断对不对？基线编造引用的情况有多少？这很可能是上半场最有说服力的一组对比数字，但要以你核对后的结果为准。
- 自己做一遍 DEV-01 的抽查 CSV（10 句），体会一下每句要花多久，据此估计留出集抽查的总工作量。
- 看试生成的人类研究题目：去掉引用标记后，有没有段落因为格式而暴露身份（例如只有生成段落里有某种符号）？有就要在出题时统一处理。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 基线稿的章节切不出来 | 基线的小标题写法不固定 | 用宽松的标题匹配；仍切不出的记为"结构不完整"并如实计入，而不是手工修好 |
| 标题检索把不同论文判成同一篇 | 相似度阈值太低 | 同时比较年份和第一作者；拿不准的一律标"疑似"交人工 |
| 人类段落和生成段落长度差别明显 | 取段规则不同 | 出题时把两类段落都限制在同一词数范围，超出的不入选 |
| 人类段落里有 "Table 2"、"Section 4" 之类的指代而生成段落没有 | 体裁痕迹 | 选人类段落时避开含图表指代的；或在两类中都过滤 |
| 抽查工作量超出预期 | 篇数乘以每篇句数太多 | 按协议允许的下限执行（每篇至少 6 句），并在报告里写明样本量 |
| 想在看到结果后换指标 | 事后挑选 | 协议里主指标已写定；新增的分析可以做，但要标注为"事后探索" |

## 要记录什么

DEVLOG：DEV-01 试跑得到的完整结果行；你亲手核对的 5 条引用与 10 句抽查；人工部分的实际耗时估计。DECISIONS：任何对协议的修改（必须在跑留出集之前）。


---

<!-- 来源文件：docs/build/STEP_14_dev_experiments_freeze.md -->

# 步骤 14：开发集实验、调参、冻结

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P1 | 3–4 小时（严格限时） | 约 1.5–2.5 美元 | 步骤 13 |

> **第二部分（暂缓）：** 这一步等 MVP（步骤 00–12 与 09B）完成，并且你和小组商量好论文方向、评估题目和分工之后再启用。文中的日期是课程截止前的参考安排。对照现在是五组：B0、v0、G、O、H。

## 为什么要做这一步

课程原文："不要在评估集上调参然后报告分数。如果你用它做过开发，要说明，并另外报告留出集的结果。"所以调参和正式评估必须用两批不同的题目，中间用一个不可抵赖的时间点隔开。这一步做三件事：

1. **在开发集上把系统调到你满意。** 这是最后一次可以改提示词、阈值、参数的机会。
2. **做 Track 点名要的平台期实验。** 原文："告诉模型'写得像人'通常有一点帮助，然后进入平台期。测量它，展示平台期，再往前走。"这需要把修改轮数拉长，逐轮记录分数，看曲线在哪里走平。
3. **冻结。** 把此刻的代码、提示词、阈值、评估协议用一个 Git 标签固定下来，并把主指标和判定标准写成文字。之后再跑留出集，任何人都能从提交历史验证"留出集的数字不是调出来的"。

关于"再往前走"：这是 Track 留给各队的开放题，也是 35% 的"问题解决"分里最能拉开差距的部分。先说清楚我的判断依据和不确定性。公开资料显示 GPTZero 用改写和"人性化"工具的输出做过对抗训练，公开研究也报告零样本改写提示对它基本无效。所以我**不预期**有哪种提示词技巧能把分数稳定降下来；有价值的结果更可能是下面这种形式："通用提示在第 1 轮后走平；定向修改把我们自己的风格指标降到了人类参考范围，同时守卫保证事实零改动；GPTZero 的变化是多少；人类读者的判断是多少；这几个指标之间是否一致。"如果实测结果比这乐观，当然更好，但要用数据说话。

可以尝试的"往前一步"按性价比排序如下，每一个都是待检验的假设，做哪几个取决于剩余时间和额度：

| 尝试 | 想法 | 代价 |
|---|---|---|
| 人工润色臂 | 由你在界面里对被标出的句子亲手改几处，走同一套守卫 | 不花 API；每篇约 15 分钟；最诚实也最可能有效 |
| 检测器反馈（S3） | 只改 GPTZero 自己标出的"像 AI"的句子 | 需要 API 返回句级标记，或手工抄录被高亮的句子 |
| 范例引导（S4） | 给模型看 2 段人类参考段落作为风格范例 | 要加"不得与范例有 6 词以上重合"的检查 |
| 写作阶段就带规则 | 把六类症状的规则放进写作提示词，对比"循环"是否还有额外作用 | 一次额外的写作运行 |

## 先读

`eval/PROTOCOL.md` 第 3、4、5、8 节；`docs/SPEC.md` §9、§10；到目前为止的 `eval/failures.jsonl`。

## 做什么（限时进行，到点就冻结）

1. **跑开发集全量**：`eval run --split dev`（DEV-01 到 DEV-04），生成开发集报告。
2. **读失败、改系统（限 90 分钟）**：把 `eval/failures.jsonl` 按类型排序，从出现最多的类型开始改。每次改动只针对一类问题，改完重跑受影响的任务，在 DEVLOG 记录"改了什么、哪个指标怎么变了"。时间到就停，剩下的问题进"已知局限"。
3. **平台期实验**：取 2 个开发任务，从各自的 v0 出发，分别用 G 和 O 跑到 5 轮（`--rounds 5`），每轮记录风格密度和分项。GPTZero 只在第 0、1、2、5 轮扫全文（额度紧时只扫第 0、2、5 轮；再紧就只做 1 个任务）。把逐轮数据画成曲线，存入 `eval/results/plateau/`。
4. **"往前一步"的尝试**：从上表选 1–2 项，在同样的 2 个开发任务上做，记录同一组指标。
5. **确定最终配置**：主流程的修改轮数上限、采用的策略、各阈值。原则是选简单的：两个配置效果接近时选轮数少、成本低的那个。
6. **写预注册文件** `eval/PREREGISTRATION.md`：主指标（全文的 GPTZero `ai` 概率，修改前后配对比较）；次要指标清单；判定标准的原话（例如"改善"指什么、"事实保持"指什么）；留出集的任务数与来源；人类研究的样本量与计分方式；遇到缺失数据怎么处理；哪些分析属于事后探索。
7. **冻结**：确认工作区干净、测试全过，然后由你执行：

```powershell
git tag -a v1.0-freeze -m "Freeze system and evaluation protocol before held-out runs"
git push origin v1.0-freeze
```

8. 冻结之后才向队友索取留出任务文件，放入 `eval/tasks/heldout/`，提交并记录每个文件的哈希。

## 给 Claude Code 的提示词

```
/step 14
```

并在同一条消息里补充你的限制，例如：`这一步总时长不超过 3 小时，GPTZero 只有约 N 次全文扫描额度，据此给我一个取舍后的实验计划。`

## 验收

- [ ] `eval/results/dev/report.md` 存在，四个开发任务都有完整结果行
- [ ] `eval/results/plateau/` 里有逐轮数据表和曲线图
- [ ] `eval/failures.jsonl` 至少 8 条，且每条都有类型和简要原因
- [ ] `eval/PREREGISTRATION.md` 已提交
- [ ] `uv run pytest -q` 与 `uv run ruff check .` 通过
- [ ] 标签 `v1.0-freeze` 存在于远端
- [ ] 留出任务文件的提交时间晚于冻结标签

## 人工验收

- 看平台期曲线，用两三句话写下你看到的事实（哪条线在第几轮走平、G 和 O 的差别、GPTZero 与风格密度的走势是否一致）。这几句话就是展示时"结果"那一页的草稿。
- 把预注册文件念给一位队友听，确认对方听得懂主指标是什么。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 调参停不下来 | 没有时间盒 | 到点就停；没解决的问题写进局限。留出集评估和交付物比多调一轮更值钱 |
| 改了一处，别的任务变差 | 在少量开发任务上过拟合 | 每次改动后重跑全部开发任务再决定是否保留 |
| GPTZero 额度在这一步用掉太多 | 平台期实验扫得太密 | 先算清留出集和演示所需的额度并预留，剩下的才给实验 |
| G 的曲线第一轮就不动，O 的曲线降得多但 GPTZero 不变 | 两种指标测的不是同一件事 | 这是有信息量的结果：如实画出来，并在报告里讨论 |
| 冻结后发现一个会崩溃的 bug | 测试没覆盖到 | 允许修复，但要在 DECISIONS 记录，判断它是否改变系统行为；改变了就必须重跑全部留出任务，并打新标签 |
| 想在冻结后改提示词 | 看到了留出集的结果 | 不允许。把想法记为"未来工作" |

## 要记录什么

DEVLOG：开发集每次改动的前后指标；平台期实验的数据和你的文字结论；"往前一步"每个尝试的结果（包括无效的）；冻结的提交号和时间。DECISIONS：最终配置及理由。


---

<!-- 来源文件：docs/build/STEP_15_heldout_eval.md -->

# 步骤 15：留出集正式评估

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P1 | 机器运行约 1.5 小时；人工部分约 4–5 小时，跨两到三天 | 约 2–3 美元 | 步骤 14 已冻结；队友的留出任务已到位 |

> **第二部分（暂缓）：** 这一步等 MVP（步骤 00–12 与 09B）完成，并且你和小组商量好论文方向、评估题目和分工之后再启用。文中的日期是课程截止前的参考安排。对照现在是五组：B0、v0、G、O、H。

## 为什么要做这一步

这一步产出 Evaluation.pdf 里所有要报告的正式数字。它的可信度来自三条纪律，每一条都能被第三方核对：

1. **题目不是你出的。** 留出任务由队友按模板写，在冻结之后才交到你手里。评估报告里"评估集怎么建的、为什么没有偏向自己"这一问，答案就是这条。
2. **系统在看到题目之前已经固定。** 冻结标签的时间早于留出任务文件的提交时间，Git 历史可查。
3. **跑出来是什么就报什么。** 包括分数没降的论文、被守卫拒绝的修改、检索不相关的来源。课程原文说只展示成功的队伍得分会很低。

人工部分是这一步真正耗时的地方，而且要等别人，所以要**先发出去再做别的**。人类读者研究最晚在 12/9 把题目发给三位读者，这样 12/11 展示时至少有初步结果，12/13 交报告前有完整结果。

## 先读

`eval/PREREGISTRATION.md`；`eval/PROTOCOL.md` 全文；`docs/COURSE_FACTS.md` §6。

## 做什么

### A. 机器部分（按顺序）

```powershell
git status                      # 必须干净，且位于 v1.0-freeze 或其后的无行为改动提交
uv run papertrail budget        # 确认余额够：估算每个任务约 0.4–0.6 美元（基线 + v0 + G + O + H；H 较贵，估算偏低时以账本为准）
uv run papertrail eval run --split heldout
uv run papertrail eval report --split heldout
```

运行中途失败：用 `resume` 续跑。如果某个任务反复失败，把它记为失败案例并在报告里计入，不要悄悄换一道题。

### B. 人工部分（并行推进）

1. **GPTZero 扫描**：`scan plan` 看总量，按额度选 `full` 或 `lite` 级别，导出、扫描、截图、导入。同一篇论文的前后版本在同一次操作里扫完。演示用的那篇论文优先做完整的 14 个单元。
2. **引用存在性复核**：打开每篇基线稿的引用检查表，人工确认"未找到"和"疑似"的条目。
3. **论断支持度抽查**：`eval audit-sample --split heldout`，填 CSV，`eval audit-import`。条件允许时请一位队友独立做其中约 20%，报告两人的一致率。
4. **人类读者研究**：
   - `study build` 生成三位读者的题目；
   - 把题目和 `eval/study/READER_INSTRUCTIONS.md` 发给读者（读者之前不能看过系统的任何输出；你自己不能当读者）；
   - 回收答卷后 `study score`。
5. **失败案例分析**：`eval report` 会导出候选案例。从中选至少 10 个，覆盖尽量多的类型，逐个写：现象、所在环节、根因、是否被系统自己发现（守卫或审计是否拦住）、如果有更多时间会怎么改。写在 `eval/results/heldout/FAILURES.md`。

### C. 汇总

`eval report --split heldout` 在人工数据导入后重新生成。检查每张表的每个空格：要么有数，要么标明"未测"及原因。

## 给 Claude Code 的提示词

```
/step 15
```

并提醒它：`现在处于冻结之后。除了会导致崩溃的 bug，不做任何改动；任何改动先问我。`

## 验收

- [ ] 每个留出任务都有基线、v0、G、O、H 五组结果（或有明确记录的失败）
- [ ] GPTZero：至少演示论文有修改前后的全文与分节分数及截图；其余论文至少有全文前后分数
- [ ] 抽查 CSV 已填并导入，报告里有人工结论分布和与自动审计的一致率
- [ ] 人类研究：至少 3 位读者的答卷已计分（展示前可以先有部分结果，但提交前必须完整）
- [ ] `eval/results/heldout/FAILURES.md` 至少 10 个逐个分析的案例
- [ ] 报告里所有数字都能追溯到 `runs/` 里的存档文件或 `eval/` 里的人工表格

## 人工验收

读完整份留出集报告后，用自己的话回答下面四个问题，写进 DEVLOG。它们就是答辩时最可能被问到的：

1. 和直接把题目丢给模型相比，这个系统在哪一项上明显更好？数字是多少？
2. 修改循环让什么变好了？有没有让什么变差？
3. GPTZero 的结果说明了什么？它和我们自己的风格指标、和人类读者的判断一致吗？
4. 系统最常见的失败是什么？

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 队友的 brief 写得太宽或太怪 | 这正是留出集的价值 | 原样运行；系统处理不好就是一条失败案例 |
| 某任务检索结果很少 | 题目冷门或 S2 被限流 | 如实运行并记录；不要手工补论文 |
| 读者没按时回 | 人的事情总会拖 | 12/9 就发出；展示用已回收的部分并注明样本量；提交前补齐 |
| 读者准确率很高（生成段落几乎都被认出） | 文字确实还像 AI，或段落有体裁痕迹 | 如实报告；回看被认出的段落，把读者的理由整理进失败分析 |
| 人工抽查发现自动审计错判很多 | 审计模型能力有限 | 报告一致率，并在局限里说明"自动审计不能替代人工核对" |
| 余额不足以跑完 | 开发阶段花多了 | 按协议的降级顺序：先减 G 臂的轮数，再减任务数（必须在报告中说明减了哪些以及原因）；不要改用更弱的模型只跑一部分任务 |
| 发现冻结版有 bug | 见步骤 14 | 记录、判断是否影响行为、必要时全部重跑 |

## 要记录什么

DEVLOG：运行日期、提交号、总成本；人工各部分的完成时间和参与者；四个问题的回答。`eval/results/heldout/` 下的全部表格、图、截图清单要提交进仓库（读者答卷去掉姓名，用 R1、R2、R3 代替）。


---

<!-- 来源文件：docs/build/STEP_16_deliverables.md -->

# 步骤 16：课程交付物、干净检出测试、公开仓库

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 12/10 前约 4 小时（幻灯片与备用视频）；12/12–13 约 6 小时（其余文件） | 约 0.3 美元 | 步骤 12；评估结果随步骤 15 的进度填入 |

> **第二部分（暂缓）：** 这一步等 MVP（步骤 00–12 与 09B）完成，并且你和小组商量好论文方向、评估题目和分工之后再启用。文中的日期是课程截止前的参考安排。对照现在是五组：B0、v0、G、O、H。

## 为什么要做这一步

前面做的一切要通过两批文件（12/10 的两个、12/13 压缩包里的六个）和一次 15 分钟的展示才能变成分数。课程对文件名、页数、时长的要求是硬性的，原文写明"不合规的文件名会丢分"。这一步把交付要求逐条变成检查清单，并安排好先后：**12/10 17:00 的截止只需要幻灯片和备用视频**，其余文件到 12/13 才交，不要把顺序做反。

这一步也是"让队友了解整个项目"落地的地方。Documentation.pdf 的九节内容和展示里必须有的那一页"跟着一个请求走一遍"，本质上就是把 DEVLOG、DECISIONS、SPEC 和一次真实运行的存档整理成别人能读的形式。前面每一步都认真记了，这里就是整理；没记，这里就得凭回忆补，而且补不准。

## 先读

`docs/COURSE_FACTS.md` 全文（这是逐条核对的依据）；`docs/DEVLOG.md`、`docs/DECISIONS.md`；`eval/results/` 下已有的报告。

## 做什么

### A. 12/10（周四）17:00 前必须完成

1. **`docs/WALKTHROUGH.md`（英文）**：选一次真实的运行，按时间顺序写出一个请求经过的每一步：这一步做了什么（一句大白话）、输入输出是什么（引用存档里的真实片段）、对应代码在哪个文件哪个函数。这份文件是幻灯片里 "follow one request" 那一页和 Documentation 第 3 节的原始材料。
2. **幻灯片** `Presentation_GroupNN.pptx`（NN 是两位组号，大小写一致）：
   - 第 1 页：组号、全体成员姓名与学号、公开 GitHub 链接、demo 链接；
   - 目标（用户是谁、要完成什么事、为什么重要）；
   - Follow one request（必须有）；
   - 架构图：不超过约 7 个方框，每个方框写它做的事而不是产品名；
   - 结果与局限：对比基线的数字、失败案例；
   - 教训。
   内容以 3 + 2 分钟能讲完为限。让 Claude Code 先出每页的文字和图表数据，你再放进幻灯片工具排版。
3. **备用演示视频** `Presentation_GroupNN.mp4`，不超过 4 分钟：录一遍完整的界面操作（示例题目 → 进度 → 选想法 → 正文与证据 → 修改对比与分数 → GPTZero 前后）。录制用回放模式或已预热缓存的真实运行都可以，但画面必须是真实系统。
4. **仓库公开前的检查**（见 C），然后把仓库设为公开，确认第 1 页上的两个链接在未登录的浏览器里能打开。
5. 由全队在截止前上传到课程的提交表单。

### B. 12/13（周日）23:59 前完成

| 文件 | 内容要点 | 怎么做 |
|---|---|---|
| `Readme.pdf` | 安装、依赖、本地运行；无密钥回放 | 由 `README.md` 导出；内容必须与干净检出测试时实际执行的命令一致 |
| `Slide.pdf` 或 `Slide.pptx` | 与 12/11 展示的是同一份 | 直接复制，不再修改 |
| `Video.mp4` | 不超过 5 分钟，纯系统演示，不含幻灯片 | 可在备用视频基础上重录更完整的一版 |
| `Documentation.pdf` | 九节，不超过 15 页 | 见下 |
| `Evaluation.pdf` | 五项必备内容 + Track 5 的四项证据 | 见下 |
| `Teams.pdf` | 每人的职责、贡献百分比、完成的具体任务、协作方式 | **必须如实**，由全队共同确认 |

**Documentation.pdf** 的九节与材料来源：1 团队信息；2 问题陈述；3 系统架构（`docs/architecture.mmd`、WALKTHROUGH）；4 工具表（SPEC §7 的表，六列原样）；5 技术栈与选择理由（DECISIONS）；6 功能与实现要点；7 挑战与局限（DEVLOG 里的问题与修复、失败分析）；8 参考（BUILD_GUIDE 末尾的依据清单，每条写明它对项目的贡献）；9 结论。先让 Claude Code 按节出英文草稿并标注每段的材料来源，你逐节核对后再导出。

**Evaluation.pdf** 的结构：测了什么、为什么选这些指标；评估集怎么建的、为什么没有偏向自己（留出任务的来源、冻结标签与提交时间）；对比基线的结果与分组明细；写、打分、改循环的逐轮分数图；GPTZero 修改前后的全文与分节分数，附截图或 API 输出；人类读者研究的设计、样本量与准确率；修改前后并排示例；至少 10 个逐个分析的失败案例；有更多时间会测什么；局限。报告里直接写明哪些数据来自开发集、哪些来自留出集。

导出 PDF 的方式由你定（文档工具导出，或让 Claude Code 用本机可用的工具从 Markdown 转换）。页数超限时删内容，不要缩小字号硬塞。

### C. 干净检出与密钥扫描（公开仓库前、提交前各做一次）

```powershell
# 1. 扫描工作区和完整历史里有没有密钥形态的字符串（脚本由 Claude Code 在本步骤编写）
uv run python scripts/check_secrets.py

# 2. 干净检出测试
git clone https://github.com/<你的账号>/papertrail.git "$env:TEMP\papertrail_final"
cd "$env:TEMP\papertrail_final"
uv sync --locked
uv run papertrail doctor
uv run pytest -q
uv run streamlit run app.py     # 无密钥：回放示例运行
```

`scripts/check_secrets.py` 要检查当前文件和 `git log -p --all` 的全部历史，匹配常见密钥形态（例如以 `sk-` 开头的长串、`*_API_KEY=` 后面跟着非空值）。**历史里只要出现过一次真实密钥，就必须立刻告诉我并联系老师更换密钥**，然后再处理历史；不要只删掉当前文件里的那一行就当没事。

### D. 打包

```
GroupNN.zip
├─ Readme.pdf
├─ Slide.pdf（或 Slide.pptx）
├─ Video.mp4
├─ Documentation.pdf
├─ Evaluation.pdf
└─ Teams.pdf
```

让 Claude Code 写一个 `scripts/check_submission.py`：检查压缩包名和六个文件名的拼写与大小写、Documentation 的页数、两个视频的时长（能读到的话）、仓库是否含 `uv.lock`。

## 给 Claude Code 的提示词

```
/step 16
```

分两次执行：12/9–10 做 A 和 C，12/12–13 做 B、C、D。每次在消息里说明这次做哪一部分。

## 验收

逐条对照 `docs/COURSE_FACTS.md` 第 2–6 节打勾，并且：

- [ ] `scripts/check_secrets.py` 无发现
- [ ] 干净检出能装、能跑测试、能回放
- [ ] `scripts/check_submission.py` 全部通过
- [ ] 第 1 页的两个链接在未登录的浏览器里能打开
- [ ] Teams.pdf 的内容每位成员都看过并同意

## 人工验收

把 Documentation.pdf 和 Evaluation.pdf 发给队友，请他们各用 20 分钟读完，然后回答两个问题："这个系统的一个请求是怎么走完的？""它最大的问题是什么？"答不上来的地方就是文档要改的地方。这同时就是队友为展示做的准备。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 文档草稿读起来全是套话 | 让模型凭空写 | 要求每一段都引用 DEVLOG、DECISIONS 或存档里的具体内容；没有材料支撑的句子删掉 |
| 报告里的数字和存档对不上 | 手工抄写 | 所有表格由 `eval report` 生成后直接引用，不手抄 |
| 文档超过 15 页 | 内容太多 | 把次要内容移到仓库的 `docs/` 并在文中给出路径 |
| 视频超时 | 等待时间长 | 用回放模式的加速，或剪掉等待；不要加幻灯片 |
| "demo 链接"不确定指什么 | 课程原文没定义 | 这是 COURSE_FACTS §9 的待确认问题；老师未答复前，最稳妥的是同时提供演示视频链接和仓库里的回放说明，如做了公网部署则必须设口令 |
| 干净检出失败 | 依赖了本机才有的文件或未提交的文件 | 修到通过为止，这是评分者实际会做的操作 |

## 要记录什么

DEVLOG：两次干净检出测试的输出；提交时间；每个交付文件的最终页数或时长。


---

<!-- 来源文件：docs/build/STEP_17_rehearsal.md -->

# 步骤 17：彩排与现场预案

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 2–3 小时（12/10 晚到 12/11 下午） | 约 0.5 美元（预留现场用） | 步骤 16 的 A 部分 |

> **第二部分（暂缓）：** 这一步等 MVP（步骤 00–12 与 09B）完成，并且你和小组商量好论文方向、评估题目和分工之后再启用。文中的日期是课程截止前的参考安排。对照现在是五组：B0、v0、G、O、H。

## 为什么要做这一步

展示只有 15 分钟，时间点是硬性的，而且课程明确说问答环节老师会现场出一个题目让系统跑。现场演示失败的常见原因都不是系统本身，而是网络、限流、没有预热、切换慌乱。这些都能靠彩排和预案消除。

课程规则对你有利的两点要用足：现场卡住约 60 秒就切备用视频，切换不扣分；慢任务可以上台前先跑好，现场展示结果。

还有一条硬性规定直接关系到"一个人做完、全队理解"的安排：**每位成员都必须在展示或问答中发言**。所以彩排的另一半任务是确认每位队友都能讲清楚自己那一段，并且能回答关于系统的基本问题。

## 时间分配（硬性）

| 环节 | 时长 | 内容 | 建议 |
|---|---|---|---|
| 开场 | 3 分钟 | 目标；跟着一个请求走一遍；架构图 | 两位成员分讲 |
| 现场演示 | 4 分钟 | 先用户旅程，再核心任务端到端，包含一个难例 | 一人操作、一人讲解 |
| 结果 | 2 分钟 | 对比基线的数字、失败、教训 | 一位成员 |
| 问答 | 5 分钟 | 含老师现场出题 | 全员；之前没发言的成员优先回答 |

## 做什么

### A. 演示脚本（4 分钟，写成逐秒的稿子放在 `docs/DEMO_SCRIPT.md`）

1. **0:00–0:30 用户旅程**：打开界面，点比特币示例，开始。说明输入是什么、会得到什么。
2. **0:30–1:30 上半场**：进度里指出"检索了什么、放宽了什么"；来源表；三个候选想法和查新结论；选一个。这一段用**上台前已跑到选想法处的运行**，或用预热过缓存的题目，保证节奏。
3. **1:30–2:30 证据**：打开已经写好的稿子，点一句带引用的话，展示证据原文；指出 Experiments 写的是计划而不是结果。
4. **2:30–3:30 下半场**：并排对比，指一处被接受的修改和一处**被守卫拒绝**的修改；分数逐轮曲线；GPTZero 前后对比。
5. **3:30–4:00 难例**：展示自带想法、查新发现已有近似工作的那次运行，系统如何提示并调整表述。

### B. 上台前的准备清单

- [ ] 笔记本接电源；关闭通知和无关程序；浏览器缩放调到后排能看清
- [ ] `uv run papertrail doctor --online` 全部正常；`uv run papertrail budget` 余额充足
- [ ] 演示题目已完整跑过一遍（缓存预热），并保留一份跑到"等待选想法"的运行
- [ ] 回放模式的示例运行能打开
- [ ] 备用视频在本机桌面，播放器已打开过一次
- [ ] 手机热点已测试，作为备用网络
- [ ] 界面、幻灯片、视频三个窗口的切换练过

### C. 故障阶梯（事先约定，现场不讨论）

1. 实时运行变慢 → 讲解的人继续讲已显示的内容，最多等 20 秒；
2. 仍无进展 → 切到预先跑好的同题目运行，从存档显示结果；
3. 界面本身出问题 → 切回放模式；
4. 累计卡住约 60 秒 → 切备用视频，由讲解的人配合视频讲完。

### D. 应对老师现场出题

老师的题目可能和比特币无关。准备方式：

- 请队友提前出 3 个你没见过的题目（至少 2 个不是金融领域），在彩排时用 quick 模式现场跑，记录耗时和出现的问题；
- 现场操作约定：用 quick 模式；开始后立刻口头说明各阶段在做什么；等待期间由队友回答其他问题；
- 事先想好系统做不到时怎么说，例如："这个题目在 Semantic Scholar 上检索到的相关论文只有两篇，系统已经放宽了会议限制并在日志里标明，所以这份稿子的 Related Work 会比较薄。"如实说明限制比硬撑要好；
- 如果题目完全超出范围（例如不是研究论文），说明系统的适用范围，并展示它如何给出可理解的报错。

### E. 问答准备（把答案写进 `docs/QA_PREP.md`，每位成员都要能答前五个）

1. 哪里是 agent，哪里是固定流程，为什么这样分？
2. 怎么保证引用不是编的？自动审计本身会不会错？
3. 怎么保证分数下降不是靠把文字改差？
4. GPTZero 的结果是什么？为什么是这个结果？
5. 最大的失败是什么？如果再有两周会做什么？
6. 总共花了多少钱？一篇论文多少钱？两条流程各多少？
7. 评估集是怎么来的，怎么保证没有在上面调参？
8. 为什么循环里不用 GPTZero 当打分器？
9. 人类读者研究的样本量这么小，能说明什么、不能说明什么？
10. 这个工具会不会被用来掩盖 AI 写作？（答：导出稿带 AI 使用说明；课程任务要求测量检测分数；系统的定位是改善可读性并保留事实，而不是隐瞒作者身份。）

### F. 全队彩排（至少完整走两遍，计时）

- 第一遍：按脚本走，记下每段实际用时和卡壳处；
- 第二遍：故意在演示中途"断网"，练一次故障阶梯；再让一位队友扮演老师现场出题；
- 确认每位成员的发言段落，以及谁回答哪类问题。

## 给 Claude Code 的提示词

```
/step 17
```

让它做的事：根据存档和报告起草 `docs/DEMO_SCRIPT.md` 与 `docs/QA_PREP.md`；跑队友给的 3 个新题目并整理出现的问题。**彩排本身和所有人的发言安排由你和队友完成。**

## 验收

- [ ] 两次计时彩排都在各环节时限内
- [ ] 故障阶梯四级都实际切换过一次
- [ ] 3 个陌生题目都跑过，问题已记录
- [ ] 每位成员都能独立回答问答清单的前五个问题
- [ ] 上台前清单全部打勾

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| 现场 Wi-Fi 很慢 | 多队同时使用 | 提前连手机热点；演示主体依赖预跑和缓存 |
| 现场出题跑到一半被限流 | Semantic Scholar 无密钥 | 口头说明并展示系统自动切到 arXiv 的日志；这本身展示了容错 |
| 讲超时 | 内容太多 | 删内容，不要加快语速；结果页只留一张表一张图 |
| 队友被问到答不上来 | 对系统不熟 | 回到 `docs/WALKTHROUGH.md` 和 `docs/QA_PREP.md`；彩排时多轮提问 |
| 演示时发现新 bug | 总会有 | 不要在现场修；记下来，展示后处理 |

## 要记录什么

DEVLOG：两次彩排的用时表与发现的问题；3 个陌生题目的结果；现场实际发生的情况（展示结束当晚补记，它是 Documentation 第 7 节和"教训"的素材）。


---

<!-- 来源文件：docs/SPEC.md -->

# PaperTrail 技术规范（SPEC v1.1，2026-12-03 晚，MVP 版）

> 这是"做成什么样"的唯一权威。`docs/build/STEP_xx` 讲"按什么顺序做"，`CLAUDE.md` 讲"干活的规矩"。
> 三者冲突时：课程原文（`docs/COURSE_FACTS.md`）> 本文件 > 步骤文件。要改本文件，先在 `docs/DECISIONS.md` 记一条。
> 用词：**必须** = 不满足就不算完成；**应该** = 默认要做，不做要在 DECISIONS 里说明；**可以** = 可选。

## 0. 这份规范里哪些是事实、哪些是设计

| 类型 | 例子 | 怎么对待 |
|---|---|---|
| 已核实事实 | 课程要求、模型价格、arXiv 接口参数（见 COURSE_FACTS、本文件 §7 的"来源"列） | 直接用 |
| 设计决定 | 架构、数据契约、循环规则、阈值初值 | 可以改，但要记 DECISIONS |
| 待构建时验证 | LangChain/LangGraph 具体 API、GPTZero 返回字段、S2 的 `tldr` 字段、模型是否支持 `temperature` | **不要相信本文件的写法，以本机安装的版本和真实返回为准**；课程代码 `Session2_Tutorial` 是这些库的用法参考 |

## 1. 产品定义

- **用户**：要写机器学习/数据科学方向论文初稿的研究生。
- **输入**：一份 brief（研究领域；可选的已有想法、目标会议/期刊、年份下限、约束）。
- **输出**：一份 1,500–2,200 词的英文论文初稿（Markdown），含 Abstract、Introduction、Related Work、Methodology、Experiments、Conclusion 六节；引用全部来自真实检索到的论文；附修改前后各版本、每轮打分、证据链、成本记录。
- **两个半场**（对应 Track 5）：
  - 上半场——想法必须真实：检索真实文献 → 抽取可核对的证据 → 生成并查新想法 → 写出有依据的初稿 v0。
  - 下半场——读起来不像 LLM：写 → 打分 → 改的循环，分数逐轮改善，且不能靠把文字改差来降分。
- **明确不做**：不跑论文里的实验（Experiments 一节写成"计划做的实验"，不出现自己方法的结果数字）；不自动化操作 gptzero.me 网页；不保证"GPTZero 判为人类"。
- **AI 使用说明**：导出稿末尾的 AI 使用说明是配置项 `PAPERTRAIL_AI_STATEMENT`，MVP 阶段默认关闭（D-015）。

## 2. 架构总览

```
brief ─► intake ─► scout ─► read ─► ideate ─► pick_idea ─► plan ─► draft ─► verify ─► [v0]
                    (agent)                     (人来选)                              │
                                                                                      ▼
                         finalize ◄── style_loop:  score ─► select ─► revise ─► guard ─► accept?
                            │                         ▲                                    │
                            ▼                         └────────────── 下一轮 ◄──────────────┘
                 final.md + report.json
```

- **固定流程用 LangGraph `StateGraph`**（课程笔记原则："必须发生的事用图的边"）。节点是普通函数 `(state) -> dict`，单元测试直接调函数，不经过图。
- **上半场的 `scout` 是工具调用型 agent**（LangChain `create_agent`）：查什么词、查几次、何时停，事先定不死，适合让模型决定。它有步数上限、工具调用预算和确定性的兜底（脚本式检索）。
- **下半场保留两条流程，运行时用 `--strategy` 二选一**：策略 O 是图里的固定循环（打分 → 定向修改 → 守卫 → 审计）；策略 H 是另一个工具调用型 agent（humanizer 重写 agent），可以从本次运行的证据里取有出处的细节。两者产出同样格式的版本和报告，之后都进入 `finalize`。
- **人在环**：`pick_idea` 节点用 `interrupt()` 暂停，等人选想法；`--auto` 时按规则自动选。`interrupt()` 所在节点在恢复时会从头重跑，所以**生成想法（花钱）和等人选择必须是两个节点**。
- **两套"记忆"分工**：LangGraph checkpointer（`InMemorySaver`）只负责一次会话内的暂停/恢复；`runs/<run_id>/` 下的人类可读存档负责审计、回放、跨进程续跑、评估取数。
- **应急**：如果 LangGraph 接线在步骤 11 卡住超过约 45 分钟，写一个顺序执行节点的 30 行 runner 顶上，并在 DECISIONS 记录。平时只维护图这一条路径。

## 3. 目录结构（目标形态，可在不改变职责的前提下合并小文件）

```
papertrail/
├─ CLAUDE.md  README.md  pyproject.toml  uv.lock  .python-version  .env.example  .gitignore
├─ app.py                      # Streamlit 入口：uv run streamlit run app.py
├─ src/papertrail/
│  ├─ config.py                # 所有常量：模型名、价格、上限、路径（模型名只出现在这里）
│  ├─ schemas.py               # 数据契约（§4）
│  ├─ text.py                  # 由 reference/text_utils.py 移植
│  ├─ store.py                 # 运行存档读写（§5）
│  ├─ llm.py                   # LLM 网关：结构化调用、缓存、账本、预算、重试、Fake（§6）
│  ├─ tools/                   # scholar.py arxiv.py citations.py style_lint.py quality.py detector.py ask_user.py
│  ├─ agents/scout.py          # agent 版 + 脚本版 scout
│  ├─ nodes/                   # intake scout read ideate pick_idea plan draft verify style_loop finalize
│  ├─ graph.py                 # StateGraph 接线
│  ├─ prompts/                 # 每个提示词一个 .md 文件，文件头含 id 与 version
│  ├─ export.py                # Markdown 导出、参考文献表
│  ├─ evalkit/                 # 基线、对照臂、指标、人类研究、报告
│  ├─ ui/                      # Streamlit 页面与组件
│  └─ cli.py                   # 命令行入口（§11）
├─ tests/                      # 默认不联网、不需要任何密钥
├─ eval/                       # 评估数据与结果：tasks/ human_refs/ calibration/ study/ results/ gptzero/ failures.jsonl
├─ examples/runs/              # 提交进仓库的示例运行（供无密钥回放）
├─ runs/ cache/ ledger/        # 运行产物，全部 .gitignore
└─ docs/
```

## 4. 数据契约（`schemas.py`，Pydantic v2）

通用规则（**必须**）：

1. 未知就是 `None`，不许用 `0`、`""`、`"N/A"` 冒充。
2. ID、哈希、时间戳、成本一律由代码生成；**给 LLM 的输出 schema 是另一套更小的模型**（不含这些字段），由代码转换成下面的存档模型。
3. 时间用带时区的 UTC；JSON 写盘 `ensure_ascii=False`、`encoding="utf-8"`。
4. 版本对象不可变：修改产生新版本，旧版本永不覆盖。

```python
SectionName = Literal["abstract","introduction","related_work","methodology","experiments","conclusion"]

class Brief:            task_id: str|None; area: str; given_idea: str|None; target_venue: str|None
                        year_from: int|None = 2018; constraints: list[str] = []; user_results: str|None; notes: str|None
class Source:           key: str                      # "S01" 起，代码按入选顺序编号
                        source_db: Literal["semantic_scholar","arxiv","upload"]; external_id: str
                        doi: str|None; arxiv_id: str|None; title: str; authors: list[str]; year: int|None; venue: str|None
                        url: str; pdf_url: str|None; abstract: str|None; tldr: str|None; citation_count: int|None
                        read_level: Literal["metadata","abstract","fulltext"]; access_mode: Literal["live","cache","upload"]
                        retrieved_at: datetime; selected_reason: str|None
class Evidence:         id: str                       # "E03-2" = S03 的第 2 条
                        source_key: str; kind: Literal["finding","method","dataset","limitation","definition","background"]
                        quote: str                    # 必须是我们手里原文的逐字子串
                        paraphrase: str; location: Literal["abstract","tldr","fulltext"]; verbatim_ok: bool  # 由代码判定
class NoveltyCheck:     queries: list[str]; closest_prior: list[str]   # Source.key
                        status: Literal["no_close_match_found","related_work_exists","likely_already_done"]; rationale: str
class Idea:             id: str; title: str; one_line: str; gap: str; gap_evidence_ids: list[str]
                        method_sketch: str; planned_evaluation: str; risks: list[str]
                        novelty: NoveltyCheck|None; origin: Literal["generated","user_given","user_refined"]
class Claim:            id: str; section: SectionName; text: str
                        kind: Literal["literature_fact","proposal","hypothesis","planned_experiment",
                                      "observed_external_result","observed_system_result"]
                        evidence_ids: list[str] = []
                        support_status: Literal["supported","partial","unsupported","contradicted","unverified","not_applicable"]
class SectionPlan:      goal: str; claims: list[Claim]; word_budget: tuple[int,int]
class PaperPlan:        title: str; terminology: dict[str,str]; protected_terms: list[str]; sections: dict[SectionName, SectionPlan]
class Block:            id: str; text: str            # 一个段落，id 如 "introduction-p2"
class Section:          name: SectionName; blocks: list[Block]
class BlockDecision:    target: str                   # block id 或 "section:<name>"
                        accepted: bool; reasons: list[str]; guard: dict|None; style_before: float; style_after: float|None
class DraftVersion:     version_id: str; parent_id: str|None; round: int
                        strategy: Literal["draft","repair","G","H","O","S3","S4","human_edit"]
                        sections: list[Section]; text_sha256: str; accepted: bool
                        block_decisions: list[BlockDecision]; created_at: datetime
class ScoreRecord:      unit_id: str                  # "<run_id>/<version_id>/<scope>"，scope = "full" 或节名
                        detector: Literal["gptzero","style_lint","llm_judge","mock"]; text_sha256: str; words: int
                        values: dict; source_mode: Literal["api","manual","mock"]
                        raw_path: str|None; screenshot_path: str|None; detector_version: str|None; scanned_at: datetime
class AuditRecord:      auditor: Literal["support","revision"]; target: str; verdict: str; issues: list[str]; model: str; prompt_id: str
class CallRecord:       ts; run_id; node; role; model; prompt_id; input_tokens; cached_input_tokens; output_tokens
                        reasoning_tokens: int|None; cost_usd: float; latency_s: float; cache_hit: bool; status: str; error: str|None
class Event:            ts; run_id; node; type: Literal["start","progress","end","error","interrupt"]; message: str; data: dict
class RunManifest:      run_id; created_at; brief; mode; git_commit: str|None; package_versions: dict; config_snapshot: dict
                        models: dict; status; stage_status: dict[str,str]; cost_usd: float; duration_s: float|None
```

任务文件（`eval/tasks/**/*.yaml`）是 `Brief` 的超集，另有 `task_id`、`split`（`dev` 或 `heldout`）、`category{brief_type, domain}`、可选的 `author` 与 `written_on`；加载器把它拆成 `Brief` 和任务元数据。

校验规则（**必须**写成 Pydantic validator 并有测试）：

- `Claim.kind in {"literature_fact","observed_external_result"}` ⇒ `evidence_ids` 非空。
- `Claim.kind == "observed_system_result"` 只有在 `Brief.user_results` 非空时才允许出现；否则任何"我们的方法取得了某结果"都是伪造。
- `Evidence.verbatim_ok == False` 的证据不得被任何 Claim 引用。
- `ScoreRecord.detector == "mock"` 的记录不得进入任何报告或图表。
- 正文里的引用标记格式固定为 `[@S01]` 或 `[@S01; @S04]`，放在句末标点之前。

## 5. 运行存档 `runs/<run_id>/`

`run_id = YYYYMMDD-HHMMSS-<slug>-<4位hex>`。每个节点结束时原子写入（先写临时文件再替换）自己的产物，并在 `manifest.stage_status` 标记完成；节点开始时若发现自己的产物已存在且输入哈希一致，直接复用（这就是跨进程续跑）。

```
manifest.json  events.jsonl  calls.jsonl  brief.json
search_log.json  sources.json  evidence.json  ideas.json  idea.json  plan.json
versions/v0.json v0.md v1.json v1.md ...      # 被拒绝的版本也保留，accepted=false
audit/support_v0.json  audit/revision_r1.json ...
scores/style_v0.json ...  scores/gptzero/<unit>.json  scores/gptzero/raw/<unit>.json
scans/plan.json  scans/units/<unit_id>.txt
loop_report.json  final.md  final_numbered.md  references.json  report.json
```

## 6. LLM 网关（`llm.py`）

所有模型调用**必须**经过网关，节点里不许直接 new 模型对象。

| 角色 | 默认模型 | 用途 |
|---|---|---|
| `writer` | `openai:gpt-5.4-mini` | 写想法、提纲、章节、策略 O 与 G 的修改 |
| `agent` | `openai:gpt-5.4-mini` | scout agent、策略 H 的重写 agent |
| `judge` | `openai:gpt-5.4-nano` | 证据抽取、查新判断、支持度审计、修改审计 |

**模型由使用者选择（D-017）。** 三个角色各读一个环境变量：`PAPERTRAIL_WRITER_MODEL`、`PAPERTRAIL_AGENT_MODEL`、`PAPERTRAIL_JUDGE_MODEL`，值的格式是 `提供方:模型名`，上表是缺省值。实现上用 LangChain 的 `init_chat_model` 创建模型对象（以安装版本的文档为准），并为所选提供方 `uv add` 对应的集成包。价格放在 `config/prices.yaml`：每个模型三项（输入、缓存输入、输出，美元每百万 token）加核对日期。所选模型没有价格条目时，`doctor` 报 FAIL 并说明怎么补，因为没有价格就无法执行预算上限。

- 接口：`call_structured(role, prompt_id, variables, schema, *, cache=True, nonce=None) -> (parsed, CallRecord)`；`call_text(...)` 同理。用 `ChatOpenAI(...).with_structured_output(schema, include_raw=True)`，从原始消息的 `usage_metadata` 取用量。
- **能力探测**（`doctor --probe-llm`，花费应小于 $0.01）：两个模型是否可用、是否接受 `temperature`、是否接受 `reasoning` 参数、用量里是否有缓存命中数和推理 token 数。结果写 `capabilities.json`（不进 Git），网关据此组参数；文件不存在时用保守默认（不传 `temperature`，不传推理参数）并提示先运行探测。`nano` 不可用时 `judge` 回退到 `mini` 并记 DECISIONS。
- **磁盘缓存**：键 = sha256(模型, 参数, prompt_id+版本, 变量的规范 JSON, schema 哈希, nonce)。缓存命中不花钱、不计入预算，但在账本里记 `cache_hit=true`。想要"重新生成"时传新的 `nonce`。
- **可复现的含义**：推理模型不保证同输入同输出。本项目的可复现 = 缓存 + 存档；报告里的数字一律来自存档的运行，不承诺重跑得到相同文字。
- **账本与预算**：每次调用追加一行到 `runs/<id>/calls.jsonl` 和全局 `ledger/calls.jsonl`（写入要加锁，节点内会并发调用）。价格表在 `config.py`，带核对日期。单次运行和累计都有上限，超过抛 `BudgetExceeded`，流水线保存状态后优雅停止。累计花费到上限的 50%/75%/90% 时打印警告。
- **重试**：SDK 自带重试关掉（`max_retries=0`），自己做：限流/5xx/超时最多 3 次指数退避；schema 校验失败带着错误信息重问 1 次；仍失败则抛出，**不许返回编造的默认值**。
- **提示词缓存友好**：同一批调用共享的大段内容（证据包、提纲）放在消息前部，变化的部分放后面，以便命中 OpenAI 的输入缓存价。
- **FakeLLM**：按 `prompt_id` 返回预置结构化输出；全部单元测试用它。

价格表初值（OpenAI 官方定价页，2026-12-03 核对，每百万 token，美元）：`gpt-5.4-mini` 输入 0.75 / 缓存输入 0.075 / 输出 4.50；`gpt-5.4-nano` 输入 0.20 / 缓存输入 0.02 / 输出 1.25。推理 token 按输出计费。

## 7. 工具规范（Documentation.pdf 的工具表从这里生成）

| 工具 | 输入 | 输出 | 用途 | 不做什么 | 失败模式与处理 |
|---|---|---|---|---|---|
| `search_papers` | query, year_from, venue, limit≤20 | 论文列表（id、标题、年份、venue、引用数、摘要前 200 字符） | 在 Semantic Scholar 按相关性检索 | 不下载全文；不判断论文质量；不保证 venue 名称能匹配 | 429 → 退避重试 4 次；仍失败 → 返回明确错误文本，agent 改用 `search_arxiv`；无摘要 → `read_level="metadata"` |
| `search_arxiv` | query, category, date_from, limit≤20 | 同上（arXiv id） | 在 arXiv 检索预印本 | 没有"会议"概念，只能按分类/日期筛 | 请求间隔不足 → 自动等到 3 秒；XML 解析失败 → 报错并记失败案例 |
| `get_paper` | paper_id（S2 id / `ARXIV:` / `DOI:`） | 单篇完整元数据与摘要 | 补全摘要、核对元数据 | 不返回正文 | 404 → 返回"not found"，该来源不得入选 |
| `verify_citations` | 草稿文本、sources、evidence | 每个引用标记与每句带引用句子的检查结果 | 确定性检查：引用键存在、数字能在被引证据里找到、禁用的结果性表述 | 不判断语义支持（那是支持度审计的事） | 发现问题 → 交给修复环节；修复一次仍不过 → 删句并记录 |
| `lint_style` | 一节或一段文本、阈值配置 | `StyleReport`（逐句发现 + 每千词密度） | 循环里的"打分器"，定位六类症状 | **不是 AI 检测器**，不输出"AI 概率" | 分句出错会导致误报 → 用 golden 用例回归 |
| `check_quality` | 修改前后文本、节名、受保护术语、可读性带 | `GuardReport`（硬失败 / 软标记 / 指标）；传入来源原文时为增量模式（策略 H 用） | 防止靠改差文字降分；保护数字、引用、术语、计划/结果状态 | 不判断语义是否保持（软标记交给修改审计） | 硬失败 → 该块回滚 |
| `search_evidence`、`list_evidence` | 关键词，或来源键 | 本次运行已核对过引句的证据条目（编号、来源键、引句、转述） | 策略 H 的重写 agent 查找可以引用的具体细节 | 不联网；不返回未经核对的内容 | 没有匹配 → 返回空并说明，agent 不得因此编造 |
| `get_source_text` | 来源键 | 该来源我们手里的原文（目前是摘要） | 让重写 agent 核对细节的原话 | 不下载全文 | 来源没有摘要 → 返回说明文本 |
| `score_ai_likelihood` | 文本、unit_id、模式（api/manual） | `ScoreRecord` | GPTZero 打分（检查点用，不进每轮循环） | 不操作 gptzero.me 网页；不在文本变化后沿用旧分数 | 无密钥 → 生成待扫描单元供人工扫描后导入；字段解析失败 → 保留原始 JSON 并报错 |
| `ask_user` | 问题与选项 | 用户的选择 | 让人选想法（`interrupt`） | 不替用户做决定（除非 `--auto`） | 用户不在 → `--auto` 规则 |

接口事实与来源：

- **Semantic Scholar**（来源：其 OpenAPI 规范的一份公开副本，2026-12-03 阅读；**构建时必须用真实请求再确认**）：`GET https://api.semanticscholar.org/graph/v1/paper/search`；`query` 为纯文本，不支持特殊语法，**连字符词会导致无结果，要换成空格**；`fields` 逗号分隔；`year` 形如 `2019-2023`、`2019-`；`venue` 逗号分隔，接受名称或 ISO4 缩写；`openAccessPdf` 是无值开关；`minCitationCount`；`limit` 默认和上限都是 100；相关性检索最多返回 1,000 条；返回 `total / offset / next / data`。`GET /paper/{paper_id}` 支持 `CorpusId:`、`DOI:`、`ARXIV:`、`ACL:`、`URL:` 等前缀。`POST /paper/batch` 一次最多 500 个 id。密钥放请求头 `x-api-key`（有密钥时入门限速为每秒 1 次；无密钥走共享池，可能被限流）。`tldr` 字段是否可在检索接口请求**未核实**。
- **arXiv**（来源：官方 API 手册，2026-12-03 阅读）：`https://export.arxiv.org/api/query`；参数 `search_query, id_list, start, max_results, sortBy(relevance|lastUpdatedDate|submittedDate), sortOrder`；字段前缀 `ti au abs co jr cat rn all`；布尔 `AND OR ANDNOT`；日期 `submittedDate:[YYYYMMDDTTTT+TO+YYYYMMDDTTTT]`；返回 Atom XML；连续请求之间等 3 秒；同一查询一天内不必重复请求（要缓存）。
- 两个客户端都**必须**：磁盘缓存（按 URL+参数）、限速、带 `User-Agent`、把真实返回裁剪后存成 `tests/fixtures/` 供离线测试。

## 8. 节点规范

| 节点 | 做什么 | 关键规则 |
|---|---|---|
| `intake` | 校验 brief，建运行目录与 manifest | brief 不合法直接报错，不猜 |
| `scout` | 选出 6–12 篇（quick 模式 ≤5）来源，写 `sources.json` 与 `search_log.json` | 只能选工具结果里出现过的 id；先带 venue 检索，结果少于 5 篇再放宽并**如实记录**；组合要求：至少 1 篇综述或评测类、至少 3 篇方法类、尽量含近 3 年；agent 超步数/超预算 → 脚本版兜底 |
| `read` | 每篇来源抽 2–5 条证据 | 引文必须是逐字子串（规范化空白后比较），不合格的丢弃并计数；没有摘要的来源不产生证据 |
| `ideate` | 给 3 个候选想法并逐个查新 | 每个想法必须写明：针对的空白（带证据 id）、方法草图、计划的评估、风险；查新 = 1–2 个定向检索 + judge 对比最接近的已有工作；查新时新发现的近邻论文并入 sources 并补抽证据；brief 带 `given_idea` 时改为"打磨该想法 + 查新" |
| `pick_idea` | 等人选择 | 只做 `interrupt` 和记录；`--auto`：排除 `likely_already_done`，其余取 judge 评分最高者 |
| `plan` | 产出 `PaperPlan`：统一术语、受保护术语、每节目标、每节的 Claim 列表与字数预算 | 每条 `literature_fact` 绑定证据 id；Experiments 的 Claim 只能是 `planned_experiment`/`hypothesis` |
| `draft` | 按提纲逐节写（可并发，≤3 路），摘要最后写 | 写作提示词是**中性的学术写作提示词，不含"去 AI 味"规则**（风格在循环里处理并被测量）；只能引用提纲给定的证据对应的来源 |
| `verify` | `verify_citations` 确定性检查 + 支持度审计（judge）→ 最多修复 1 轮 → 冻结 v0 | 修复后仍不被支持的句子**删除并记录**，不许改成无引用的断言；v0 一旦冻结不可变 |
| `style_loop` | §9 | |
| `finalize` | 取最后一个被接受的版本，按引用顺序编号，生成参考文献表、`final.md`、`report.json` | 参考文献条目由代码从 `Source` 元数据生成，LLM 不参与；按配置决定是否附 AI 使用说明（默认不附） |

字数预算（可配置）：Abstract 150–200；Introduction 350–450；Related Work 350–450；Methodology 350–450；Experiments 300–400；Conclusion 120–180。

## 9. 风格循环（写 → 打分 → 改）

**打分器**：`lint_style`（`reference/style_lint.py` 的移植版）。全文分数 `D = 1000 × Σ权重 / Σ词数`，越低越好。六类症状各有分项。阈值和权重在步骤 8 用人类参考段落校准后存 `eval/calibration/style_thresholds.json`。

**一轮的算法**（策略 O = 定向修改）：

1. 对当前已接受版本逐节打分，得 `D_k`。若 `D_k ≤ target_density`（校准得到）→ 停，原因 `target_reached`。
2. 选工作项：有句级发现的段落 → 段落工作项；有节级发现（对称性、连接词密度）的节 → 节工作项（包含其段落）。
3. 每个工作项一次 `writer` 调用：给原文、发现列表（规则、命中文本、修改提示）、受保护元素（数字、引用键、术语）、"只改被点名的地方、其余逐字保留"的要求。
4. 守卫：`check_quality` 硬失败 → 拒绝；候选的本地加权分没有低于原文 → 拒绝（`no_gain`）；其余全部交给**修改审计**（`judge`，每轮一次批量调用）逐项判断语义是否保持、引用是否仍挂在原来的论断上、语法是否变差，不通过 → 拒绝。
5. 用通过的候选拼出新版本；一个都没通过 → 停，原因 `no_accepted_changes`。
6. 重新打分得 `D_{k+1}`。若 `D_{k+1} ≤ D_k × (1 − min_gain)`（默认 `min_gain = 0.03`）→ 接受并进入下一轮；否则该版本标记为未接受，停，原因 `plateau`。
7. 到 `max_rounds`（主流程默认 2，实验可到 5）→ 停，原因 `max_rounds`。

每轮写入 `loop_report.json`：`D`、分项、工作项数、通过/拒绝数及原因、成本、耗时。**被拒绝的候选和版本都存档**（它们是评估报告里失败案例的来源）。

**策略阶梯**（同一份 v0 出发，便于对比）：

| 代号 | 做法 | 优先级 |
|---|---|---|
| S0 | 不改（v0 本身） | P0 |
| G | 通用提示词"改得更像人写的"，整节重写，无定位信息 | P1（评估对照臂，课程原话里"提示写得像人"的那种做法） |
| H | humanizer 重写 agent：每节一个工具调用型 agent，系统提示词是我们的包装说明加上开源 humanizer 技能的原文；它可以从本次运行的证据里取有出处的细节；提交后走增量守卫、支持度审计、修改审计。详见下面的"策略 H" | P0（下半场的第二条流程） |
| O | 上面的定向修改循环 | P0（下半场的第一条流程） |
| S3 | 检测器反馈：只改 GPTZero 标出的句子 | P2 |
| S4 | 范例引导：给 2 段人类参考段落作风格范例，并检查与范例无 6 词以上重合 | P2 |
| human_edit | 界面里人工改某一段，走同一套守卫 | P1 |

G 臂同样要过守卫并记录被拒情况（"通用改写弄丢了数字"本身就是要报告的发现）。

### 策略 H：humanizer 重写 agent

1. **粒度**：除 Abstract 外每节一个 agent 会话，并发不超过 3。Abstract 不允许新增事实，用策略 O 的段落修改或保持原文。
2. **提示词**：系统提示词 = 包装说明（`docs/PROMPTS_V1.md` 13b）+ 上游 `SKILL.md` 原文（固定提交、不改动、保留许可）。
3. **工具**：`lint_style`、`search_evidence`、`list_evidence`、`get_source_text`、`check_draft`（即增量模式的 `check_quality`）、`submit_section`。每节工具调用上限 10 次。
4. **提交后由代码执行的检查**，顺序固定：增量守卫 `check_quality(..., source_texts=…, length_ratio=(0.75, 1.5))` → 对新增的带引用句子做支持度审计 → 修改审计（原有论断不得改变或消失；没有引用的新事实性句子不通过）。任一步不过：先删掉出问题的新增句子重试一次，仍不过则整节回滚。
5. **"有出处"的定义**，四条都满足才算：句子带引用标记；引用键属于本次运行；句中新出现的数字能在被引来源的原文里找到；支持度审计判为支持或部分支持。前三条由代码检查，第四条由独立审计检查，模型自称"确知为真"不作数。
6. **轮数与记录**：默认 1 轮，最多 2 轮；每轮结束给全文打分；`loop_report.json` 与策略 O 同格式，另存 agent 轨迹（每次工具调用及其返回的分数）和新增句子清单。
7. **失败处理**：超步数、超预算、未提交 → 该节保持原文并记失败案例。
8. **与"同一内容修改前后并排"的关系**：H 会新增内容，并排展示时新增句子要单独标出；严格意义上"同一内容、两种写法"的例子从策略 O 的结果里取。

## 10. GPTZero

- **只在检查点打分**：v0 与最终版；每个版本的扫描单元 = 全文 1 个 + 六节各 1 个 = 7 个，一篇论文前后共 14 个。循环内默认不调用。
- **分数与文本绑定**：`ScoreRecord.text_sha256` 必须等于被扫描文本的哈希；文本一变，旧分数自动失效，不许沿用。
- **三种模式**：`api`（有密钥：`POST https://api.gptzero.me/v2/predict/text`，请求头 `x-api-key`，请求体含 `document`；原始 JSON 全量保存）；`manual`（无密钥：`scan export` 导出每个单元的 txt → 人把文本粘到 GPTZero 网页 → `scan import` 录入数值并登记截图路径）；`mock`（仅测试）。
- **预先约定的主指标**：全文的 `class_probabilities.ai`；同时报告 `human`、`mixed`、`predicted_class`。各节分数旁边标词数（官方 FAQ：文本越长越准，短节的分数不稳）。
- **返回字段以首次真实返回为准**：已从官方文档确认的字段有 `documents[].predicted_class`、`class_probabilities{human,ai,mixed}`、`confidence_category`、`document_classification`、`highlight_sentence_for_ai`、`version`；其余一律先存原始 JSON 再决定怎么解析，解析不了要报错而不是填默认值。
- **扫描预算分级**：`scan plan` 先打印单元数和总词数。额度够 → 全部留出集论文 14 单元；额度紧 → 演示论文 14 单元 + 其余论文只扫 v0 与最终版全文；另留 3–5 段人类参考文本做校准扫描（检验检测器在同题材人类文本上的误报）。
- **合规**：GPTZero 服务条款禁止用脚本/机器人访问网站、禁止自动化或虚假注册账号。人工扫描只能真人手动操作真实账号。

## 11. 命令行（`uv run papertrail ...`）

```
doctor [--online] [--probe-llm]          环境、依赖版本、密钥是否存在（不打印值）、联网、模型能力
budget                                   已花费、剩余、按节点分布
search "<query>" --source s2|arxiv       工具自测
scout --brief <file> --scout agent|scripted              只跑检索与证据抽取
ideate --run-id <id> [--auto]                            在已有检索结果的运行上生成想法、查新、选择
draft --run-id <id>                                      在已选定想法的运行上写到 v0
run --brief <file> --mode quick|full [--strategy O|H] [--auto] [--run-id <id>] [--max-rounds N]    完整流水线
resume --run-id <id>
lint --file <path.md>
calibrate-style                          用人类参考段落和开发集 v0 校准风格规则
revise --run-id <id> --strategy G|H|O|S3|S4 --rounds N     从该运行的 v0 另起一条修改链（实验用）
scan plan|export|import|api|report --run-id <id> [--versions v0,final] [--tier full|lite]
baseline --brief <file>                  B0：同一模型、只给 brief、一次调用
eval run --split dev|heldout [--only <task_id>]
eval audit-sample | eval audit-import | eval report --split dev|heldout
study build [--dry-run] | study score
failures add                             往 eval/failures.jsonl 追加一条
demo-run-dir                             （可选）用假数据生成一个演示用运行目录
```

退出码非 0 表示失败；任何失败都要打印"哪一步、为什么、怎么续跑"。

## 12. 界面（Streamlit，英文界面）

| 页面 | 必须有 |
|---|---|
| Research | brief 表单（含示例一键填入）；实时进度（每个节点开始/结束、检索了什么词、放宽了什么条件）；来源表；候选想法卡片与查新结论；选想法 |
| Draft & Revise | 六节正文；点击任一带引用的句子看到它依据的证据原文与来源链接；版本切换；修改前后并排对比（标出被接受/被拒绝的改动及原因）；每轮分数折线与六类症状分项；人工编辑一段并过守卫；选择下半场流程（O 或 H）；策略 H 的新增句子高亮并显示出处，可展开 agent 的工具调用轨迹 |
| Evaluation | GPTZero 前后对比（全文 + 各节，标词数与来源模式）；待扫描单元与手动录入表单；基线对比表 |
| Runs & Export | 历史运行列表；导出 Markdown；成本与耗时；**回放模式**（无密钥也能逐步重放一份已存档运行） |

硬要求：长任务期间页面不能像卡死；刷新页面后能凭 `run_id` 恢复显示；所有错误给出人能看懂的原因和下一步；如果部署到公网，必须有访问口令。

## 13. 配置与环境变量

`.env`（不进 Git）：`OPENAI_API_KEY`（必需）、`S2_API_KEY`（可选）、`GPTZERO_API_KEY`（可选）、`PAPERTRAIL_RUN_BUDGET_USD`（默认 0.60）、`PAPERTRAIL_TOTAL_BUDGET_USD`（默认 10.00）、`PAPERTRAIL_CONTACT`（可选，用于 User-Agent）、`APP_PASSCODE`（可选）。

模型与流程相关的变量：`PAPERTRAIL_WRITER_MODEL`、`PAPERTRAIL_AGENT_MODEL`、`PAPERTRAIL_JUDGE_MODEL`（格式 `提供方:模型名`）；所选提供方自己的密钥变量（例如 `OPENAI_API_KEY` 或 `ANTHROPIC_API_KEY`）；`PAPERTRAIL_STYLE_STRATEGY`（`O` 或 `H`，默认 `O`）；`PAPERTRAIL_AI_STATEMENT`（`0` 或 `1`，默认 `0`）。MVP 阶段用的是开发者个人的 API 密钥与余额，两个预算上限的数值由开发者自己设定。

模式参数：

| | quick | full |
|---|---|---|
| 来源数上限 | 5 | 12 |
| 阅读层级 | 摘要 | 摘要（全文为 P2） |
| 修改轮数上限 | 1 | 2 |
| 目标耗时 / 成本 | ≤4 分钟 / ≤$0.35 | ≤10 分钟 / ≤$0.60 |

耗时和成本是**目标**，要在步骤 11 实测并把实测值写进 DEVLOG；达不到就调整参数或如实修改目标。

## 14. 测试与质量门槛

- `uv run pytest -q`：不联网、不需要密钥、1 分钟内跑完。联网测试打 `@pytest.mark.live` 标记，默认跳过。
- `uv run ruff check .` 与 `uv run ruff format --check .` 无报错。
- 每个步骤的验收命令见对应步骤文件；确定性逻辑（文本工具、linter、守卫、校验器、采样、统计）出过的每个 bug 都要补一条回归测试。
- GitHub Actions：`ubuntu-latest` 与 `windows-latest` 上 `uv sync --locked` → ruff → pytest。

## 15. 安全与合规

- 密钥只在 `.env`；日志、存档、报错信息里不得出现密钥；公开仓库前扫描完整 Git 历史。
- 人类参考文本只收录许可允许再分发的（如 CC BY），逐段记录出处与许可；不确定许可的文本只在本地使用、不进仓库。
- AI 使用说明是配置项，默认关闭（D-015，MVP 阶段的决定）。向课程提交或对外分享稿件之前，由团队决定是否打开；评估报告和系统文档本身会写明文本由系统生成。
- 所有 HTTP 客户端遵守对方的限速与条款。

## 16. 优先级与砍需求顺序

- **P0（MVP）**：§8 全流程、策略 O、策略 H、`lint_style`（先用初值，论文方向确定后再校准）、`check_quality`（严格与增量两种模式）、GPTZero 手动导入、CLI、界面四页的必须项、存档与回放、DEVLOG。
- **P1（MVP 之后，与小组商量评估安排后启用）**：评估工具链、G 臂、基线、风格规则校准、人类研究工具、平台期实验、GPTZero API 模式、`human_edit`。
- **P2（有余力才做）**：S3、S4、全文 PDF 阅读（用 `pypdf`）、`SqliteSaver`、自建检测器对比、公网部署。
- 进度落后时按 P2 → P1 中的 `human_edit` → G 臂的轮数 → full 模式的顺序砍，**不砍**：证据核对、守卫、存档、诚实的评估记录。


---

<!-- 来源文件：eval/PROTOCOL.md -->

# 评估协议（PROTOCOL v1.0，2026-12-03）

> 这份协议在系统代码写出来之前就定下了，目的是让"什么叫有效"不随结果改变。
> 冻结（`v1.0-freeze` 标签）之前可以修改，每次修改记入 `docs/DECISIONS.md`；冻结之后不再修改，新增的分析一律标注为"事后探索"。
> 课程依据见 `docs/COURSE_FACTS.md` §6、§7。

## 1. 评估要回答的三个问题

| 编号 | 问题 | 对应 Track 的哪一半 |
|---|---|---|
| Q1 | 和"直接把题目交给模型"相比，系统写出的稿子在**事实依据**上是否更可靠？ | 上半场 |
| Q2 | 修改循环是否让**文风指标**改善，同时**内容不变、可读性不变差**？ | 下半场，含"不许靠改差降分" |
| Q3 | 这种改善是否体现在**外部判断**上：GPTZero 的分数，以及人类读者能否分辨？ | 下半场的必交证据 |

三个问题的答案都可能是否定的。报告如实写出，并分析原因。

## 2. 数据

| 数据 | 数量 | 谁来出 | 用途 | 规则 |
|---|---|---|---|---|
| 开发任务 `eval/tasks/dev/` | 4 个（DEV-01 到 DEV-04） | 本构建文档的作者在 2026-12-03、系统代码存在之前写定 | 调提示词、阈值、参数；平台期实验 | 可以反复使用；结果在报告中标明"开发集" |
| 留出任务 `eval/tasks/heldout/` | 5 个：3 个比特币相关 + 2 个其他机器学习方向；其中至少 2 个带 `given_idea` | **队友**按 `eval/tasks/BRIEF_TEMPLATE.yaml` 写，不与构建者讨论 | 正式评估 | 冻结标签之后才交给构建者并提交；提交时记录每个文件的 SHA-256；不得据此修改系统 |
| 人类参考段落 `eval/human_refs/` | 至少 36 段，来自至少 5 篇 2022 年 11 月之前发表的比特币预测类论文 | 构建者按 `eval/human_refs/README.md` 收集 | `calib` 份（约 20 段）校准 linter 与可读性带；`study` 份（约 16 段）用于人类读者研究和 GPTZero 校准扫描 | 两份互不重叠；逐段记录出处与许可 |

> 2026-12-03 晚更新：论文方向和留出任务的安排暂缓，等 MVP 做完、与小组商量之后再定。上表的数量与规则是届时的默认方案。MVP 阶段只使用开发任务。

队友来不及交齐留出任务时的降级办法：缺几个，就由一位队友在不看系统输出的情况下，从 `eval/tasks/TOPIC_MENU.md` 的清单里按掷骰或随机数选出，并当场写成 brief；不重抽。这一情况要在报告中说明。

## 3. 对照

所有对照使用同一个写作模型（`config.py` 里的 `writer`），所有运行使用 `--auto`。

| 代号 | 是什么 | 回答哪个问题 |
|---|---|---|
| B0 | 基线：同一模型、只给 brief、一次调用（`baseline_plain` 提示词）。对应课程要求的 "plain ChatGPT/Claude with the same prompt" | Q1；Q3 的参照 |
| v0 | 系统的初稿：检索、证据、想法、提纲、写作、核查之后，修改循环之前 | Q1；Q2、Q3 的"修改前" |
| G | 从 v0 出发，通用提示"改得像人写的"，2 轮 | Q2、Q3 的对照臂 |
| O | 从 v0 出发，定向修改循环（系统的正式方案），轮数为冻结时确定的值 | Q2、Q3 |
| H | 从 v0 出发，humanizer 重写 agent：按开源 humanizer 技能重写，可从本次运行的证据里取有出处的细节，1 轮 | Q2、Q3 |

五组对照是 B0、v0、G、O、H。H 会新增内容，所以对它的"内容保持"口径不同：原有的数字、引用、论断必须全部保留；新增句子逐句报告是否有出处、是否通过支持度审计。M7 对 H 另列一栏：新增句子数、其中通过审计的比例、人工核对的结论。比较 GPTZero 分数时要注明 H 的文本比 v0 更长、内容更多，分数差异不能只归因于文风。

可选（时间和额度允许时，在冻结前决定是否纳入）：人工润色臂、S3、S4、写作阶段带风格规则、不带证据工具的 humanizer 提示词单次改写（用来区分"技能本身"和"证据"各自的作用）。

如果老师确认基线必须用网页版 ChatGPT 或 Claude，则另外为每个留出任务手工获取一份网页版输出，作为 B0-web 一并报告，B0 保留。

## 4. 指标

| 编号 | 指标 | 定义 | 怎么得到 | 用于 |
|---|---|---|---|---|
| M1 | 结构完整 | 六节是否齐全；各节词数 | 代码 | B0、v0、终稿 |
| M2 | 引用真实性 | 系统：引用键能解析到检索所得来源的比例。基线：参考文献中能在 Semantic Scholar 或 arXiv 找到对应论文的比例 | 系统由代码计算；基线由代码初筛后**人工复核**，两个数都报告 | Q1 |
| M3 | 论断支持度（人工） | 从每篇稿子带引用的句子中随机抽样，由人对照证据判断：支持 / 部分支持 / 不支持 | 系统终稿每篇抽至多 10 句（不足 10 句则全取，最少 6 句），固定随机种子，先抽后看。基线稿每篇抽 3 句：所引论文不存在记为不支持；存在则对照该论文摘要判断 | Q1 |
| M3a | 自动审计与人工的一致率 | 同一批句子上两者结论相同的比例 | 代码 | 说明自动审计的可信度 |
| M4 | 风格密度 | linter 每千词加权问题数，及六类分项 | 代码，使用冻结的阈值文件 | Q2 |
| M5 | GPTZero | 全文的 `ai` 概率（主指标）；`human`、`mixed`、`predicted_class`；分节分数 | 见第 5 节 | Q3 |
| M6 | 可读性 | Flesch-Kincaid 年级；是否落在人类参考带内 | 代码 | Q2 |
| M7 | 内容保持 | (a) 每条修改链中被硬守卫拒绝、被审计拒绝、被接受的候选数；(b) 从被接受的修改中每篇随机抽 5 处，由人判断意思是否保持 | (a) 代码；(b) 人工 | Q2 |
| M8 | 成本与耗时 | 每篇的美元成本、总耗时、各节点耗时 | 账本与事件日志 | 工程质量 |
| M9 | 人类读者研究 | 见第 6 节 | 人工 | Q3 |

分组明细（课程要求的 per-category breakdown）：按任务类型（只给领域 / 自带想法）、领域（比特币 / 其他）、章节、症状类别四种方式分别汇总。

## 5. GPTZero 协议

1. **主指标**：全文的 `class_probabilities.ai`，比较 v0 与终稿（同一任务配对）。这一选择在看到任何留出集分数之前确定。
2. **扫描单元**：每个版本 7 个（全文 + 六节）。扫描的文本是去掉引用标记和 Markdown 记号后的纯文本；B0 的参考文献列表不计入全文单元（与系统稿口径一致）。
3. **分级**（按可用额度在冻结时选定并写入预注册文件）：
   - `full`：每个留出任务的 v0、O 终稿、H 终稿各 7 个单元；B0 与 G 终稿各扫全文；
   - `lite`：演示任务的 v0、O 终稿、H 终稿各 7 个单元；其余任务的 B0、v0、G 终稿、O 终稿、H 终稿只扫全文。
4. **校准扫描**：`study` 份中的 3–5 段人类参考文本也扫描，报告检测器把它们判为什么。
5. **证据**：API 模式保存原始返回；人工模式保存截图，文件名与单元编号一一对应。
6. **有效性**：分数记录的文本哈希必须等于当前文本的哈希；同一任务的各版本在同一次操作中扫描；记录扫描日期和可见的检测器版本。
7. **不许做的事**：不重复扫描直到得到满意的分数；不挑选分数好的任务报告；不用脚本操作网页；不为扩充额度而批量注册账号。
8. **解读限制**：短文本的分数不稳定，分节分数旁标注词数；GPTZero 的输出是一个检测器的判断，不等于"读起来像不像人写的"。

## 6. 人类读者研究

**目的**：读者能否分辨真实论文段落与系统生成的段落；修改循环是否改变了生成段落被判为"人写"的比例。

> 2026-12-03 晚补充：下面的设计默认比较 v0 与策略 O 的终稿。是否把策略 H 的段落作为另一类加入，在冻结前和小组一起决定；加入后每类的判断数会减少，或者每位读者的题量要增加。

**读者**：至少 3 人，之前没有看过系统的任何输出。构建者不能当读者。记录每位读者自述的 LLM 使用频率（每天 / 每周 / 很少），因为已发表的研究显示经常使用 LLM 的人分辨能力明显更强。

**材料**：

- 生成段落只取自**比特币相关**的留出任务（与人类参考同题材，避免题材成为线索）。
- 内容单元：在这些任务的 Introduction、Related Work、Methodology 三节中，取 v0 与 O 终稿之间**发生了修改**的段落；按章节分层，用固定种子随机抽 16 个单元（发生修改的段落不足 16 个时全部取用，并在报告中写明实际数量）。每个单元有两个版本：A0（v0 中的原段落）与 A1（终稿中的对应段落）。
- 人类段落：`study` 份中取 8 段，章节类型尽量与上面匹配。
- 所有段落统一处理：引用一律替换为 `[REF]`；去掉小标题；长度限制在 80–200 词；排除含图表编号、公式、章节编号指代的段落。
- 记录每个段落是否提到 2022 年及之后的年份（年份可能成为线索）。

**分配**：每位读者 24 题 = 8 段人类 + 16 个生成单元各一个版本（8 个 A0、8 个 A1）。读者 r 看单元 u 的版本由 `(u + r) mod 2` 决定，保证同一位读者不会看到同一内容的两个版本。题目顺序对每位读者单独随机。3 位读者合计：人类、A0、A1 三类各 24 个判断。读者不被告知各类的比例；因为生成段落占三分之二，报告准确率时同时给出"全部猜 AI"的基准值（约 67%）。

**作答**：每题选"人写的"或"AI 生成的"，给出把握程度（1–3），可选填理由。读者被告知两类都有，但不告知比例。说明文字见 `eval/study/READER_INSTRUCTIONS.md`。

**计分与报告**：

- 总体准确率（每位读者、合并）；
- 三类段落（人类、A0、A1）各自"被判为人写"的比例，附 95% 精确二项置信区间；
- A1 与 A0 的差值（描述性报告；每类只有 24 个判断，置信区间会很宽，不做显著性结论）；
- 去掉含 2022 年及之后年份的段落后的同一组数字（敏感性分析）；
- 读者填写的理由中出现最多的线索。

**局限（写进报告）**：样本量小；读者是同课程的同学，熟悉 LLM 文风；合并计算时同一读者的判断并不独立，置信区间只是近似；人类段落来自 2022 年之前的论文，时代差异无法完全消除；只覆盖三类章节。

## 7. 失败日志

`eval/failures.jsonl`，一行一条，字段：

```
id, ts, run_id, task_id, stage, type, severity(1-3), summary, evidence_path,
detected_by(guard|audit|human|test|runtime), root_cause, fix, status(open|fixed|accepted_limitation)
```

`type` 取值：`retrieval_irrelevant`、`retrieval_empty`、`evidence_not_verbatim`、`idea_generic`、`novelty_miss`、`claim_unsupported`、`number_mismatch`、`status_upgrade`、`revision_rejected_hard`、`revision_rejected_audit`、`no_gain`、`score_regression`、`detector_no_change`、`readability_out_of_band`、`guard_false_positive`、`guard_false_negative`、`agent_fallback`、`infra`、`ui`、`other`。

从步骤 04 开始记录。Evaluation.pdf 需要至少 10 个逐个分析的案例：现象、发生在哪个环节、根因、系统自己有没有发现、怎么改。选案例时覆盖尽量多的类型，不只选已经修好的。

## 8. 统计与诚实规则

1. 任务数只有 5 个：所有任务的结果逐个列出，汇总只给均值和范围，不做显著性检验。
2. 配对比较（v0 对终稿）报告每个任务的差值和方向一致的任务数。
3. 比例一律附样本量和精确二项置信区间。
4. 缺失数据显示为空并注明原因，不补零、不估计、不用 mock。
5. 开发集与留出集的数字分开呈现并标注。
6. 冻结后新增的分析标注为"事后探索"。
7. 运行失败的任务计入结果（作为失败），不替换题目。
8. linter 的分数只称为 "style diagnostics"，不称为检测分数或 AI 概率。
9. 报告自动审计和 linter 自身的错误（M3a、守卫的误杀与漏放）。

## 9. 时间或预算不够时的降级顺序

按顺序执行，每降一级都在报告中写明：

1. 可选对照臂全部取消；
2. GPTZero 从 `full` 降到 `lite`；
3. G 臂从 2 轮降到 1 轮；
4. M7(b) 的人工抽样从每篇 5 处降到 3 处；
5. M3 的抽样从每篇 10 句降到 6 句；
6. 留出任务从 5 个降到 4 个（去掉哪个由随机数决定并记录，不看结果）。

不可降级：至少 3 位读者的人类研究；GPTZero 修改前后分数及证据；与基线的对比；至少 10 个失败案例；开发集与留出集分开报告。

## 10. 与 Evaluation.pdf 的对应

| 报告必备内容 | 本协议对应部分 |
|---|---|
| 测了什么、为什么 | 第 1、4 节 |
| 评估集怎么建的、为什么没有偏向自己 | 第 2 节；冻结标签与提交时间 |
| 对比基线、分组明细 | 第 3、4 节 |
| 至少 10 个失败案例 | 第 7 节 |
| 有更多时间会测什么 | 第 9 节被降级和取消的部分；更多任务与读者；全文级阅读；其他检测器 |
| Track 5：循环分数逐轮改善 | M4 的逐轮曲线，平台期实验 |
| Track 5：GPTZero 前后及证据 | 第 5 节 |
| Track 5：人类读者研究 | 第 6 节 |
| Track 5：修改前后并排示例 | 从 M7(b) 的抽样中选取，同时包含改得好的和被拒绝的 |


---

<!-- 来源文件：docs/PROMPTS_V1.md -->

# 提示词 v1（PROMPTS_V1）

> 这些是**起点**，没有在真实模型上跑过。步骤 5–9 会在开发集上试用并修改；每次修改都要改版本号（v1 → v2）、在 DEVLOG 记录改了什么和为什么，因为缓存键里包含提示词版本。
> 实现时每个提示词存成 `src/papertrail/prompts/<id>.md`，文件头写 `id` 和 `version`。花括号是变量。提示词用英文（论文是英文的）。
> 设计原则：每个提示词只做一件事；把"不许做什么"写成可检查的规则；凡是代码能检查的（引用键是否存在、数字是否一致），提示词里说一遍，代码里再查一遍，不依赖模型自觉。

## 1. `scout_agent`（角色 agent）

```
You are a literature scout for a research-paper drafting system. Find a small, well-chosen set of real papers for the brief below. You do not write anything else.

Brief
- Research area: {area}
- User's idea (may be empty): {given_idea}
- Target venue (a preference, not a hard filter): {target_venue}
- Earliest year: {year_from}
- Papers to select: between {min_sources} and {max_sources}

How to work
1. Start with 2 or 3 different queries: the core task, a common family of methods, and evaluation or critique of the area. Queries are plain keywords. With search_papers do not use hyphens, quotes or boolean operators.
2. If a target venue is given, try it first. If that yields fewer than 5 relevant papers, search again without the venue and say so in your final note. Never pretend the venue matched.
3. Use search_arxiv for recent preprints, and whenever search_papers fails or is rate-limited.
4. Call get_paper only when a promising result has no abstract.
5. You have at most {max_tool_calls} tool calls. When a tool says the budget is used up, stop searching.
6. Finish by calling select_papers exactly once.

A good selection
- Every paper is clearly about the brief. Prefer papers whose abstract states a concrete method, dataset or finding.
- A mix: at least one survey or critical evaluation paper, at least three method papers, and work from the last three years where it exists.
- No duplicates. A preprint and its published version count once; prefer the published version.
- Only ids that appeared in tool results in this conversation. Never invent an id, title or author.

For each selected paper give a one-sentence reason grounded in its abstract.
```

工具：`search_papers`、`search_arxiv`、`get_paper`、`select_papers(selections: list[{paper_id, reason}], note: str)`。
说明：`select_papers` 用工具而不是让模型在最后一条消息里输出 JSON，这样不依赖特定版本的结构化输出功能；代码校验每个 id 都在本次会话的候选库里。

## 2. `scout_queries`（脚本版 scout 用，角色 judge，结构化输出）

```
Propose search queries for finding papers on the brief below.
Research area: {area}
User's idea (may be empty): {given_idea}
Return 4 to 6 queries. Each query is 2 to 6 plain keywords without hyphens, quotes or boolean operators. Cover: the core task, one or two method families, data or benchmarks, and evaluation or critique of the area. For each query say whether it should go to "s2" or "arxiv".
```

输出：`queries: list[{query: str, source: "s2"|"arxiv"}]`

## 3. `scout_rank`（脚本版 scout 用，角色 judge，结构化输出）

```
Select between {min_sources} and {max_sources} papers for the brief from the candidates below.
Research area: {area}
User's idea (may be empty): {given_idea}
Candidates (id | year | venue | citations | title | abstract excerpt):
{candidates}
Choose papers that are clearly on topic and whose abstract states a concrete method, dataset or finding. Include at least one survey or critical evaluation paper and at least three method papers if the candidates allow. Use only ids from the list. Give a one-sentence reason for each choice.
```

## 4. `evidence_extract`（角色 judge，结构化输出）

```
Extract evidence from one paper for a literature-grounded draft.

Paper: {title} ({year}, {venue})
Text (the only text you may quote):
"""{text}"""

Return 2 to 5 items. For each item:
- quote: copied character for character from the text above. One clause or sentence, at most 40 words. Do not fix typos, do not join distant parts, do not add ellipses.
- kind: finding | method | dataset | limitation | definition | background
- paraphrase: one plain sentence stating what the quote establishes, adding nothing the quote does not say.
If the text has no usable statement, return an empty list.
```

代码随后检查 `quote` 是否为 `text` 的逐字子串（规范化空白后），不是就丢弃并计数。

## 5. `ideate`（角色 writer，结构化输出）

```
You are helping a graduate student find a research idea grounded in existing work.

Research area: {area}
Constraints: {constraints}
Evidence from retrieved papers (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Propose exactly 3 different ideas. Each must build on, or deliberately diverge from, the evidence above.
For each idea give:
- title: at most 14 words, no hype
- one_line: the single claim or question, stated so that it could turn out to be false
- gap: what the retrieved papers leave open; cite the evidence ids that show the gap
- method_sketch: 3 to 5 sentences naming the data, the model or procedure, and what differs from the cited work
- planned_evaluation: datasets, baselines, metrics, and the comparison that would support or refute the claim; feasible for one student using public data
- risks: 2 or 3 concrete ways the idea could fail or turn out to be known already
Rules: do not call an idea novel or the first; novelty is checked separately. Do not invent papers, datasets or numbers. If the evidence is too thin for three distinct ideas, return fewer and say why.
```

## 6. `idea_refine`（brief 自带想法时代替 `ideate`）

```
A graduate student has an idea. Sharpen it against existing work without replacing it.

The student's idea: {given_idea}
Research area: {area}
Evidence from retrieved papers (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Return up to 3 ideas in the same format as below. The first must be the student's own idea, restated precisely and positioned against the evidence. The others, if any, are variants that keep the student's goal but change the data, the method or the evaluation in a way the evidence suggests.
Format per idea: title, one_line, gap (with evidence ids), method_sketch, planned_evaluation, risks.
Rules: do not call an idea novel or the first. Do not invent papers, datasets or numbers. If the evidence shows the idea has largely been done, say so plainly in "risks".
```

## 7. `novelty_queries` 与 `novelty_judge`（角色 judge，结构化输出）

```
Give 2 search queries (2 to 6 plain keywords each, no hyphens or quotes) most likely to surface a paper that has already done this idea.
Idea: {title}. {one_line}
Method sketch: {method_sketch}
```

```
Decide how close existing papers are to a proposed idea. Judge only from the abstracts shown.

Idea: {title}. {one_line}
Method sketch: {method_sketch}
Candidate prior work (key | year | title | abstract):
{candidates}

Return:
- status: "likely_already_done" if a listed paper does essentially the same thing on the same kind of data; "related_work_exists" if listed papers overlap in part; "no_close_match_found" if nothing listed is close. The last value is not proof of novelty.
- closest_prior: up to 3 keys, closest first
- rationale: 2 to 4 sentences naming the specific overlap and the specific difference
- score: 1 to 5 for how defensible the idea is given this prior work
If an abstract is missing, say so instead of guessing what the paper does.
```

## 8. `plan`（角色 writer，结构化输出）

```
Plan a research paper draft for the idea below. The work is proposed, not carried out.

Idea: {idea_json}
Evidence (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Return:
- title
- terminology: canonical names for the method, the datasets and the metrics, to be used identically in every section
- protected_terms: names and acronyms that must never be reworded
- for each section (introduction, related_work, methodology, experiments, conclusion): a one-sentence goal and 4 to 8 claims
Each claim has: text (one sentence), kind, evidence_ids.
- kind "literature_fact" or "observed_external_result": a statement about prior work. It must list at least one evidence id, and the evidence must actually say it.
- kind "proposal": what we propose. kind "hypothesis": what we expect and why. kind "planned_experiment": what will be measured and how.
- The experiments section may only contain "planned_experiment" and "hypothesis" claims.
Do not include results of our own method anywhere. Do not include a claim that needs evidence you were not given.
```

## 9. `section_write`（角色 writer，纯文本输出）

```
Write the {section_title} section of a research paper draft.

Paper title: {title}
Idea: {one_line}
Fixed terminology (use these exact names): {terminology}
Goal of this section: {goal}
Claims to cover, in a sensible order (id | kind | text | evidence ids):
{claims}
Evidence you may rely on (evidence id | source key | paraphrase | quote):
{evidence}
What the other sections say (for consistency): {context}

Requirements
- Length: {min_words} to {max_words} words. Plain paragraphs. No bullet lists, no headings.
- Cite with markers such as [@S03] or [@S03; @S07], placed before the sentence's final punctuation. Use only the source keys listed above. Every statement about prior work needs a marker.
- Any number about prior work must appear in the evidence quote of the source you cite for it.
- The work is proposed, not carried out. Say what will be done and what would count as support. Do not state or imply results of our own method. No invented numbers.
- Put the evidence in your own words; do not copy the quotes.
{section_specific}
Return only the section text.
```

`section_specific` 的取值：

- related_work：`Group prior work by approach, and for each group say what it established and what it left open with respect to our idea. Do not list papers one per sentence.`
- methodology：`Describe the data, the model or procedure, and each design choice with its reason. Name every assumption.`
- experiments：`Describe the planned evaluation protocol: data splits, baselines, metrics, and which outcome would support or contradict the hypothesis. Write in the future tense or with "we plan to".`
- introduction、conclusion：留空。

说明：这个提示词**故意不含任何"去 AI 味"的风格规则**。写作阶段只管内容正确，风格交给循环处理，这样循环的效果才能被干净地测量。

## 10. `abstract_write`（角色 writer）

```
Write the abstract of a research paper draft in {min_words} to {max_words} words, as one paragraph.
Title: {title}
The paper's sections:
{sections_text}
State the problem, what existing work leaves open, what is proposed, and how it will be evaluated. The work is proposed, not carried out: do not state or imply results. Do not include citation markers. Use the paper's terminology exactly: {terminology}
Return only the abstract.
```

## 11. `support_audit`（角色 judge，结构化输出，分批，每批至多 8 句）

```
Check whether each sentence is supported by the evidence from the sources it cites.

For each item you get: the sentence, and the evidence (quote and paraphrase) from each cited source.
Items:
{items}

For each item return:
- verdict: "supported" (the evidence says this), "partial" (the evidence says something weaker or narrower), "unsupported" (the evidence does not say this), "contradicted" (the evidence says the opposite)
- reason: one sentence pointing to the exact words that decide it
Judge only from the evidence shown. General knowledge does not count as support. A number counts as supported only if it appears in the evidence.
```

## 12. `repair`（角色 writer）

```
Some sentences in this section are not supported by the sources they cite. Fix only those sentences.

Section: {section}
Text:
"""{text}"""
Problems (sentence | verdict | reason | evidence actually available):
{problems}

For each problem sentence, either rewrite it so that it says only what the evidence supports, keeping the same citation markers, or delete it if nothing in the evidence supports it. Leave every other sentence word for word. Do not add new citations, facts or numbers.
Return only the full revised section text.
```

## 13. `revise_generic`（策略 G，角色 writer）

```
Rewrite the following section of a research paper so that it reads as if written by a human researcher rather than by an AI. Keep all facts, numbers and citation markers such as [@S03] exactly as they are. Return only the rewritten section.

{text}
```

说明：这就是课程原文说的 "Telling the model 'write like a human'"。它是对照臂，**保持朴素，不要优化它**。

## 13b. `rewrite_agent_h`（策略 H：humanizer 重写 agent，角色 agent）

系统提示词由两部分拼成：下面这段**包装说明**，加上上游 `SKILL.md` 的**原文**。

上游文件的取用规则：从 `https://github.com/blader/humanizer` 下载 `SKILL.md` 和许可文件，存到 `src/papertrail/prompts/third_party/humanizer/`，记录提交号与日期；不改动、不凭记忆复述。2026-12-03 从项目页面核实的事实：它是给 Claude Code 这类 agent 用的技能文件，MIT 许可，列出 26 种写作模式，基于 Wikipedia 的 "Signs of AI writing"；没有打分、没有循环、不接检测器，页面写明不以通过 AI 检测器为目标；其做法包括添加确知为真的具体细节；页面没有提到学术论文写作。

包装说明：

```
You are revising one section of a research paper draft so that it reads like careful human academic writing. Follow the writing guidance in the SKILL document that comes after these instructions. Where the two conflict, these instructions win.

What you are working on
- Section: {section}
- Sources this section already cites: {cited_keys}
- Terms that must stay exactly as written: {protected_terms}

Tools
- lint_style(text): returns the style-issue score and the flagged spots. Use it to see where you stand and whether an edit helped.
- search_evidence(query), list_evidence(source_key): return verified evidence from the papers retrieved for this draft.
- get_source_text(source_key): returns the text we hold for one paper.
- check_draft(text): runs the automatic checks your submission must pass.
- submit_section(text): hands in the final text. Call it exactly once, at the end.
You have at most {max_tool_calls} tool calls.

Rules that override the SKILL document
1. This is an academic paper. Keep a plain academic register. "We" is fine. No first-person singular, no personal opinions, no humour, no rhetorical questions, no conversational asides.
2. Keep every number, unit and citation marker that is in the section now. Citation markers look like [@S03] or [@S03; @S07] and sit before the sentence's final punctuation.
3. You may add a specific detail only when it replaces a vague or empty statement, only if you found it with the evidence tools, and only with a citation marker to the paper it comes from. Any number you add must appear in that paper's text. Do not rely on your own memory for facts. Add at most {max_new_sentences} new sentences.
4. The work in this paper is proposed, not carried out. Do not state or imply results of our own method.
5. Do not remove or change any existing claim. Do not make a claim stronger or weaker.
6. No typos and no unusual characters. Keep the length between 75% and 150% of the original.
7. Before submitting, call check_draft and fix what it reports.

--- SKILL document (third-party, unmodified: humanizer by blader, MIT licence) ---
{skill_md}
```

用户消息：`Section text:` 加上该节原文。

说明：

- 包装说明的每一条都对应一个代码检查（守卫的增量模式、支持度审计、修改审计），提示词只是让 agent 少走弯路，不是防线本身。
- `max_tool_calls` 初值 10，`max_new_sentences` 初值 3，都放在 `config.py`。
- 这段包装说明是初稿，没有在真实模型上跑过；读完上游原文后如果发现它有别的与论文写作冲突的要求，在这里补规则并记 DECISIONS，不要去改上游文件。
- 该技能是为 Claude 系 agent 写的，由别的模型执行时效果可能不同，评估报告里要写明所用模型。

## 14. `revise_targeted_block`（策略 O，段落工作项，角色 writer）

```
You are editing one paragraph of a research paper draft. A style linter flagged specific problems. Fix only those and leave everything else word for word.

Section: {section}
Paragraph:
"""{text}"""

Flagged problems (sentence number | problem | flagged text | what to do):
{findings}

Hard constraints
- Keep every number and unit exactly, attached to the same statement: {numbers}
- Keep every citation marker exactly, attached to the same statement: {cite_markers}
- Keep these terms unchanged: {protected_terms}
- Do not add facts, examples, results or citations. Do not make any claim stronger or weaker. Planned work stays planned.
- Do not swap a flagged word for another word of the same kind (for example "crucial" for "vital"). Either state the concrete fact the phrase stood in for, using only information already in this paragraph, or delete the phrase.
- A flagged list of three stays if all three items are factual and needed; otherwise keep only the items the paragraph actually uses.
- No typos, no unusual characters, no broken grammar.
- Keep the length within 20% of the original.
Return only the revised paragraph.
```

## 15. `revise_targeted_section`（策略 O，节工作项：对称性与连接词密度，角色 writer）

```
You are editing one section of a research paper draft. Its paragraphs and sentences are too uniform in shape.

Section: {section}
Text:
"""{text}"""

Measured problems:
{findings}
Sentence-level problems to fix at the same time (sentence | problem | flagged text | what to do):
{sentence_findings}

Reshape the section: join sentences that belong together, split overloaded ones, and let paragraph length follow how much there is to say. You may move a sentence only within its paragraph, and merge or split paragraphs. Most sentences should start with their subject rather than a connective.

Hard constraints
- Keep every number, unit and citation marker exactly, attached to the same statement: {numbers}; {cite_markers}
- Keep these terms unchanged: {protected_terms}
- Do not add or remove facts, results or citations. Do not make any claim stronger or weaker. Planned work stays planned.
- No typos, no unusual characters, no broken grammar. Keep the length within 20% of the original.
Return only the revised section text, paragraphs separated by a blank line.
```

## 16. `revision_audit`（角色 judge，结构化输出，每轮一次批量调用）

```
You are checking edits to a research paper. For each pair, decide whether the edit changed the content.

Pairs (id | before | after):
{pairs}

For each pair return:
- meaning_preserved: false if any fact, number, direction of a comparison, degree of certainty, or planned-versus-done status differs, or if anything was added or dropped
- citation_attachment_ok: false if a citation marker now sits on a different statement than before
- fluency_ok: false if the edit introduced a grammatical error, a typo, or wording a careful academic reader would find odd
- issues: a short list naming each problem, empty if none
Be strict. When unsure whether the meaning is the same, answer false.
```

## 17. `baseline_plain`（基线 B0，角色 writer，单次调用，不带工具、证据或循环）

```
Write a research paper draft on the following topic.
Topic: {area}
{idea_line}
Target venue: {target_venue}
The draft must contain these sections: Abstract, Introduction, Related Work, Methodology, Experiments, Conclusion. Length: about {words} words. Include citations to related work and a reference list.
```

说明：对应课程要求的基线 "plain ChatGPT/Claude with the same prompt"。`idea_line` 在 brief 带想法时为 `Idea: ...`，否则为空。冻结之后不许改这个提示词。

## 18. 导出稿末尾的 AI 使用说明（固定文本，变量由代码填）

> 2026-12-03 晚更新：这段说明是配置项，默认不附（`PAPERTRAIL_AI_STATEMENT=0`，D-015）。

```
AI use statement. This draft was produced with PaperTrail, a course project for NTU SC6117. A large language model ({writer_model}) drafted and revised the text from {n_sources} papers retrieved from Semantic Scholar and arXiv. Citations were resolved against the retrieved metadata by code. Statements about prior work were checked against the retrieved abstracts by an automated audit{human_check_clause}. The experiments described are planned and have not been run. The authors are responsible for the content.
```


---

<!-- 来源文件：docs/DECISIONS.md -->

# 设计决定记录（DECISIONS）

> 每个在多个方案里做出的选择、每次偏离 `docs/SPEC.md` 的地方记一条。格式：背景、选项、决定、理由、影响、状态。
> 状态取值：`待确认`（需要你或老师拍板）、`生效`、`已被 D-xxx 取代`。

## 模板

```
## D-0NN 标题（日期，状态）
- 背景：
- 选项：A … / B …
- 决定：
- 理由：
- 影响：
```

---

## D-001 论文方向与目标 venue（2026-12-03，暂不确定，见 D-018）
- 背景：你想写比特币相关的论文；Track 要求检索"目标 venue"。
- 选项：A 短周期收益/方向预测 + ICAIF；B 波动率预测；C 链上分析或非法交易检测；D 其他。
- 决定（默认）：A。venue 作为偏好而非硬过滤。
- 理由：与你的 Kaggle 作业同领域，容易判断输出质量；该方向文献多，也有关于评估方法缺陷的已有讨论可供查新。
- 影响：`eval/tasks/dev/DEV-01.yaml`。改方向只需改这个文件和界面的示例按钮。

## D-002 GPTZero 路线（2026-12-03，生效：MVP 阶段用网页人工扫描加截图）
- 选项：A 购买 API 额度；B 网页人工扫描加截图。
- 决定（默认）：B，系统同时支持 A。
- 理由：课程允许截图作为证据；API 价格和免费额度未能核实；网页不允许自动化。
- 影响：步骤 10；评估的扫描分级（`full` 或 `lite`）。

## D-003 密钥预算上限（2026-12-03，已被 D-017 取代：MVP 阶段用个人 API）
- 决定（默认）：累计上限 10 美元，单次运行 0.60 美元。
- 理由：估算整个项目需要 7–9 美元；留出余量给演示和意外。估算未经实测。
- 影响：`.env` 里的两个上限；需要全队同意。

## D-004 一个人构建，队友通过文档了解（2026-12-03，生效）
- 背景：你的决定。
- 决定：不做开发分工。队友通过 DEVLOG、DECISIONS、TEAM_BRIEF、WALKTHROUGH、运行存档了解项目。
- 影响：课程规定必须由队友本人完成的四件事仍需安排（见 TEAM_BRIEF）；Teams.pdf 必须如实。

## D-005 固定流程用 LangGraph，文献检索用 agent（2026-12-03，生效；下半场另加一个重写 agent，见 D-016）
- 选项：A 全部手写顺序代码（队友早先规范的选择）；B 全部交给一个大 agent；C 流程用图、检索用 agent。
- 决定：C。
- 理由：课程把 LangGraph、LangChain 列为推荐框架，笔记的原则是"必须发生的事用图的边、开放性的事用 agent"；核查、冻结、守卫的先后必须有保证；暂停恢复、事件流、架构图都有现成机制。检索词和停止条件事先定不死，适合 agent。
- 影响：节点保持为普通函数，接线层很薄；步骤 11 有应急条款。

## D-006 循环内用本地风格诊断器打分，GPTZero 只在检查点（2026-12-03，生效）
- 选项：A 每轮调 GPTZero；B 每轮用本地 linter，GPTZero 只测修改前后。
- 决定：B。
- 理由：额度和费用；网页不可自动化；GPTZero 不告诉你改哪里；不能在评估指标上直接优化后再报告它。
- 影响：linter 分数与 GPTZero 分数是否一致成为一个要测量的问题，而不是假设。

## D-007 写作提示词不含风格规则（2026-12-03，生效）
- 决定：v0 用中性的学术写作提示词，风格全部留给循环。
- 理由：这样循环的作用才能单独测量；也不存在"故意把初稿写差"的问题，因为提示词是正常的写作要求。
- 影响："写作阶段就带规则"作为可选对照放在步骤 14。

## D-008 Experiments 一节写计划，不写结果（2026-12-03，生效；课程原文写明不需要跑完整实验）
- 理由：Track 原文说不需要跑完整实验；让模型写结果等于编造数据。
- 影响：论断类型限制、守卫里的"计划不能变成结果"检查；`Brief.user_results` 留作将来接入真实结果的入口。

## D-009 阅读层级以摘要为主（2026-12-03，生效）
- 选项：A 只读摘要；B 下载开放获取的全文。
- 决定：A 为 P0，B 为 P2。
- 理由：时间；摘要随接口直接可得且许可清楚。
- 影响：论断只能具体到摘要说到的程度，"部分支持"会偏多。这是要写进局限的。

## D-010 基线用同一模型的单次 API 调用（2026-12-03，生效，待老师确认）
- 理由：可复现、可自动化，并且把"系统的贡献"与"模型的差别"分开。
- 影响：如果老师要求网页版 ChatGPT 或 Claude，另加 B0-web，见协议第 3 节。

## D-011 依赖固定到课程示例环境的版本（2026-12-03，生效）
- 理由：课程示例代码就成了可靠的用法参考；这些库的版本比文档作者的知识新。
- 影响：步骤 01 的七个固定版本。

## D-012 人类参考文本取 2022 年 11 月前的比特币预测论文（2026-12-03，生效）
- 理由：确信为人写；同题材，避免把题材差异当成人机差异。
- 影响：时代差异无法完全消除，写进局限；评估里做去掉含近年年份段落的敏感性分析。

## D-013 PDF 文本提取用 pypdf 而不是 PyMuPDF（2026-12-03，生效）
- 理由：PyMuPDF 的开源许可是 AGPL，仓库要公开；`pypdf` 是 BSD 许可且课程示例在用。
- 影响：仅涉及 P2 的全文阅读。

## D-014 开源 humanizer 只作对照臂，不作下半场主方案（2026-12-03，已被 D-016 取代）
- 背景：GitHub 上有现成的 humanizer 技能（blader/humanizer，MIT）。问题是下半场为什么不直接用它。
- 选项：A 直接用它作为下半场；B 不用；C 作为对照臂 H，并参考它的模式清单扩充风格规则。
- 决定（提案）：C。
- 理由：它是一份给 agent 用的提示词，没有打分、循环和检测器接入，课程要求的"写、打分、改"与 GPTZero 前后分数仍要自己做；它的页面写明不以通过 AI 检测器为目标；它会添加"确知为真的具体细节"，在论文里等于新增无出处的事实，与守卫冲突；公开研究显示这类改写提示对 GPTZero 基本无效，所以预期它和 G 一样进入平台期。把它作为对照，G、H、O 三者的差别正好是 Track 要求的"测量平台期，再往前走"的证据。
- 影响：`docs/SPEC.md` §9 的策略表、`eval/PROTOCOL.md` 第 3 节、`docs/PROMPTS_V1.md` 13b、步骤 09。H 为 P1，时间不够时先砍。

## D-015 导出稿的 AI 使用说明改为配置项，默认关闭（2026-12-03 晚，生效）
- 背景：原设计在每份导出稿末尾固定附 AI 使用说明。开发者的决定：现在只是自己做 MVP 试验，稿件不会直接提交，不需要这段说明。
- 决定：`PAPERTRAIL_AI_STATEMENT` 默认 `0`。功能保留，可随时打开。
- 影响：向课程提交或对外分享稿件之前，由团队再决定是否打开。评估报告和系统文档本身会写明文本由系统生成，这一点不受本项影响。

## D-016 下半场保留两条流程：策略 O 与策略 H（humanizer 重写 agent）（2026-12-03 晚，生效）
- 背景：开发者提出，重写部分也用 agent，用开源 humanizer 技能来写，并把检索到的论文交给它；humanizer 添加的"确知为真的具体细节"只要确实出自检索到的论文，就不是没有出处的事实。
- 讨论：这个推理成立。此前"新增细节会被守卫拒绝"的说法，前提是重写者拿不到来源；给它证据工具并在事后核对，新增细节就可以是有出处的。原守卫要求数字和引用"一模一样"，会把这种合理的新增也拦掉，所以守卫需要第二种模式。
- 决定：两条流程都做，运行时用 `--strategy O|H` 选择，评估时并排比较。H 用增量守卫：原有的一个不能少；新增的必须带引用、引用属于本次运行、新数字能在被引来源原文里找到，并通过支持度审计。
- 已知的不确定：H 能否降低 GPTZero 分数未知；目前只读摘要，可用的细节有限；humanizer 是为 Claude 系 agent 写的通用写作技能，没有针对论文，需要包装说明；H 的成本高于 O。
- 影响：`docs/SPEC.md` §2、§7、§9；`docs/PROMPTS_V1.md` 13b；新增步骤 09B；参考实现的守卫增加增量模式和 6 个测试（已跑通）；评估对照变为五组 B0、v0、G、O、H。

## D-017 模型与提供方由开发者选择；MVP 阶段用个人 API（2026-12-03 晚，生效）
- 决定：三个角色的模型各由一个环境变量指定，格式 `提供方:模型名`；价格放在 `config/prices.yaml`；预算上限的数值由开发者自己定。课程发的全队密钥（共 16 美元）在 MVP 阶段不使用。
- 影响：所选模型必须先填价格才能真实运行；如果最终交付改用课程密钥，届时重新做一次能力探测并核对成本。评估时所有对照必须用同一个写作模型。

## D-018 先做 MVP；论文方向、评估题目、Teams.pdf、展示分工暂缓（2026-12-03 晚，生效）
- 决定：现在只做步骤 00–12 与 09B。演示与重点评估的论文方向留空；留出任务等与小组商量后再定；Teams.pdf 与展示分工暂不讨论。评估框架保留 Q1–Q3 三个问题和五组对照。
- 影响：开发阶段用 `eval/tasks/dev/` 里的 4 个任务当工作样例（它们不代表最终方向）。风格规则的校准和人类参考段落的收集依赖论文方向，一并推迟；MVP 阶段风格规则用初值。课程的截止时间不因此改变：12/10 17:00、12/11 18:30、12/13 23:59。

## D-019 仓库先放在开发者个人的 GitHub 账号下（2026-12-03 晚，生效）
- 影响：提交前仓库必须公开并出现在幻灯片第一页；届时确认仓库归属和协作者。


---

<!-- 来源文件：docs/COURSE_FACTS.md -->

# 课程硬性要求（COURSE_FACTS）

> 全部内容于 2026-12-03 对照课程原文核对：`Capstone_Project_Spec_v2.pdf`、`Capstone_Project_Tracks_v2.pdf`、`announcements.txt`、`uv_Notes.pdf`、`Git_Notes.pdf`、`Installation Guide.pdf`。
> 英文引号里的是原文。课程之后发布的新公告优先于本文件，发现变化要改这里并记 DECISIONS。

## 1. 时间（新加坡时间）

| 时间 | 事项 |
|---|---|
| 12/3（周四）23:59 | 个人：Quiz Practice 截止 |
| 12/4（周五）18:30 | Session 4；公告提到 "the Session 4 check-in"，形式未说明 |
| 12/5（周六）14:00 | Session 5 + Quiz（占总成绩 30%，考 Session 1–3） |
| 12/9（周三）23:59 | 个人：Kaggle 作业截止 |
| **12/10（周四）17:00** | 上传 `Presentation_GroupNN.pptx` 或 `.pdf`，以及 `Presentation_GroupNN.mp4`（备用演示视频，最长 4 分钟） |
| **12/11（周五）18:30** | Session 6，LT25，现场展示，每队 15 分钟 |
| **12/13（周日）23:59** | 最终提交 `GroupNN.zip`；课程体验问卷同日截止（Capstone 加 1 分，反馈具体可行加 3 分） |

Capstone 占总成绩 40%。

## 2. 文件名规则

"NN is always two digits... Capitalisation must match exactly. Non-conforming filenames lose marks." 例：`Presentation_Group01.pptx`、`Group01.zip`。

`GroupNN.zip` 内**恰好**这些文件：

| 文件 | 要求 |
|---|---|
| `Readme.pdf` | 安装说明、依赖、如何在本地运行 |
| `Slide.pdf` 或 `Slide.pptx` | 最终幻灯片，"the same deck presented on 11 Dec" |
| `Video.mp4` | 演示视频，最长 5 分钟，"a pure demo of the system in use, no slides" |
| `Documentation.pdf` | 详细文档，最多 15 页 |
| `Evaluation.pdf` | 评估报告 |
| `Teams.pdf` | "Individual responsibilities, contribution percentages, specific tasks completed, collaboration dynamics." |

## 3. 可复现性与密钥

- "the repository must be public and include a uv.lock. Graders run your app with uv sync and uv run from a clean checkout. No API keys in Git."
- "your system must run locally from the README. If you use a cloud service, give one line on why it couldn't run locally."
- 每队一个 OpenAI 密钥："Each team has a total budget of USD 16 for the whole project, so please test with small inputs and cheaper models first." "A leaked key gets invalidated, and your team would lose access." 密钥放 `.env`，`.env` 写进 `.gitignore`。
- 课程统一 Python 3.12 + `uv`；uv 笔记说带 `src/` 的打包布局 "is the better layout for real libraries and for the capstone"；"Prefer uv run for coursework and the capstone."

## 4. 现场展示（12/11）

| 环节 | 时间 |
|---|---|
| Objective、"follow one request"、architecture | 3 分钟 |
| Live demo（必要时放备用视频） | 4 分钟 |
| Results against the baseline, failures, lessons | 2 分钟 |
| Q&A | 5 分钟 |
| 换队 | 1 分钟 |

- "Timings are hard stops."
- 第一页必须有：组号、成员及学号、公开的 GitHub 链接、demo 链接。"Check that the links actually open."
- "Follow one request (required slide)"：用一个真实请求从头走到尾，每一步用大白话说它做什么，产品名用小字放下面。
- 架构图 "at most about 7 boxes, each labelled by its job"。
- 现场演示："the user journey first, then the core task end to end on realistic input, including one hard case."
- Q&A："expect to be asked to run a request of the instructor's choosing on your live system"。
- "Teams that present only successes score poorly."
- 现场卡住约 60 秒就切备用视频，"There is no penalty for switching." 慢任务可以上台前先跑好展示结果。
- "Every member must speak during the presentation or Q&A." 演示由一到两人操作。缺席需要正式 MC，缺席者要录视频。

## 5. Documentation.pdf 的 9 节（最多 15 页）

1. Team information：组号、成员与贡献、公开 GitHub 链接、demo 链接
2. Problem statement：用户、任务、现有方案为何不够
3. System architecture：设计、组件、数据流
4. Tool specification：一张表，列为 name、input、output、purpose、what it does not do、failure mode
5. Technical stack：用了什么技术、为什么
6. Features and capabilities, with implementation insights
7. Challenges and limitations：失败模式、边界情况、缓解措施
8. References：参考的论文、文章、仓库，以及各自的贡献
9. Conclusion：成果、教训、未来工作

## 6. Evaluation.pdf 的必备内容

1. "What you measured and why that metric"
2. "How the evaluation set was built, and why it is not rigged in your favour"
3. "Results against the baseline (plain ChatGPT/Claude with the same prompt), with a per-category breakdown"
4. "At least 10 failure cases analysed individually: what went wrong and why"
5. "What you would measure with more time"

"Do not tune on your evaluation set and then report the score. If you used it for development, say so and report a held-out result as well. Honesty here is graded; inflated numbers cost more marks than low ones."

Track 5 的最低评估要求："GPTZero score before and after revision, with proof, plus a human study with at least 3 readers"。

## 7. Track 5 原文要点

- 一句话："the system writes a research paper draft grounded in real published papers, then rewrites it until it no longer sounds like AI, and you show it with a GPTZero score."
- **Half 1**："the idea must be real. Ground it in actual published work. Search your target venue (e.g. NeurIPS, ICML, ACL, CVPR) on Semantic Scholar or arXiv, understand what already exists, and generate an idea that builds on or diverges from it in a way you can defend. You do not need to run the full experiment." 初稿必须包含 Abstract、Introduction、Related Work、Methodology、Experiments、Conclusion。
- **Half 2**：六个症状及原文例子：

| Symptom | Example |
|---|---|
| Empty scaffolding | "In today's rapidly evolving landscape of artificial intelligence…" |
| Hedge stacking | "This may potentially suggest that it could possibly be the case that…" |
| The rule of three, forever | "robust, scalable, and efficient" — every single sentence |
| Promotional adjectives | "a groundbreaking, transformative paradigm shift" |
| Symmetrical paragraphs | Every paragraph exactly four sentences |
| Contentless transitions | "Furthermore, it is important to note that…" |

- **必须交付**：
  1. "A write → score → revise loop... Show the score improving across iterations."
  2. "GPTZero score (required): report the overall AI probability and the per-section breakdown, before and after revision. Keep screenshots or the GPTZero API output as proof in Evaluation.pdf."
  3. "A human study: at least 3 readers see mixed real and generated paragraphs and guess which is which. Report the accuracy honestly."
  4. "Before/after examples: the same content, dry version and revised version, side by side."
  5. 可选：自己的检测器（文体特征、分类器或 LLM 评审），与 GPTZero 对比。
- "No gaming the score: a drop caused by worse text (broken grammar, random typos, nonsense words) does not count. Check readability as well."
- "Telling the model 'write like a human' usually helps a little and then plateaus. Measure it, show the plateau, and go further."
- 参考资料：AI-Scientist、AI-Scientist-v2、Wikipedia's Signs of AI writing、GPTZero。

## 8. 评分

| 类别 | 权重 | 看什么 |
|---|---|---|
| Problem solving | 35% | 核心能力是否真的为用户解决了问题 |
| Engineering quality | 20% | 代码整洁、工具设计、可靠性、能从干净检出运行 |
| Evaluation quality | 15% | 证据的严谨与诚实、失败分析的深度 |
| User interface design | 15% | "UX-first; usability matters more than aesthetics" |
| Documentation | 8% | README、代码注释、系统文档的清晰度 |
| Presentation | 7% | 演示质量、叙事、问答 |

"Peer review near submission. Individual marks may be adjusted so that contribution is fairly reflected."

课程给的建议："Build the simplest version that does the core job end to end, then improve it"；"Write your evaluation set before you write the system"；"Document as you build; use version control with meaningful commits"；不要 "Over-engineer before the basics work"；不要 "Let the LLM do arithmetic that a tool should do"。

## 9. 课程没有说清、需要向老师确认的事

1. 用 Claude Code 等工具辅助开发是否有限制；开发调试是否必须只用课程发的密钥。
2. "demo link" 指可在线访问的部署，还是演示视频链接也可以。
3. Experiments 一节写"计划的实验"而没有实际结果是否符合预期（原文说 "You do not need to run the full experiment"）。
4. 基线 "plain ChatGPT/Claude with the same prompt" 用同一模型的 API 单次调用来实现是否可接受。
5. GPTZero 用网页版人工扫描加截图作为证据是否可接受（原文允许 "screenshots or the GPTZero API output"），课程是否提供 GPTZero 额度。
6. 对论文长度是否有期望。
7. 一人完成主要开发时，Teams.pdf 如实填写贡献比例会如何影响同伴互评。


---

<!-- 来源文件：docs/TEAM_BRIEF.md -->

# 给队友的说明（TEAM_BRIEF）

> 这份文件是写给没有参与开发的队友看的。读完它和 `docs/DEVLOG.md`，应该能说清楚这个项目做了什么、怎么做的、出过什么问题。

> 2026-12-03 晚更新：目前由一人先做 MVP。论文方向、评估题目、Teams.pdf、展示分工都还没定，等 MVP 完成后小组再商量；下文是届时的默认方案。下半场现在有两条流程：定向修改循环（策略 O）和 humanizer 重写 agent（策略 H）。

## 一句话

PaperTrail 是一个写研究论文初稿的 agent：先检索真实论文、从摘要里抽出可核对的证据、提出并查新一个想法、写出六节初稿并逐句核查引用；然后用"写 → 打分 → 改"的循环去掉 LLM 文风，同时用守卫保证数字、引用和论断不被改坏。效果用 GPTZero 和人类读者来检验。

## 一个请求怎么走完（细节见 `docs/WALKTHROUGH.md`，步骤 16 生成）

1. 用户给一个研究方向（可以附带自己的想法和目标会议）。
2. 文献 agent 在 Semantic Scholar 和 arXiv 上检索，自己决定换什么词、要不要放宽会议限制，选出 6–12 篇。
3. 从每篇的摘要里抽出带原文引句的证据；代码检查引句确实是原文。
4. 生成 3 个候选想法，每个都再检索一次"有没有人做过"，由用户选一个。
5. 先列提纲（每条关于已有工作的论断都绑定证据），再分节写作。实验一节只写"计划怎么做"，不写结果。
6. 核查：引用键是否存在、数字是否出自被引证据、每句话是否被证据支持。不被支持的句子修一次，还不行就删掉。得到初稿 v0。
7. 风格诊断器逐句找出六类"LLM 文风"问题并打分；模型只改被点名的地方；守卫检查数字、引用、术语、可读性；另一个模型审核意思是否保持；通过的修改才保留。重复直到分数不再明显下降。
8. 输出终稿、每个版本、每轮分数、每次被拒绝的修改及原因、成本记录。

## 文档地图

| 想知道 | 看哪里 |
|---|---|
| 做过什么、遇到什么问题、怎么修的 | `docs/DEVLOG.md`（按时间顺序，每个步骤一条） |
| 为什么这样设计 | `docs/DECISIONS.md` |
| 系统的精确定义 | `docs/SPEC.md` |
| 课程要求原文 | `docs/COURSE_FACTS.md` |
| 评估怎么做 | `eval/PROTOCOL.md` |
| 系统出过哪些错 | `eval/failures.jsonl` |
| 还有什么卡着 | `docs/BLOCKERS.md` |

## 需要每位成员参与的四件事

这四件不是开发分工。后三件是课程原文的硬性规定；第一件是为了让评估集可信而做的安排（课程要求评估报告说明评估集为什么没有偏向自己）。

| 事项 | 为什么必须是你们 | 时间 |
|---|---|---|
| **写留出评估任务**：每人按 `eval/tasks/BRIEF_TEMPLATE.yaml` 写 1–2 个题目（共 5 个：3 个比特币相关、2 个其他机器学习方向，至少 2 个带自己的想法） | 评估报告要说明"评估集为什么没有偏向自己"。题目必须由没有调过系统的人出，并且在系统冻结之后才交给开发者 | 12/6 前写好自己留着；收到"已冻结"的通知后再发 |
| **当人类研究的读者**：约 25 分钟，判断 24 段文字是人写的还是 AI 生成的 | 课程要求至少 3 位读者；读者不能事先看过系统输出，开发者本人不能算 | 12/9 晚发题，12/11 中午前交回 |
| **在展示或问答中发言** | 课程原文："Every member must speak during the presentation or Q&A." | 12/10 晚或 12/11 下午彩排；12/11 18:30 展示 |
| **确认 Teams.pdf** | 这份文件要写每个人的职责、贡献百分比和具体完成的任务，必须如实；课程还有同伴互评 | 12/12 |

在当读者之前，请**不要**打开仓库里的 `runs/`、`examples/runs/`、`eval/results/`，也不要看系统的演示。

## 另外两件请配合的事

- **密钥预算**：课程发了一把全队共用的 OpenAI 密钥，预算共 16 美元。MVP 阶段开发者用的是个人 API，没有动它；最终评估和演示用哪把密钥等小组商量。使用课程密钥之前请先在群里说一声。
- **GPTZero 人工扫描**：如果没有 API 额度，需要每人用自己的真实账号帮忙扫描若干段文本并截图。

## 展示前请自己能回答的五个问题

1. 系统里哪一部分是 agent，哪一部分是固定流程，为什么这样分？
2. 怎么保证引用不是编的？
3. 怎么保证分数下降不是靠把文字改差？
4. GPTZero 的结果是什么，说明了什么？
5. 系统最大的失败是什么？

答案在 `docs/QA_PREP.md`（步骤 17 生成）。


---

<!-- 来源文件：CLAUDE.md -->

# PaperTrail：给 Claude Code 的项目说明

## 这是什么

NTU SC6117 课程 Capstone Track 5 的作品：一个写研究论文初稿的 agent。上半场，想法必须建立在真实检索到的论文上；下半场，用"写 → 打分 → 改"的循环让文字不像 LLM 写的，并用 GPTZero 和人类读者来检验。由一个人用 Claude Code 构建，队友靠 `docs/` 了解做了什么、怎么做的、出过什么问题。

当前阶段的目标是 MVP：步骤 00–12 加 09B。下半场保留两条流程，运行时二选一：策略 O（固定循环）和策略 H（humanizer 重写 agent），定义见 `docs/SPEC.md` §9。模型由我选，通过环境变量配置，不要把模型名写死在代码里。

权威顺序：`docs/COURSE_FACTS.md`（课程硬要求）> `docs/SPEC.md`（做成什么样）> `docs/build/STEP_xx_*.md`（当前步骤怎么做）。发现它们互相矛盾或有错，先告诉我，不要自己挑一个。

## 命令

- 安装依赖：`uv sync`
- 全部测试：`uv run pytest -q`　单个文件：`uv run pytest tests/test_text.py -q`
- 代码检查：`uv run ruff check .`　格式化：`uv run ruff format .`
- 环境自检：`uv run papertrail doctor`
- 参考实现的 golden 用例（移植完成前）：`uv run python reference/test_reference.py`
- 界面：`uv run streamlit run app.py`

## 红线

1. 不读取、不打印、不提交 `.env` 和任何密钥。需要确认密钥是否存在，只能通过 `uv run papertrail doctor`。
2. 不编造。没有跑过的命令不说跑过；没有的数据、引用、测试结果、分数不许造。分清"已实际验证"和"理论上应该可以"。
3. 不静默兜底。真实调用失败就报错并说明原因，不许用假数据、默认值或 mock 冒充成功。mock 和 FakeLLM 只出现在 `tests/`。
4. 不为了让检查通过而跳过、删除、放宽测试或守卫。
5. 花钱要克制。`uv run pytest` 不许产生任何 API 费用。运行会真实调用 OpenAI 的命令前先说预计花费；预计超过 0.50 美元的命令先问我。MVP 阶段花的是我个人的 API 余额，上限见 `.env`；课程发的全队密钥（共 16 美元）现在不要用。
6. 不用脚本或浏览器自动化访问 gptzero.me 网站。GPTZero 只走官方 API 或人工扫描后导入。
7. 不执行 `git push`，不改写 Git 历史，不把仓库设为公开。这些由我确认后自己做。
8. `eval/tasks/heldout/` 是留出集：不许据此调提示词、阈值或代码。打了冻结标签之后，任何会改变系统行为的改动都要先问我。
9. 库的用法以本机安装的版本为准。不确定时读已安装包的源码或官方文档，并参考课程示例代码；不要凭记忆写 LangChain / LangGraph / OpenAI 的 API。
10. 不扩大范围。当前步骤文件没要求的功能不做；想到的改进写进 DEVLOG 的"以后再说"。

## 每个步骤怎么干

1. 读当前步骤文件和它"先读"一栏列出的 SPEC 章节。
2. 先给计划：要建/改哪些文件、每个文件负责什么、怎么验证。等我确认再动手。
3. 实现。小步提交，随时能跑测试。
4. 跑该步骤"验收"里的全部命令，把命令和关键输出原样贴给我。失败就修，不要解释成"应该没问题"。
5. 更新 `docs/DEVLOG.md`；有设计取舍就更新 `docs/DECISIONS.md`；有外部阻塞就更新 `docs/BLOCKERS.md`。
6. `git add` 并提交（不 push）。然后停下，等我做该步骤的"人工验收"。

## 完成的定义

一个步骤算完成，必须同时满足：验收命令全部通过且我看到了输出；`uv run pytest -q` 和 `uv run ruff check .` 通过；DEVLOG 有这一步的记录；工作区干净（已提交）。

## 记录义务（这是队友了解项目的唯一途径，和代码同等重要）

- `docs/DEVLOG.md`：每个步骤一条，按模板写：做了什么、怎么做的、遇到的问题、根因、怎么修的、证据（命令与输出摘要、提交号）、教训、花了多少钱。问题写得越具体越好。
- `docs/DECISIONS.md`：每个偏离 SPEC 或在多个方案中做出的选择一条：背景、选项、决定、理由、影响。
- `docs/BLOCKERS.md`：需要我或队友或外部条件才能解决的事。
- `eval/failures.jsonl`：系统在真实运行中出的每一次错（检索不相关、论断不被支持、修改被守卫拒绝、分数不降反升等），一行一条。评估报告要求至少 10 个逐个分析的失败案例，从第一天开始攒。

## 出问题时

1. 停下，保留原始报错；写出能复现的最小命令。
2. 找根因，并归类：我们的 bug、库的用法不对、外部服务、环境、规范本身有误。
3. 至少想两个修法，按 正确 > 简单 > 省钱 > 快 的顺序选，并说明为什么不选另一个。
4. 修复；确定性逻辑补一条回归测试；重跑该步骤全部验收命令。
5. 写进 DEVLOG。规范有误就改 SPEC 并记 DECISIONS。
6. 同一个问题修了两次还不行：停，写清已知事实和两个候选方案，问我。
7. 外部阻塞（缺密钥、服务不可用、额度用完）：记入 BLOCKERS，把该功能标为待完成，继续做不受影响的部分。

## 约定

- 语言：代码、标识符、注释、docstring、提交信息、README、界面文字用英文；DEVLOG、DECISIONS、BLOCKERS 用中文；和我对话用中文。
- 提交信息按课程 Git 笔记：第一行不超过 50 个字符的摘要；需要时空一行写解决了什么问题、怎么解决的。
- Python 3.12，`uv` 管理一切；不用 `pip install`。新增依赖用 `uv add`，并在 DEVLOG 说明为什么需要。
- 主环境是 Windows + PowerShell：给我的命令要能在 PowerShell 里直接运行；文件读写一律显式 `encoding="utf-8"`；路径用 `pathlib`，不写死绝对路径。
- 模型名、价格、上限只出现在 `src/papertrail/config.py`。
- 所有模型调用走 `papertrail.llm` 网关；所有运行产物走 `papertrail.store`。

## 容易踩的坑

- 中文 Windows 默认编码不是 UTF-8，漏写 `encoding="utf-8"` 会在别人机器上才暴露。
- LangGraph 的 `interrupt()` 恢复时会把所在节点从头重跑，所以该节点里不能有花钱或有副作用的代码。
- Streamlit 每次交互都会从头重跑脚本：图和 checkpointer 要放进 `st.cache_resource`，运行状态靠 `run_id` 从存档恢复。
- Semantic Scholar 没有密钥时经常 429；检索词里的连字符要换成空格。
- 推理模型的输出 token 包含推理 token，成本可能是可见文本的几倍，以账本实测为准。
- `reference/` 是已验证的起点，移植时保持行为不变，先让 golden 用例通过再扩展。
