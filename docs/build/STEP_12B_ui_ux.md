# 步骤 12B：界面的可用性改造

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0（A–E 部分）；P1（F 部分） | 4–5 小时 | 0 美元（用回放和已有运行开发）；验收里一次 quick 真实运行约 0.1–0.2 美元 | 步骤 12、09C、13 |

> 入口文件是 `docs/build/PART2_PLAN.md`。这一步只改界面，不改变任何生成结果，所以冻结之后也可以做：每个提交的信息以 `UI-only:` 开头，并用回放核对示例运行的终稿哈希不变。

## 为什么要做这一步

界面占 15 分，评分标准的原话是 "UX-first; usability matters more than aesthetics"。现场展示要求"先讲用户的使用过程"，问答环节老师还会当场出一个题目让系统跑。

现在的界面功能齐全，但说的是开发者的话。12/04 的截图里能看到的例子：

- 修改方式的选项写着 "O: targeted edits of the linter's findings" 和 "H: humanizer rewrite agent with evidence tools, one session per body section"；
- 复选框写着 "Pick the idea automatically (the --auto rule)"；
- 运行的标题是 `Run 20261204-055302-short-horizon-bitcoin-3496`，旁边有一个值为 "-" 的 "Task"；
- 版本说明是 "strategy O · parent v0 · accepted · written 2026-12-04 05:56 UTC"；
- 被拒的修改显示为 "rejected section:introduction (chain O, round 1): audit:meaning"；
- 评估页写着 "Primary metric (full unit, class_probabilities.ai)" 和 "rule scan_text@v1"；
- 开始页的表单和已完成运行的结果挤在同一页，没有任何地方告诉人"现在到了哪一步、下一步做什么"；
- 人工扫描 14 个文本，要逐个展开、复制、回来填三个数。

## 用户是谁，要完成什么

| 用户 | 要完成的事 | 最怕什么 |
|---|---|---|
| 第一次用的研究生 | 给一个方向，拿到一份每句都有出处的初稿，看懂它被改了什么，下载 | 看不懂术语；不知道要等多久、花多少钱 |
| 现场出题的老师 | 说一个题目，三四分钟内看到进度和结果 | 页面像卡死；出错了没有解释 |
| 做扫描的队友 | 把十几个文本逐个扫完并录入，不出错 | 录错单元；截图放错地方 |

## 原则

1. 说人话。内部编号和文件名收进 "Details"，不出现在第一眼看到的地方。
2. 一屏一个主要动作，主要按钮只有一个。
3. 任何时候都能看到：系统在做什么、已经用了多久、大概还要多久、花了多少钱。
4. 结论在前，细节可展开。
5. 不只靠颜色传达信息：改动同时用底色和下划线或删除线，状态同时用符号和文字。
6. 出错时给三样东西：发生了什么、为什么、你现在可以怎么做。

## 做什么

### A. 用词

界面文字是英文。下表左列是现在的写法，右列是改成的写法。原因编码的全集以代码为准，不要把下表当作全集；遇到没有对应文案的编码，直接显示原编码，不许吞掉。

| 现在 | 改成 |
|---|---|
| Research（页名） | Start |
| Runs & Export（页名） | History & export |
| Second half: how the draft is revised | How should the draft be revised? |
| O: targeted edits of the linter's findings | Targeted edits: fix only the flagged phrases. Fast; changes little. |
| H: humanizer rewrite agent with evidence tools… | Humanizer agent: rewrites each section and may add cited details. Slower. |
| （新增 R） | Full rewrite: rewrites every paragraph from its claims, guided by human-written examples. |
| Pick the idea automatically (the --auto rule) | Let PaperTrail pick the idea for me |
| Start run | Start drafting |
| Continue from the breakpoint | Resume this paper |
| Continue and choose the idea yourself | Resume and let me choose the idea |
| Run 20261204-…-3496（大标题） | 论文题目；还没有题目时用研究方向。运行编号放在下面的小字里，带复制按钮 |
| v0 | First draft (checked) |
| O-v1: chain O, round 1 (final of its chain) | Targeted edits, round 1 (final) |
| H-v1、R-v2、human-v3、G 链的版本 | Humanizer agent, round 1；Full rewrite, round 2；Your edit 3；Generic rewrite (control), round k |
| strategy O · parent v0 · accepted · written … UTC | Based on: First draft · Accepted · 本地时间 · 词数 |
| Read and check citations | Read & check sources |
| Compare versions | What changed |
| Style diagnostics | AI-style score |
| Edit a paragraph | Edit it yourself |
| style diagnostics (density per 1,000 words) | AI-style score: flagged patterns per 1,000 words. Lower is better. This is our own diagnostic, not an AI detector. |
| Units to scan | Texts to scan |
| Primary metric (full unit, class_probabilities.ai) | Main result: GPTZero's AI probability for the whole paper |

拒绝原因和停止原因改成句子，例如：

| 编码 | 文案 |
|---|---|
| 数字守卫 | A number or unit was changed or dropped. |
| 引用守卫 | A citation was moved, dropped or added. |
| 术语守卫 | A protected term was changed. |
| 长度守卫 | The length changed too much. |
| 语病守卫 | Possible grammar slip. |
| 可读性守卫 | The reading level shifted too much. |
| 计划写成已做 | Planned work was described as done. |
| `no_gain` | The AI-style score did not improve. |
| 审计：意思 | The meaning changed. |
| 审计：引用 | A citation no longer supports its sentence. |
| 审计：通顺 | Awkward wording. |
| `plateau` | Stopped: improvement fell below 3%. |
| `max_rounds` | Stopped: round limit reached. |
| `no_accepted_changes` | Stopped: no edit passed the checks. |
| `no_work_items` | Stopped: nothing left to fix. |

把映射集中放在一个模块里，其他地方不许再拼接原始编码。

### B. 进度条：现在到哪一步

选中一篇论文时，每个页面顶部都有同一条五步进度条，用列布局和页面链接实现，不引入自定义前端组件：

```text
 ✓ 1 Brief     ✓ 2 Papers & idea     ● 3 First draft     ○ 4 Revision     ○ 5 Evaluation & export
 Next: the first draft is being written (about 1 min left).
```

每一步有五种状态，都用"符号加文字"表示：已完成 ✓、进行中 ●、等你操作 !、未开始 ○、失败 ✕。点已完成的步骤跳到对应页面。进度条下面一句话说明下一步，需要人操作时带一个主要按钮（例如 "Choose an idea"、"Read the draft"、"See what changed"）。状态从运行存档计算，刷新页面后不变。

### C. 各页的改动

**C1. Start 页分两种状态。** 没有选中论文时显示表单；选中论文时先显示这篇论文的状态，表单收进折叠区 "Start another paper"。

```text
Start a paper
Try an example:  [Bitcoin forecasting]  [Hard case: an idea that already exists]  [Not Bitcoin: RAG citations]

Research area *            [                                                    ]
Your own idea (optional)   [                                                    ]
▸ More options: venue ICAIF · papers from 2018 · 2 constraints

Depth       (•) Quick: usually about 3–4 min and $0.10–0.20    ( ) Full: up to 10 min and $0.60
Revision    (•) <冻结时选定的那条> (recommended)   ( ) …   ( ) …
[ ] Let PaperTrail pick the idea for me

What happens next: find papers → propose 3 ideas (you choose) → write a checked first draft → revise → show the evidence
[ Check my brief ]                                            [ Start drafting ]
```

时间和花费的说法必须有出处：有同模式的历史运行时显示它们的中位数并注明 "based on N past runs"；没有时只显示配置里的上限。不许写死一个好看的数字。

**C2. 进行中。** 阶段名用人话（Finding papers、Reading and extracting evidence、Proposing ideas、Waiting for you: choose an idea、Planning the paper、Writing、Checking every cited sentence、Revising、Finishing），每个阶段显示已用时间；当前阶段多一行正在做的事（例如正在检索的词）。固定一行提示 "You can leave this page. The paper keeps its place." 外部服务限流时用人话说明正在重试第几次、之后会改用哪个来源。

**C3. 选想法。** 每张卡片：标题、一句话、新在哪里、最接近的已有工作（带链接）、"How defensible is it? 4/5" 配一句解释、风险标签（例如 "May already exist"）。自动规则会选的那张标 "Suggested" 并写明理由。按钮是 "Use this idea"；不能选的卡片写明原因。

**C4. Draft & Revise 页顶部加一张总结卡，** 所有数字取自存档：

```text
<论文题目>
First draft: 1,890 words · 13 cited sentences checked against their sources (11 supported, 2 partly)
Revision (Full rewrite, 2 rounds): 48 of 70 sentences rewritten · AI-style score 7.9 → 5.2
Checks on accepted edits: numbers kept ✓  citations kept ✓  meaning check passed ✓ · 6 edits rejected (see why)
```

- **Read & check sources**：引用标记显示成编号链接而不是 `[@S01]`；句子编号按钮的说明改成 "Show the evidence for sentence n"；右侧出处面板先给来源题名（链接）、年份、原文引句、支持程度，内部编号收进 Details。
- **What changed**：最上面是每轮分数的折线图，标出每轮的数值和停止原因，这是课程要的"分数逐轮改善"，要一眼看到。下面是对比，提供 "Side by side" 和 "Inline" 两种视图；并排视图按段落配对，改动的词加底色，新增加下划线，删除加删除线。筛选："All / Changed only / Rejected edits"。被拒的修改用句子说明原因，候选原文可展开。每个段落有一个 "Copy this before/after as Markdown" 按钮，报告里的并排例子从这里取。agent 的工具调用轨迹收进这一页的 Details。
- **AI-style score**：六类症状用课程的叫法（Empty scaffolding、Hedge stacking、Rule of three、Promotional adjectives、Symmetrical paragraphs、Contentless transitions），修改前后各一组条形，附被标出的原文例子和那句"这不是 AI 检测器"的说明。
- **Edit it yourself**：守卫和审计的结果用句子说明。有论断卡时显示在编辑框旁边，方便照着论断重写。

**C5. Evaluation 页改成先结论、后操作。**

```text
What an outside detector says
GPTZero, whole paper:   First draft  100% AI   →   Revised  99% AI      scanned 9 Dec · manual · screenshot ✓
[每节修改前后的条形图，标词数]
A detector score is one signal, not a verdict. Short sections give unstable scores.

Scan the texts                                              3 of 14 done      [ Continue scanning ]
Compared with a plain model (baseline)                      有评估结果时显示表格；没有时说明它是什么、还没跑
What readers said                                           有读者研究结果时显示；没有时同上
```

结论那一行不用红绿表达好坏：分数没降也照实显示。

**扫描向导**一次只处理一个文本：

```text
Text 4 of 14 · First draft · Introduction · 364 words                         [ Copy text ]
1. Paste it into GPTZero in your browser.   2. Type the three numbers.   3. Drop the screenshot here.
AI [   ] %    Mixed [   ] %    Human [   ] %        Screenshot [ drag & drop ]        Scan date [ today ]
[ Save and next ]    [ Skip for now ]
```

截图用上传控件接收，按现有命名规则存到 `eval/gptzero/<run_id>/`，不让人手打路径。校验沿用现有规则（三个数之和、日期、文本哈希）。文本与另一个单元完全相同时自动跳过并说明。向导只是现有导入逻辑的另一种操作方式，不新增打分途径，不访问 gptzero.me。

**C6. History & export。** 列表按论文题目、日期、状态、修改方式（人话）、花费、耗时显示，可搜索；每行三个动作：Open、Replay、Download。回放的说明写清楚"这是重放存档，不调用模型，不花钱"。

**C7. 全局。** 没有 API 密钥时顶部提示 "No API key found. You can still replay the example papers." 并给按钮。时间显示本地时间，UTC 收进 Details。按钮用动词开头。空状态都有一句说明和一个可点的下一步。

### D. 不做的事

不加流水线功能；不做主题换肤；不写自定义前端组件；不做公网部署；不改任何提示词、阈值、守卫。

### E. 可用性测试（进文档，是这 15 分的证据）

找两位没用过这个界面的队友，每人 10 分钟，不给提示，记录每项是否完成、用时、卡在哪里：

1. 用一个示例开始一篇论文；
2. 选一个想法；
3. 找到某个带引用的句子的原文出处；
4. 说出修改改了多少句，以及某一处修改为什么被拒；
5. 录入一次 GPTZero 扫描并附截图（用测试图片）；
6. 下载论文。

把结果表写进 DEVLOG，修掉最严重的三个问题，再让其中一位重做被卡住的任务。Documentation.pdf 的界面一节用这张表。

### F. P1（有余力才做）

并排视图的导出按钮直接生成报告用的 Markdown 片段文件；History 页的花费汇总图；键盘快捷键。

## 给 Claude Code 的提示词

```text
读 docs/build/STEP_12B_ui_ux.md、docs/SPEC.md 第 12 节、src/papertrail/ui/ 下的全部文件和 tests/ 里的界面测试。这一步只改界面：不改流水线、提示词、阈值和守卫。先给我计划：A 部分的映射模块放在哪里、B 的进度条怎么从存档算状态、C 的每一项改哪些文件、哪些现有测试要改、新增哪些测试。等我确认后按 A → B → C4 → C5 → C1–C3 → C6–C7 的顺序做，每完成一部分提交一次，提交信息以 "UI-only:" 开头。开发时只用回放和已有运行，不产生 API 费用。
```

## 验收

```powershell
uv run pytest -q
uv run ruff check .
uv run streamlit run app.py
```

1. 界面测试全部通过。新增的测试覆盖：进度条的五种状态（用示例运行和构造的存档）；代码里能出现的每个原因编码都有文案或原样显示；扫描向导保存一次带截图的人工扫描并前进到下一个文本；Start 页两种状态的切换。
2. 用回放打开两个示例运行，第一屏（不展开 Details）不出现这些字样：`--auto`、`breakpoint`、`chain`、`scan_text@`、`class_probabilities`、`report.json`，以及 `O-v1` 这类原始版本号。能自动检查的写成测试，不能的列成人工检查清单并逐项打勾。
3. 冻结之后做这一步时：示例运行回放得到的终稿哈希与改造前相同。
4. 一次 quick 真实运行从开始到下载全程走通；运行前先报预计花费。
5. E 部分的可用性测试做完，结果表在 DEVLOG 里。
6. 六张截图交给顾问：开始页、进行中、选想法、阅读与出处、改了什么、评估页。

## 人工验收

让一位没参加过可用性测试的队友，不给任何说明，在 5 分钟内从示例开始走到"看懂改了什么"。走不通的地方记下来再改。

## 常见问题与最优处理

| 现象 | 处理 |
|---|---|
| 改了标签后大量界面测试失败 | 测试应该按键或常量找控件，而不是按文案；顺手改成按常量 |
| 进度条在每次交互后闪烁或变慢 | 状态计算放进带缓存的函数，键是 run_id 加存档的修改时间 |
| 时间和花费的估计没有历史数据 | 只显示配置上限，不编数字 |
| 并排视图在窄屏上挤 | 窄于某个宽度时自动退回 Inline 视图 |
| 上传的截图不是图片或太大 | 沿用现有校验，用句子说明原因和下一步 |

## 要记录什么

DEVLOG：改了哪些文案和布局、可用性测试的结果表、修掉的问题、没修的问题和原因。DECISIONS：页名和进度条五步的划分、为什么不做自定义组件、估计值的出处规则。
