# 步骤 09C：策略 R（按论断整段重写）、冻结前的小修复、平台期实验开关

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 3–4 小时 | 约 0.3–0.5 美元（两次真实验收运行；这是估计，以账本为准） | 步骤 09、09B、12；`eval/human_refs/calib/` 里至少 6 段人类范例（没有也能先做到单元测试通过） |

> 入口文件是 `docs/build/PART2_PLAN.md`。本步骤在冻结标签之前完成。

## 为什么要做这一步

2026-12-07 核对运行存档和提示词后确认了三件事：

1. **策略 O 按设计就只改被点名的地方。** `revise_targeted_block` 的原文是 "Fix only those and leave everything else word for word"，守卫还要求没被点名的句子至少一半原样保留。演示运行里 5 个工作项只接受了 1 个。
2. **策略 H 一有疑点就整节回滚。** 包装规则第 5 条不许改动任何已有论断，审计提示词写着 "Be strict"。12/04 的新题目运行里 5 节回滚了 3 节，70 句只改了 5 句。
3. **策略 G 会整节重写，但没有约束也没有择优。** DEV-01 的 full 运行里它把风格密度从 6.90 改差到 8.43。

三条臂都没有做到"把全文真的改写一遍，同时保住内容"。策略 R 补的就是这个位置：G 的覆盖面，加 O 的硬约束，加人类范例，加多候选择优。SPEC §9 里原来列为 P2 的 S4（范例引导）并入 R。

要事先说清楚的预期（依据见 `docs/research/ai-detection-evasion-review.md`）：公开研究显示，用指令模型改写同类模型的文字，对当前版本的 GPTZero 基本无效。所以 R 的目的不是降 GPTZero，而是：让改写真实发生；让我们自己的风格指标和读者研究有可比较的对象；作为课程原话 "show the plateau, and go further" 里往前走的一级。R 对 GPTZero 有没有作用由实验 E1、E2 实测，结果是什么就报告什么。

## 先读

- `docs/SPEC.md` §7（工具）、§9（风格循环）、§10（GPTZero）
- `docs/PROMPTS_V1.md` §13–§16
- `src/papertrail/nodes/revision.py`、`nodes/style_loop.py`、`tools/quality.py`、`tools/style_lint.py`
- `docs/DECISIONS.md` D-061 到 D-072
- `eval/human_refs/README.md`

## 做什么

### A. 冻结前的小修复（每项单独提交，各带回归测试）

| 编号 | 问题 | 做法 |
|---|---|---|
| A1 | 语病守卫把 "depends on on-chain metrics" 判成叠词（`DOUBLED_WORD_RE` 在连字符前也算词边界）。运行 `…-b801` 里因此拒绝了一个候选 | 第二个词后面紧跟连字符时不算叠词。测试里同时要有仍然被拒的例子（"on on the chain"），证明这是修误报而不是放宽守卫 |
| A2 | 12/04 约定"等通知再做"的第二次提交：`stage_failed` 的失败记录、严重度、证据文件、对运行 `…-b542` 的回填 | 现在做 |
| A3 | v0 正文里普通名词短语被写成首字母大写，例如运行 `…-3496` 的 Introduction 第三段："the Technical-Only Baseline and the Mixed-Feature Model … Public Microstructure Features and On-Chain Metrics" | 先定位根因（plan 给出的受保护术语按标题写法给出，还是写作提示词的问题），按 正确 > 简单 的顺序选修法。改前改后在 DEV-01 上各出一份 v0，把同一段的对比贴进 DEVLOG。专有名词和缩写不受影响 |
| A4 | B-015：plan 提示词里"每节 4–8 条"与"最接近的工作逐篇写一对论断"冲突 | 采用 BLOCKERS 里已记录的方案中改动最小的一个，记 DECISIONS。改后 DEV-01 的 plan 一次通过、没有重试 |
| A5 | B-016：结构化回答的键按字母序生成 | 冻结前**不改**：schema 是缓存键的一部分，改了会让所有结构化调用的缓存失效，并改变已经验证过的行为。记为已知局限。新 schema 的字段命名不必迁就字母序 |

### B. 人类范例

R 要给写作模型看两段真人写的同类段落。材料按 `eval/human_refs/README.md` 收集，R 只读 `eval/human_refs/calib/`，并且只用 `MANIFEST.csv` 里许可允许再分发的段落：仓库公开后，评分人从干净检出运行时必须带着它们。`study/` 的段落留给读者研究和 GPTZero 校准扫描，R 不许读。

- 最低要求：`introduction`、`related_work`、`methodology` 三类各至少 2 段，来自至少 3 篇论文。不够时 R 报错并说明缺哪一类几段，不许退回"无范例模式"（红线 3）。
- 章节到范例类别：abstract、introduction、conclusion 用 `introduction`；related_work 用 `related_work`；methodology、experiments 用 `methodology`。
- 选取是确定性的：对 `run_id + section + 段落序号 + 轮次 + 候选批次` 取哈希，在同类别里选 2 段。候选记录里存范例的编号（如 H003、H011），不存原文。
- 从 `MANIFEST.csv` 生成 `eval/human_refs/ATTRIBUTION.md`（题名、作者、年份、DOI、许可），README 引用它。CC BY 要求署名。

已核对题名和 DOI 的候选论文（都发表于 2022 年 11 月之前；许可仍要在文章页面逐篇确认并照抄进清单）：

| 论文 | 出处 | DOI |
|---|---|---|
| Alessandretti, ElBahrawy, Aiello, Baronchelli, "Anticipating Cryptocurrency Prices Using Machine Learning" | Complexity, 2018 | 10.1155/2018/8983590 |
| Sebastião, Godinho, "Forecasting and trading cryptocurrencies with machine learning under changing market conditions" | Financial Innovation, 2021 | 10.1186/s40854-020-00217-x |
| Valencia, Gómez-Espinosa, Valdés-Aguirre, "Price Movement Prediction of Cryptocurrencies Using Sentiment Analysis and Machine Learning" | Entropy 21(6):589, 2019 | 10.3390/e21060589 |
| Ji, Kim, Im, "A Comparative Study of Bitcoin Price Prediction Using Deep Learning" | Mathematics 7(10):898, 2019 | 10.3390/math7100898 |
| Dutta, Kumar, Basu, "A Gated Recurrent Unit Approach to Bitcoin Price Prediction" | Journal of Risk and Financial Management 13(2):23, 2020 | 10.3390/jrfm13020023 |

这一部分的收集是人工活（复制段落、核对许可），由用户或队友完成，Claude Code 只做校验工具：`MANIFEST.csv` 的列齐全、每个文件存在且是 UTF-8、词数在 80–200、`calib` 与 `study` 不重叠。

### C. 策略 R 的算法

链名 `R`，版本号 `R-v1`、`R-v2`，目录布局与 O 链相同（D-061）。一轮的步骤：

1. **工作项。** 第 1 轮：六节的每一个段落。第 2 轮起：当前已接受版本里仍有加权风格发现的段落，加上上一轮没有任何候选通过的段落。
2. **论断卡。** 每节一次 `judge` 调用（提示词 `reauthor_cards`），把该节每个段落的每一句压成一张卡：论断、引用标记、数字、状态、确定程度。代码复核：卡数等于句数；每句的引用标记集合与原句一致；原段出现的数字都在卡上。复核不过，重试一次；仍不过，该段保持原文，记失败 `cards_mismatch`。
3. **写候选。** 每段一次 `writer` 调用（提示词 `reauthor_write`，结构化输出，恰好 3 个候选）。写作模型看到的是：节名、段落位置、前一段和后一段的一句话要点、论断卡、两段人类范例、硬约束。它**看不到旧句子**，这是有意的：要打断"照着原句微调"。第 2 轮起另给一个"上次被指出的问题"清单（linter 的发现或上轮被拒的原因）。
4. **确定性检查**，逐个候选，全部沿用现有函数：
   - 格式：仍是一个段落，无列表、标题、段内换行；
   - `check_quality` 严格模式，对照**原段**：数字、引用键、未知引用、无出处数字、受保护术语、计划写成已做、长度 0.75–1.30、unicode、语病、可读性变化不超过 3 个年级；
   - `verify_citations` 逐句复查：比原段多出错误或警告即拒；
   - 新增 `exemplar_overlap`：候选与给它看的任一范例有 6 个连续词相同（小写、去标点后比较）即拒。
5. **排序与贪心放回。** 同一节内按段落顺序处理。对通过第 4 步的候选，把它放回当前节文本（已接受的前序段落保持在位），计算该节的加权问题数；加权问题数比放回前高的候选淘汰。剩下的按加权问题数从低到高排，同分取先生成的。长度由长度守卫管。（2026-12-08 修订，顾问指令 S-004：原文按"加权风格密度"淘汰和排序，真实运行里更短的候选因为同样的发现除以更少的词而被系统性淘汰。节密度仍然记录，不参与判定。）
6. **审计。** 每节一次批量 `judge` 调用（提示词 `reauthor_audit`），审每段排在第一的候选；不通过的段落再审排第二的，每段最多审 2 个。五项里任一项为 false 即拒。
7. **接受与成版。** 按段落接受。至少一段被接受、且全文的加权问题数不高于上一版，新版本记为已接受；D 照常记录和报告。（2026-12-08 修订，顾问指令 S-005：原文是"全文 D 不高于上一版"。开发集上 DEV-01 接受了 12/16 段、加权问题数 21.5→21.0、词数少了 107，D 反而从 10.59 升到 10.91，整版作废。这是看到开发集结果之后、冻结之前对新臂 R 的规则修改，DECISIONS D-108。下文"全文 D 仍然升高"相应读作"全文加权问题数仍然升高"；第 8 步的 3% 增益仍按 D 计。）没有任何段落被接受，停，原因 `no_accepted_changes`。贪心放回之后全文 D 仍然升高的，这一版记为未接受，停，原因 `plateau`，并登记一条失败案例。
8. **是否继续。** D 的降幅不到 3%（`REVISION_MIN_GAIN`）时停，原因 `plateau`，但这一版保持已接受。到轮数上限停，原因 `max_rounds`。没有工作项停，原因 `no_work_items`。

参数集中放在 `config.py`：候选数 3、每段审计上限 2、默认轮数 2（实验可到 5）、并发沿用 `REVISION_MAX_WORKERS`。花费走网关和现有的单次运行上限，超上限照 §6 让链失败并可续跑。

每个版本额外记录**改写比例**：新版本里与 v0 任何一句都不相同（规范化空白后比较）的句子数，除以新版本句子总数。它只用于报告，不参与任何接受判定。

### D. 提示词原文

三份提示词照抄进 `docs/PROMPTS_V1.md`（建议编号 16b、16c、16d）和 `src/papertrail/prompts/`，版本从 v1 起。真实运行后如需修改，升版本号并在 DEVLOG 写明改了什么、哪个指标怎么变了。

> **2026-12-08 修订（顾问指令 S-004）。** 首次真实运行之后三份提示词都升到了 v2，现行文本在 `src/papertrail/prompts/` 和 `docs/PROMPTS_V1.md` 16b–16d，下面保留的是 v1 原文。改动：`reauthor_cards` 的 claim 由"at most 30 words"改为不超过原句长度、保留每个限定语和列举项；`reauthor_write` 的硬约束加一句 our_plan 的卡必须用将来时或计划的说法；`reauthor_audit` 的 certainty_preserved 加上逐句核对时态和情态。代码一侧：写作提示词里的词数区间取 0.95–1.20（守卫仍是 0.75–1.30）；论断卡的复核多两条（受保护术语和缩写必须在卡上；our_plan 的卡 certainty 不能是 states）。

**`reauthor_cards`**（角色 judge，结构化输出，每节一次）

```text
You are preparing paragraphs of a research paper draft for rewriting. Turn each paragraph into claim cards, one card per sentence, in the order of the sentences. A card is a short note of what the sentence states, not a rewritten sentence.

Section: {section}

Paragraphs (each with its id):
{paragraphs}

For each paragraph return its id and its cards. For each sentence return one card with:
- n: the sentence number within the paragraph, starting at 1.
- claim: what the sentence states, as a terse note of at most 30 words. Keep every technical term, name, dataset, method and quantity exactly as written. Leave out connectives, emphasis and filler such as "Furthermore", "It is important to note" or "plays a crucial role".
- cite: the citation markers attached to this sentence, exactly as written, for example "[@S03]" or "[@S03; @S07]". An empty string if it has none.
- numbers: every number, with its unit, that appears in the sentence, exactly as written. An empty list if there is none.
- status: one of "prior_work" (reports what a cited paper did or found), "background" (general context), "our_plan" (what this paper proposes or plans to do; nothing has been run), "our_position" (how this paper relates to or differs from prior work), "limitation" (a limit, risk or open question).
- certainty: the strength the sentence itself uses: "states", "suggests", "may" or "planned".

Do not merge or split sentences. Do not add anything a sentence does not say. Do not drop a qualifier that limits a claim, such as "at the daily horizon", "in one study" or "on public data".
```

**`reauthor_write`**（角色 writer，结构化输出：恰好 3 个候选，每段一次）

```text
You are writing one paragraph of a research paper from notes. The notes are claim cards: each card is one thing the paragraph must say. Write the paragraph the way a careful human researcher in this field would write it. You are not shown any earlier wording, and you should not try to guess it.

Section: {section}. This is paragraph {index} of {count} in the section.
The paragraph before it is about: {prev_gist}
The paragraph after it is about: {next_gist}

Claim cards:
{cards}

Two paragraphs written by human researchers follow. They show rhythm and register only.
<example_1>
{exemplar_1}
</example_1>
<example_2>
{exemplar_2}
</example_2>
Take nothing from the examples except how they are written: no facts, terms, names, numbers or citations, and no run of six or more consecutive words.

Hard constraints
- State every card exactly once. Do not leave a card out. Do not add facts, examples, results, numbers or citations that are not on a card.
- Keep each card's certainty and status. "may" stays "may", "suggests" stays "suggests", and planned work stays planned: never describe it as done or as having results.
- Keep every number and unit exactly as written on its card: {numbers}
- Each citation marker on a card goes at the end of the sentence that states that card, right before the sentence's final punctuation, exactly as written. Allowed markers: {cite_markers}. No other marker anywhere.
- Keep these terms unchanged: {protected_terms}
- One paragraph: no lists, no headings, no line breaks. Between {min_words} and {max_words} words.
- No typos, no unusual characters, no first person singular, no question addressed to the reader.

How it should read
- You may merge two cards into one sentence, split one card over two sentences, and change the order of cards where the logic allows it. Do not write one sentence per card in card order.
- Vary sentence length and sentence openings the way the examples do. Do not start two sentences in a row with the same word.
- Say things plainly. No scene-setting opener about a fast-moving field. No "It is important to note". No "Furthermore", "Moreover" or "Additionally" at the start of a sentence. No stacked hedges such as "may potentially suggest". No promotional adjectives. No list of three unless the cards contain exactly those three things.
{avoid_block}

Return three candidate paragraphs. They must differ from each other in sentence boundaries, and in the order of the cards where the order is free.
```

`{avoid_block}` 在第 1 轮为空；第 2 轮起是一行 "An earlier attempt at this paragraph was flagged for the following. Avoid it." 加上逐条的问题（linter 的规则名与命中文本，或上轮守卫、审计的拒绝原因）。

**`reauthor_audit`**（角色 judge，结构化输出，每节一次批量）

```text
You are checking rewritten paragraphs of a research paper against the original paragraphs and their claim cards. The rewriter was allowed to change wording, sentence boundaries and the order of statements. It was not allowed to change what a paragraph says.

Section: {section}

{items}

Each item has an id, the original paragraph, its claim cards and the rewrite. For each item return:
- id
- claims_present: false if any card's claim is missing from the rewrite or now says something different: a fact, a number, the direction of a comparison, or a limiting qualifier.
- certainty_preserved: false if the rewrite states anything more strongly or more weakly than the original does, or describes planned work as done or as having results.
- no_new_content: false if the rewrite states a fact, example, result, number or citation that is not in the original.
- citation_attachment_ok: false if a citation marker now sits on a statement that it did not support in the original.
- fluency_ok: false if the rewrite has a grammatical error, a typo, or wording a careful academic reader would find odd.
- issues: one entry for each false answer, naming the problem and the card numbers concerned; empty if every answer is true.

Rewording, merging, splitting and reordering are fine when every claim stays the same. Be strict: when you are unsure whether a claim or a citation changed, answer false and name the doubt in issues.
```

### E. 接入

- `revise --strategy R`（`--rounds` 1–5，缺省 2）；`run --strategy R`；`config.STYLE_STRATEGIES` 加入 `R`。
- 界面 Research 页的修改方式多一个选项。本步骤只加到能用，文案和布局在步骤 12B 统一处理。
- `finalize`、`scan`、回放、Draft & Revise 的对比页对 R 链不应需要特判（记录格式与 O 相同）。逐个验证，哪里需要改就改并补测试。

### F. `revise --keep-going`（只给实验用）

平台期实验要看"反复让模型改得像人"时分数怎么走。现在的规则是分数没改善就停，所以 G 在 DEV-01 上只有一个数据点。加一个开关：

- 带 `--keep-going` 时，链不因 `plateau` 停止，也不因某一版没达到增益规则而停止：最新一版无论是否达标，都作为下一轮的输入；每一版仍然照规则记录是否达标。
- 仍然停止的情况：到 `--rounds`；`no_work_items`；`no_accepted_changes`（输入没变，再跑没有信息）；错误。
- `loop_report.json` 记 `keep_going: true`；`final_version_id` 仍然指向最后一个**达标**的版本，这样 `scan` 和报告里的"终稿"含义不变。
- 流水线（`run`、界面）永远不用这个开关；策略 H 不支持它。
- 不带这个开关时，行为必须与现在完全一致（回归测试：同一输入的 `loop_report.json` 逐字段相同）。

### G. 存档

在 O 链已有的文件之外，R 链另存：

- `chains/R/cards/r<k>/<section>.json`：论断卡和复核结果；
- `chains/R/candidates/r<k>/<段落编号>.json`：三个候选、各自每一项检查的结果、放回后的节密度、是否送审、审计结论、用了哪两段范例；
- `chains/R/audit/reauthor_r<k>.json`；
- `loop_report.json` 每轮多三个数：候选总数、通过确定性检查的候选数、改写比例。

被拒绝的候选全部留档，并按现有格式写入 `eval/failures.jsonl`（stage `style_loop`，type 用现有的拒绝原因编码，新增 `cards_mismatch` 与 `guard:exemplar_overlap`）。

## 给 Claude Code 的提示词

```text
读 docs/build/STEP_09C_rewrite_arm.md 和它"先读"一栏的文件。先给我计划：A 部分每一项的根因和修法、R 要新建或修改的文件、每个文件的职责、怎么验证。等我确认后按 A → C/D → E → F → G 的顺序实现，小步提交。提示词按 D 部分照抄，不要自己改写。库的用法以本机安装的版本为准。做完后跑"验收"里的全部命令，把命令和关键输出原样贴给我。
```

## 验收

```powershell
uv run pytest -q
uv run ruff check .
uv run papertrail revise --run-id <DEV-01 的一次 full 运行> --strategy R --rounds 2
uv run papertrail revise --run-id <同一运行> --strategy G --rounds 5 --keep-going --chain G5
uv run papertrail lint runs/<run_id>/chains/R/versions/R-v2.md
uv run papertrail budget
```

第三、四条会真实调用模型，运行前先报预计花费。逐项要看到的结果：

1. R 链跑完，`loop_report.json` 的结构与 O 链相同并多出 F、G 部分的字段；每个被拒候选都有原因。
2. 终稿的改写比例不低于 60%。达不到就报告实际数字和原因，不许为了达标放宽任何守卫或审计。
3. 每个被接受的段落，数字集合和引用标记集合与原段相同（代码里有断言，测试覆盖）。
4. 终稿的 D 不高于 v0。升高就停下报告。
5. 测试里有一个抄了范例连续 6 个词的候选，被 `exemplar_overlap` 拒绝；`calib/` 不足时 R 报错的信息里写明缺什么。
6. 一轮 R 的实际花费、调用次数、耗时写进 DEVLOG。full 模式的整次运行仍在 0.60 美元和 10 分钟以内；超出就报告，并给出把候选数降到 2 的对比。
7. `--keep-going` 的 G 链 5 轮都有分数；不带开关的回归测试通过。
8. Draft & Revise 页能选中 R 的版本并显示前后对比；原有界面测试全部通过。

## 人工验收

从 R 的终稿里随机挑 5 个被接受的段落，对照 v0 逐段回答三个问题：意思变了没有；读起来是否更自然；有没有别扭的句子。把结论写进 DEVLOG。有一段意思变了，就把它登记为失败案例并查是审计漏放还是卡片抽错。

## 常见问题与最优处理

| 现象 | 处理 |
|---|---|
| 卡数与句数对不上 | 重试一次；仍不行该段保持原文并记失败。不要让写作模型自己补卡 |
| 大量候选因"确定程度"被审计拒绝 | 先查卡片的 certainty 是否抽对。不要改审计的严格度 |
| 三个候选几乎一样 | 给三个候选不同的范例对；仍然一样就把候选数降到 2 省钱 |
| 段落之间衔接变生硬 | 先查前后段要点是否传对。仍然生硬就记为已知局限，不新增机制 |
| 版本级 D 上升 | 查贪心放回是否按节计算密度、节级规则（段落对称等）是否变差 |
| 花费超预期 | 候选数 3 降到 2；第 2 轮只处理仍有发现的段落 |
| 范例被照抄 | 这正是 `exemplar_overlap` 要拦的；拦截率高时在提示词里前移"不得照抄"一句并升版本 |

## 要记录什么

- DEVLOG：A 部分每一项的根因与修法；R 的首次真实运行（改写比例、D、接受与拒绝数及原因、花费、耗时）；人工验收的结论。
- DECISIONS：R 的设计取舍（为什么不给写作模型看旧句子；为什么版本接受不要求 3% 增益；S4 并入 R；范例的来源与许可；`--keep-going` 的语义）；A4、A5 的决定。
- BLOCKERS：人类范例不足时的缺口；B-015、B-016 的状态更新。
