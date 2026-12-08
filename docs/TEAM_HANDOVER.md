# 任务清单（TEAM_HANDOVER）

> 数据截至 2026-12-08。这一页只讲还要做什么、怎么做。项目是什么、现在的结果，见 `TEAM_OVERVIEW.md`；实现和数据，见 `TEAM_TECHNICAL_BRIEF.md`。
>
> **要当"人类读者研究"读者的人**：读者必须没看过系统的任何输出。下面标 ★ 的事要看系统输出，做了就不能再当读者，除非先交回自己的答卷。在那之前不要打开 `runs/`、`examples/runs/`、`eval/results/`，不要看系统演示。

## 1. 开工前要知道的

1. 仓库：<https://github.com/Y-jerryg/papertrail>（已公开）。要提交代码的人把 GitHub 用户名发给组长，加为协作者。
2. `runs/`、`cache/`、`ledger/` 不在仓库里。出评估报告、给读者出题、在界面里看开发集的稿子都要读 `runs/`：在组长的机器上做，或请组长把 `runs/` 打包另传。
3. 新克隆的仓库要先建一个空的 `build` 目录，否则测试起不来（已知问题，还没修）。
4. 界面启动时如果报端口不可用，在命令后面加 `--server.port 8501`。
5. 真实运行要花钱，用自己的 OpenAI 密钥。课程发的全队密钥（共 16 美元）还没用过，用之前先在群里说。
6. 密钥只放在自己的 `.env` 里，不提交、不发群。推送前的密钥检查 `scripts/check_secrets.py` 由组长做（只有手上有 `.env` 的人能查真实的值）。
7. 用 Claude Code 干活：先让它读 `CLAUDE.md`。
8. 冻结之后只允许两类提交：不改变任何生成结果的界面改动（提交信息以 `UI-only:` 开头），以及评估数据、报告和文档。`eval/tasks/heldout/` 是留出集，不许据此调提示词、阈值或代码。

## 2. 要做的事

"组长"指仓库、密钥和冻结标签的持有人。"任何组员"指能跑命令的人。

### 冻结之前

| # | 事 | 谁能做 |
|---|---|---|
| 1 | 确认或否决审计编号解析的修复（DECISIONS D-105）。否决会让默认策略的结论重新打开 | 组长 |
| 2 | ★ 人工抽查被接受的修改：填 `eval/results/dev/audit/edits_sample.csv` 里 O 的 11 行，再跑 `uv run papertrail eval audit-import --split dev` | 组长，或组长指定的一位 |
| 3 | 决定冻结前改不改已知缺陷（策略 R 的四个问题 B-021 到 B-024、上半场的三个缺口、测试临时目录 B-019）。不改的在报告里写明 | 组长决定 |
| 4 | 定 GPTZero 怎么扫：唯一的 API 密钥在组长机器上。同一个比较里不能混用 API 和人工扫描 | 组长和小组 |
| 5 | 定版与冻结：在 `eval/PREREGISTRATION.md` 第 2 节写上 `selected_arm:` 和 `heldout_arms:` 两行，把默认策略改成选定的臂，打 `v1.0-freeze` 标签 | 组长 |

### 评估

| # | 事 | 谁能做 |
|---|---|---|
| 6 | 写 5 个留出任务（3 个比特币相关、2 个其他方向，至少 2 个带自己的想法；模板 `eval/tasks/BRIEF_TEMPLATE.yaml`）。冻结后才交，评估跑完前不要提交进公开仓库 | 没看过系统输出的组员 |
| 7 | ★ 留出集评估：`uv run papertrail eval run --split heldout`，GPTZero 扫描（含演示任务的**分节**扫描，这是课程硬性要求、目前没有数据），`uv run papertrail eval report --split heldout`。做法见 `docs/build/STEP_15_heldout_eval.md` | 任何组员，在有 `runs/` 的机器上 |
| 8 | 人类读者研究：补人类参考段落（要求见 `eval/human_refs/README.md`，现在不够出题）；★ `uv run papertrail study build` 出题；找至少 3 位没看过系统输出的读者；回收后 `uv run papertrail study score` | 段落和读者：组员；出题：有 `runs/` 的人 |
| 9 | ★ 人工复核基线的 46 条参考文献（`eval/results/dev/baseline_citations/*.csv`）和 50 句支持度抽查（`eval/results/dev/audit/support_sample.csv`） | 任何组员 |
| 10 | ★ 真人亲手改写一篇（演示任务的终稿，在界面的编辑页里改），再扫全文和被改的那一节。这是唯一还没试过、有理由指望 GPTZero 下降的做法。规则：数字、引用、术语不动，意思不变，不借助任何 AI 工具 | 任何组员 |
| 11 | ★ 从 `eval/failures.jsonl`（635 条）里挑至少 10 条逐个分析；候选在 `eval/results/dev/failure_candidates.md` | 任何组员 |

### 界面和交付

| # | 事 | 谁能做 |
|---|---|---|
| 12 | ★ 在浏览器里把界面过一遍；两位没用过的组员各做 6 项可用性任务；截 6 张图。清单在 `docs/build/STEP_12B_ui_ux.md`。开始页的时间和花费估计偏低，演示前要修 | 组员 |
| 13 | 更新 `README.md`（还写着"建设中"，没有策略 R 和评估命令） | 任何组员 |
| 14 | ★ 幻灯片和备用演示视频。第 1 页要有组号、成员和学号、仓库链接、demo 链接。"demo 链接"指什么老师还没答复，稳妥做法是给演示视频的链接加仓库里的回放说明 | 组员 |
| 15 | ★ 彩排和发言分工，每个人都必须发言。见 `docs/build/STEP_17_rehearsal.md` | 全队 |
| 16 | ★ 交付文件：Evaluation.pdf、Documentation.pdf（最多 15 页）、Readme.pdf、Video.mp4（最长 5 分钟）、Slide、Teams.pdf；干净检出验证；打包 `GroupNN.zip`。见 `docs/build/STEP_16_deliverables.md` | 全队 |
| 17 | 查清组号 NN；`docs/COURSE_FACTS.md` 第 9 节里要向老师确认的问题 | 组长和小组 |

## 3. 课程的硬性截止时间（新加坡时间）

| 时间 | 事 |
|---|---|
| 12/09（周三）23:59 | 个人的 Kaggle 作业 |
| **12/10（周四）17:00** | 上传 `Presentation_GroupNN.pptx` 或 `.pdf`，以及 `Presentation_GroupNN.mp4`（备用演示视频，最长 4 分钟）；第 1 页的链接要能打开 |
| **12/11（周五）18:30** | 现场展示，每队 15 分钟；每位成员都要发言 |
| **12/13（周日）23:59** | 提交 `GroupNN.zip`（恰好 6 个文件） |

文件名里的 NN 是两位数的组号，大小写必须完全一致。读者研究的答卷要在读者本人开始接触系统输出（做幻灯片、彩排）之前交回。
