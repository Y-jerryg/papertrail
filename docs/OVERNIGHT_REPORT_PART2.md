# 12/07 夜间构建报告（第二部分）

写给早上回来的你，也给顾问和队友。做法见 `docs/build/OVERNIGHT_PART2.md`。时间是本机时间（UTC+8）；运行编号里的时间是 UTC。验收命令的完整原样输出在 `build/acceptance/part2/`（被 git 忽略，只在本机），下面贴的是关键行。

## 一、先看这里：需要你决定的事

| # | 事 | 为什么要你定 | 我的建议 |
|---|---|---|---|
| 1 | **确认或否决"审计编号解析"的修复**（提交 `d56ee97`，DECISIONS D-105，BLOCKERS B-020） | 修改审计其实答了每一对，但模型把编号写成 "Pair 1 (Introduction, paragraph 2)"，代码认不出，整批按"没有答复"拒掉。开发集第一遍里 13 个候选受影响，其中审计实际判通过的 8 个。我原先按"改动已有审计的处理"停下；顾问裁定这是解析错误、不算严格度，让我现在修、保留旧链、早上报给你。审计的提示词、三项检查、"任一项为假即拒"、"确实没答即拒"都没动 | 接受。否决的话撤回这一个提交，定版改用 `eval/results/dev_before_audit_fix/` 的数字 |
| 2 | **做 M7(b) 的人工抽查，然后定版** | 定版规则的资格条件里有一条要人来判（20 处抽查里"意思变了"不超过 2 处）。其余各条我已经算完，指向 **O**（见第四节） | 先判 `eval/results/dev/audit/edits_sample.csv` 里 O 的 11 行（O 在四个任务上被接受的修改一共只有这么多，不够规则里说的 20 处，报告里要写明）；通过后在 `eval/PREREGISTRATION.md` 写上两行机器可读内容、把默认策略改成 O、打标签 |
| 3 | `CLAUDE.md` 的"当前阶段"一段 | 那是你的项目说明，我只写了建议稿（DEVLOG 第 1 项的条目、Q-001） | 用建议稿 |
| 4 | 人类参考段落：`calib/H004` 是 201 词，`calib/H006` 含公式符号；总量 12 段、3 篇，要求是 36 段、5 篇（B-017） | 收集和核对许可是人的活 | 读者研究出题至少要 8 段可用的 `study` 段落，现在只有 5 段可用，先补这个 |
| 5 | 干净检出里 `uv run pytest` 起不来（B-019） | 要改测试配置（临时目录的位置） | 改；交付要求"干净检出可运行" |
| 6 | E0 的 U3、U4 和人工润色臂 HE | 只能由人做 | U1、U2 已经扫完（都是 AI 100%）；今晚所有自动手段对 GPTZero 都没有任何作用，U4 和 HE 是剩下唯一有理由预期会动的对照 |
| 7 | 基线引用的人工复核（`eval/results/dev/baseline_citations/*.csv`）和支持度抽查（`support_sample.csv`，50 句） | 协议规定以人工结论为准 | 四张引用表一共 46 条 |
| 8 | 新界面在浏览器里过一遍，然后安排可用性测试和六张截图（步骤 12B 的验收 5、6 和人工验收） | 今晚的界面只经过自动测试和一次 AppTest 驱动的真实运行，没有人看过它的样子 | `uv run streamlit run app.py`，按 DEVLOG 12B 条目里的人工清单逐项看；先看 Start 页的时间和花费估计（偏低，见第五节） |

**12/08 早上补充（顾问指令 S-007）**：一个没看过实现过程的独立 agent 只读复核了策略 R。守卫完整性没有发现缺陷，没有静默兜底，范例只取 calib。它指出四个问题，已登记为 BLOCKERS B-021 到 B-024，代码和提示词都没有动，改不改由你定：论断卡经常是原句照抄（所以"写作模型看不到旧句子"这个前提不成立，报告里写 R 时必须说明）；第 2 轮起的选段范围比步骤文件写的宽；一处字段说明与提示词矛盾；calib 与 study 重复文本的标记方式。次要项记在 DEVLOG 的"以后再说"。

另有一处请你知情（不需要决定，但你可以否决）：策略 R 的成版规则在看到开发集结果之后、冻结之前改过一次（顾问指令 S-005，DECISIONS D-108），修改前后的数字都保留并在下面并列写出；两种规则下定版结论相同。

## 二、做完了什么

| 队列 | 状态 | 一句话 |
|---|---|---|
| 0 导出 U1、U2 | 完成 | 已导出，并用官方 API 扫完：都是 AI 100% |
| 1 文档同步 | 完成 | `PART2_PLAN.md` 第 3 节的 7 项；`docs/build/` 的 23 个文件此前从未进过仓库，这次进了 |
| 2 步骤 09C | 完成，有两条验收不是每个任务都达到 | A1–A4 修完并真实验证，A5 不改；策略 R、`--keep-going`、`refs check` 实现并接入；R 的改写比例在 DEV-01 上从 25% 修到 68%，开发集四个任务里两个过 60%；成版规则改过之后，R 的终稿 D 在两个任务上略高于 v0 |
| 3 步骤 13 | 完成 | 评估工具全套；真实运行暴露并修了两个会让基线"显得更差"的错误 |
| 4 R 的真实验收 | 完成 | 见第三节 |
| 5 开发集实验 | 自动部分完成 | E3、E1、E2（H、R）、E6 第 1 项；HE、W、人工抽查没做 |
| 6 定版建议稿与预注册草稿 | 完成（草稿） | 规则算到只缺人工抽查；没有打标签，没有改默认策略 |
| 7 步骤 12B | A、B、C、D 完成（C2 部分完成）；E、F 没做 | 用词表、五步进度条、四个页面重写、扫描向导；7 个 `UI-only:` 提交已合入；没有人在浏览器里看过，可用性测试和截图要人做 |
| 8 本报告 | 完成 | |

顾问另外批准并已完成的两件事：人类段落的 GPTZero 校准扫描（6 段，AI 概率 0.0%–1.2%）；平台期汇总命令 `eval plateau`。

今晚的提交：46 个（`f34502e` 起，含本报告），都在 `main`，没有 push，没有标签，没有改写历史。最后一次全量测试 `1060 passed in 239.48s`（昨晚开始前是 12/04 的 `df84e89`），`ruff check` 和 `ruff format --check` 通过。

本机留下了两个分身用过的 worktree 和分支，内容都已拣入 `main`，可以删：`part2-step13`、`part2-step12b`（`git worktree list` 能看到路径；我没有删，删除由你决定）。

## 三、今晚最重要的几个结果

1. **GPTZero 对所有自动手段都没有反应。** 官方 API（模型版本 2026-11-04-base，5.0b），系统的 15 个单元全部是 AI 100%、mixed 0%、human 0%：DEV-01 和 DEV-04 的初稿、通用改写第 2 轮和第 5 轮、O 的终稿、R 的版本、H 的终稿（13 个全文），加上 E0 的两个 Introduction。同一晚同一版本，6 段人类参考段落是 0.0%–1.2%，全部判为 human。两边分得很开，检测器不是"什么都判 AI"。
2. **平台期（课程点名要的）量出来了，而且是平的。** 通用提示"改得像人"强制迭代 5 轮，我们自己的风格密度 D：DEV-01 是 10.59 → 10.60 → 10.61 → 10.54 → 10.78 → 10.80，DEV-04 是 8.40 → 9.36 → 9.10 → 9.06 → 9.10 → 9.09。没有一轮达到 3% 的增益。图和表在 `eval/results/plateau/`。
3. **"往前一步"的三条臂能降我们自己的指标，降不了检测器。** 终稿 D 的四任务均值：v0 8.02，O 5.48，R 6.13（成版规则修改前 6.04），H 7.82。R 很不均匀：DEV-03 上 7.02 → 2.08、DEV-04 上 8.40 → 5.44，DEV-01、DEV-02 上问题数基本没降（21.5 → 21.0、12.5 → 12.5），D 反而略升（10.59 → 10.91、6.06 → 6.10，因为词数少了）。
4. **两个对我们不利、必须如实写进报告的结果。**
   - E6：段落级的 D 区分不了系统初稿和人类段落，AUC 0.473（68 段对 12 段），预期是高于 0.5。
   - 基线 B0（同一模型、一次调用）的 D 在四个任务里有三个低于系统的初稿；它的参考文献目前没有证据是编造的（自动初筛加我的判断，人工复核没做）。也就是说上半场"比基线更可靠"的证据现在只有"引用键 100% 能解析到检索到的来源"和支持度审计，还没有人工数字。
5. **找到并修了一个从 12/04 就存在的错误**：审计的回答因编号写法被整批丢弃（第一节第 1 条）。修后 O 在 DEV-01 上 10.59 → 5.90、DEV-02 上 6.06 → 4.33（修前是 7.65 和没有产出）。

## 四、定版规则算到了哪一步

数字出处：`eval/results/dev/report.md`、`metrics.json`；逐条的记录在 `eval/PREREGISTRATION.md` 末尾和 `eval/results/LAB_NOTEBOOK.md` 的 E3。

1. 候选 O、H、R。
2. 资格：三条臂在四个任务上都跑完，终稿都通过守卫；"v0 加一条臂"最高 0.22 美元、5.3 分钟，在 0.60 美元和 10 分钟以内。**M7(b) 人工抽查缺。**
3. 检测器优先条款：不触发（没有任何臂让 AI 概率下降）。
4. 终稿 D 均值：O 5.48，R 6.13，H 7.82。O 最低，与第二名相差约 11–12%，超过 5%。（R 按修改前的成版规则是 6.04，相差约 9–10%，结论相同。）
5. **暂定结论：O。** 没有执行第 5 条：界面和流水线的默认策略没有改。

这个结论对第一节第 1 条敏感：用审计编号修复之前的数字，O 是 6.35，R 是 6.04（旧成版规则）或 6.13（新成版规则），R 反而略低，相差约 3–5%，压在规则的 5% 界线上，要按规则比花费。也就是说，否决第 1 条会让定版结论重新打开。

## 五、验收命令与原样输出（关键行）

### 步骤 09C

```text
> uv run pytest -q
952 passed in 162.66s (0:02:42)

> uv run ruff check .
All checks passed!

> uv run papertrail revise --run-id 20261207-160906-dev-01-f175 --strategy R --rounds 2 --chain R2      （修订后的 R）
  Paragraphs 16: accepted 14, kept as they were 2 (reasons: audit:certainty 1, audit:claims 1, audit:new_content 1, citation_check 1, guard:citations 1, guard:readability 2, no_gain 1)
  Candidates written 48; passed the deterministic checks 42
  R2-v1: D 10.59 -> 9.80 (-7.4%); accepted (D did not rise)
  Rewrite ratio: 63.9% of the version's sentences equal no sentence of v0 (reported only; no decision uses it)
  Paragraphs 16: accepted 13, kept as they were 3 (reasons: citation_check 1, guard:citations 1, guard:readability 1, no_gain 1)
  R2-v2: D 9.80 -> 8.50 (-13.3%); accepted (D did not rise)
  Rewrite ratio: 67.6% of the version's sentences equal no sentence of v0 (reported only; no decision uses it)
Stop: max_rounds - ran the maximum of 2 round(s)
Cost of this command: $0.128530 (62 model call(s), 9 from the cache); the chain's rounds cost $0.128530 when they ran
Time: 81.5 s

> 同一份 v0 上修订前的 R（链 R，--rounds 2）
  R-v1: D 10.59 -> 9.17 (-13.4%); accepted (D did not rise)
  Rewrite ratio: 10.8% ...
  R-v2: D 9.17 -> 7.83 (-14.6%); accepted (D did not rise)
  Rewrite ratio: 24.7% ...
Cost of this command: $0.104592 (52 model call(s), 7 from the cache)

> uv run papertrail revise --run-id 20261207-160906-dev-01-f175 --strategy G --rounds 5 --keep-going --chain G5
  G5-v1: D 10.59 -> 10.60 (+0.1%); NOT accepted (plateau: below the minimum gain)
  G5-v2: D 10.60 -> 10.61 (+0.1%); NOT accepted (plateau: below the minimum gain)
  G5-v3: D 10.61 -> 10.54 (-0.6%); NOT accepted (plateau: below the minimum gain)
  G5-v4: D 10.54 -> 10.78 (+2.2%); NOT accepted (plateau: below the minimum gain)
  G5-v5: D 10.78 -> 10.80 (+0.2%); NOT accepted (plateau: below the minimum gain)
Stop: max_rounds - ran the maximum of 5 round(s)
Final version: v0 ... (D 10.59; v0 10.59)
Cost of this command: $0.047723 (35 model call(s), 11 from the cache)

> uv run papertrail lint --file runs\20261207-160150-dev-01-2ac0\chains\R\versions\R-v2.md      （第一次 R 运行的终稿）
Density: 6.65 per 1,000 words
Weighted issues: 13.0 in 1954 words, 6 section(s)

> uv run papertrail refs check
Readable paragraphs: calib 6, study 6; 3 paper(s)
Problems (nothing was changed; replace or fix these by hand):
  - H004: 201 words (text.word_count); a reference paragraph has 80 to 200 [collection rule; still usable as an example]
Strategy R: the pool meets its minimum.

> uv run papertrail budget
Total spent:     $3.483535 of the $50.00 total cap (6.97%)        （全部做完之后）
```

09C 验收逐条：

| 条 | 要求 | 结果 |
|---|---|---|
| 1 | R 链跑完，记录结构与 O 相同并多出新字段，每个被拒候选都有原因 | 通过 |
| 2 | 终稿改写比例不低于 60% | **部分**：`…-f175` 上 67.6%；E3 的四个任务（成版规则修改后的链 `R-w`）上 DEV-04 66.7%、DEV-01 60.3%、DEV-03 49.3%、DEV-02 41.6%。没有放宽任何守卫或审计；顾问指示不再为这个数字追加改动（B-018） |
| 3 | 被接受段落的数字与引用标记集合与原段相同 | 通过（代码断言，测试覆盖） |
| 4 | 终稿 D 不高于 v0 | **成版规则修改后不再成立**：DEV-01 终稿 10.91（v0 10.59）、DEV-02 终稿 6.10（v0 6.06），全文加权问题数没有升（21.5 → 21.0、12.5 → 12.5）。修改前这一条成立（D 升高的版本不会成为终稿）。D-108 写明以加权问题数不升为准 |
| 5 | 抄范例 6 词被拒；范例不足时报错写明缺什么 | 通过（测试）；真实运行里没有候选触发 |
| 6 | 一轮 R 的花费、调用、耗时进 DEVLOG；full 整次运行在 0.60 美元和 10 分钟内 | 通过：2 轮约 0.10–0.14 美元、52–62 次调用、63–93 秒 |
| 7 | `--keep-going` 的 G 链 5 轮都有分数；不带开关的回归测试通过 | 通过 |
| 8 | Draft & Revise 页能选中 R 的版本并显示前后对比；原有界面测试通过 | 通过（界面代码没有为 R 加特判） |

人工验收（要你做）：R 被接受段落的并排文本在 `build/acceptance/part2/4d_R2_accepted_pairs.txt`。我先读过：修订后的 13 个改动段落没有发现把计划写成在做的；修订前的那条链里 5 段有 3 段有这个问题，已登记为失败案例。

### 步骤 13

```text
> uv run papertrail baseline --brief eval/tasks/dev/DEV-01.yaml        （修掉切节错误之后）
Structure: complete; words in the six sections: 2064 (abstract 209, introduction 380, related_work 399, methodology 520, experiments 377, conclusion 179)
Reference list: 8 entr(ies); own citation markers in the body: numeric 15
Citation screen (automatic first pass, services: semantic_scholar, arxiv): found 5, suspected 3, not_found 0, unparsed 0, unchecked 0

> uv run papertrail eval run --split dev --arms B0,v0,G,O,H
Arms finished: 20 of 20; failed: 0

> uv run papertrail eval run --split dev --arms G,O,R --chains "O=O-fix,G=G-fix"        （修审计编号之后）
  DEV-01 ...
    G   chain G-fix: 1 round(s), stop plateau, final v0, D 10.59 -> 10.59
    O   chain O-fix: 2 round(s), stop max_rounds, final O-fix-v2, D 10.59 -> 5.90
    R   chain R: 1 round(s), stop plateau, final v0, D 10.59 -> 10.59
  DEV-02 ...
    G   chain G-fix: 1 round(s), stop plateau, final v0, D 6.06 -> 6.06
    O   chain O-fix: 2 round(s), stop max_rounds, final O-fix-v2, D 6.06 -> 4.33
    R   chain R: 1 round(s), stop plateau, final v0, D 6.06 -> 6.06
  DEV-03 ...
    G   chain G-fix: 1 round(s), stop plateau, final v0, D 7.02 -> 7.02
    O   chain O-fix: 1 round(s), stop no_accepted_changes, final v0, D 7.02 -> 7.02
    R   chain R: 2 round(s), stop max_rounds, final R-v2, D 7.02 -> 2.08
  DEV-04 ...
    G   chain G-fix: 1 round(s), stop plateau, final v0, D 8.40 -> 8.40
    O   chain O-fix: 2 round(s), stop no_accepted_changes, final O-fix-v1, D 8.40 -> 4.68
    R   chain R: 2 round(s), stop max_rounds, final R-v2, D 8.40 -> 5.44
Arms finished: 16 of 16; failed: 0

> uv run papertrail eval audit-sample --split dev
  support sheet: ...\eval\results\dev\audit\support_sample.csv: 50 sentence(s), system version = arm v0 ...
  edit sheet:    ...\eval\results\dev\audit\edits_sample.csv: 29 accepted edit(s); written        （S-005 之后重抽：39 处，O 11、H 8、R 20）

> uv run papertrail study build --dry-run
TRIAL sheets (dry run; not the real study) from split dev, A1 = final version of arm O: 3 content unit(s), 5 human paragraph(s), 3 reader(s)
  warning: 3 changed content unit(s) usable, the protocol asks for 16 ...
  warning: 5 usable human paragraph(s) in eval/human_refs/study/, the protocol asks for 8

> uv run papertrail eval report --split dev
Report for split dev: ...\eval\results\dev\report.md (4 task(s), arms B0, v0, G, O, H, R; 24 of 24 arm result(s) available)
```

### GPTZero（官方 API）

```text
> uv run papertrail scan api --run-id 20261207-162355-dev-01-8e63 --units "v0/full,G5-fix-v2/full,G5-fix-v5/full,O5-fix-v2/full,H-v1/full,R5-v1/full" --max-words 13000
Sending 6 request(s), 12,065 words (limit 13,000); 0 unit(s) need no request.
  v0/full: ai 1.000, human 0.000, mixed 0.000, predicted class ai; model version 2026-11-04-base; ...
  G5-fix-v2/full: ai 1.000, human 0.000, mixed 0.000, predicted class ai; ...
  G5-fix-v5/full: ai 1.000, human 0.000, mixed 0.000, predicted class ai; ...
  O5-fix-v2/full: ai 1.000, human 0.000, mixed 0.000, predicted class ai; ...
  H-v1/full: ai 1.000, human 0.000, mixed 0.000, predicted class ai; ...
  R5-v1/full: ai 1.000, human 0.000, mixed 0.000, predicted class ai; ...
（DEV-04 的 6 个单元和 R-v2 同样全部是 ai 1.000）

> uv run papertrail scan calibration
Sending 6 request(s), 588 words; 0 already scored.
  H101 (related_work, 102 words): ai 0.000, human 1.000, mixed 0.000, predicted class human; model version 2026-11-04-base
  H102 (introduction, 102 words): ai 0.000, human 1.000, mixed 0.000, predicted class human; ...
  H103 (methodology, 88 words): ai 0.001, human 0.999, mixed 0.000, predicted class human; ...
  H104 (introduction, 130 words): ai 0.000, human 1.000, mixed 0.000, predicted class human; ...
  H105 (related_work, 79 words): ai 0.000, human 1.000, mixed 0.000, predicted class human; ...
  H106 (methodology, 87 words): ai 0.012, human 0.988, mixed 0.000, predicted class human; ...
```

第一次真实返回核对过字段（步骤 10 留下的那一项）：解析用到的 `documents[0].class_probabilities.{ai,human,mixed}`、`predicted_class`、`confidence_category`、`document_classification`、`version` 都在；另有逐句概率和 `subclass`（pure_ai / ai_paraphrased），只留在原始 JSON 里。逐句层面唯一能看到的松动：DEV-04 上 R 的版本有个别句子的 AI 概率降到 0.52（均值仍是 0.993），文档级没有变化。顾问在 S-005 里要的事后分析（只读已存的原始返回，没有新增扫描）结论相同：13 个全文单元的 `subclass` 全部是 pure_ai = 1、ai_paraphrased = 0，没有任何一句的 AI 概率低于 0.5；表在 `eval/results/LAB_NOTEBOOK.md` 的 E6 补充里。

### 步骤 12B

```text
> uv run pytest -q                （合入 7 个界面提交之后，6b3350b）
1060 passed in 239.48s (0:03:59)

> uv run ruff check .
All checks passed!

> uv run ruff format --check .
230 files already formatted

> 一次 quick 真实运行，用 Streamlit 的 AppTest 驱动 app.py（不是浏览器）；运行 20261207-180044-short-horizon-bitcoin-fed6
page title: Start
mode: quick | strategy: O
outcome: ... Start drafting: paused after 2 s. Waiting for you: choose an idea.
choose buttons: ['choose_I1', 'choose_I2', 'choose_I3']
outcome: ... Use idea 1: finished in 59 s. Final version: Targeted edits, round 1 (final). Stopped: round limit reached.
manifest status: completed | final.md: True
[draft_revise] exceptions/errors: 0      version shown: O-v1
[evaluation] exceptions/errors: 0
[runs_export] exceptions/errors: 0
download name: 20261207-180044-short-horizon-bitcoin-fed6-final_numbered.md | words: 2179
download equals final_numbered.md: True
```

12B 验收逐条：

| 条 | 要求 | 结果 |
|---|---|---|
| 1 | 界面测试全部通过；新增测试覆盖进度条五种状态、每个原因编码、扫描向导、Start 页两种状态 | 通过（界面相关测试文件 8 个，全量 953 → 1060） |
| 2 | 回放两个示例运行，首屏不出现开发者用语 | 存档状态下通过，写成了测试；进行中 / 等待 / 失败三种实时状态的首屏没有自动检查，在人工清单里 |
| 3 | 示例运行回放得到的终稿哈希与改造前相同 | 通过：`examples/runs/` 在这 7 个提交里没有文件改动；另有测试钉住两个示例的终稿哈希 |
| 4 | 一次 quick 真实运行从开始到下载走通，运行前报预计花费 | 通过，但有两点保留：检索和出想法命中缓存（2 秒），其余步骤是真实调用（59 秒，0.076 美元；事先在 STATUS 写的预计是 0.06–0.20）；是 AppTest 驱动，不是有人在浏览器里点 |
| 5 | 可用性测试，结果表进 DEVLOG | **没做**（要两位队友） |
| 6 | 六张截图交给顾问 | **没做**（我不能开浏览器截图） |

部分完成的三处及原因（细节在 DEVLOG 的 12B 条目和 DECISIONS D-109）：进行中页面没有实时的"第 n 次重试"（流水线不为每次重试发事件，要改界面之外的代码）；窄屏不会自动退回 Inline 视图、"复制"是代码块自带的图标（都是"不写自定义组件"的后果）；扫描向导多一个必填的"GPTZero's verdict"。

一个演示前要处理的问题：Start 页的"通常要多久、多少钱"来自本机的历史运行，命中缓存的重跑也算在内，所以偏低（本机现在显示 quick 约 1 分钟 0.064 美元，full 约 2 分钟 0.062 美元）。没有在这一步修，因为区分缓存重放要读账本，不是纯界面改动。

## 六、问过顾问什么，按哪些指令做了什么

| 问题 | 内容 | 答复 | 我做了什么 |
|---|---|---|---|
| Q-001 | `CLAUDE.md` 的建议稿 | 给用户的，顾问不答 | 等你 |
| Q-002 | H004 是 201 词：范例池要不要因"收集规则"排除段落 | S-003：只排除"不可用"的行，收集规则照常报告 | 照做（D-101） |
| Q-003 | R 的改写比例只有 25%；被接受的段落把计划写成在做 | S-004：做 P1、P2、P3、P4、P6，两份提示词升 v2；仍不到 60% 就如实报告，不再追加 | 照做（D-106），DEV-01 上 24.7% → 67.6% |
| Q-004 | 今晚做不做人类段落的校准扫描 | S-004：做，只扫去掉方括号标号的版本，口径写进 PROTOCOL | 照做，6 段 0.0%–1.2% |
| Q-005 | 审计的回答被整批丢弃，我认为要用户定 | S-004：这是解析错误，现在修，收紧而不是放宽，旧链保留，两套数字都报告，用户可否决 | 照做（D-105，单独一个提交）。**这一条我原先的判断是只有你能定，执行的是顾问的裁定，所以放在第一节第 1 条请你确认** |
| Q-006 | R 的成版规则按全文 D，会把"更紧凑、问题数没增加"的版本整版作废 | S-005：改成比较全文加权问题数，D 照常记录；写明这是看到开发集结果之后、冻结之前的修改；旧链保留；另加一项逐句层面的事后分析 | 照做（D-108，提交 `c6c259d`）。重跑的链叫 `R-w`、`R5-w`，全部命中缓存，0 美元，GPTZero 没有新增请求。逐句分析写在记录本 E6 的补充里 |

指令 S-000 到 S-005 都在"顾问决定"的范围内，没有遇到要拒绝执行的指令。

## 七、没做完的和原因

- **冻结标签、默认策略、预注册的机器可读两行**：只有你能做；并且还缺人工抽查。
- **HE 臂、U3、U4、人工抽查、引用人工复核、可用性测试、6 张界面截图**：都是人工的。
- **W 臂（E2 的可选项）、E6 第 2 项**：没做。前者是计划里先砍的可选项；后者的前提（AI 概率有变化）不成立，报告工具直接写了"无法判断"。
- **GPTZero 只扫了 DEV-01、DEV-04**：E1、E2 和定版规则第 3 条只需要这两个；DEV-02、DEV-03 没有扫。
- **R 的 60% 改写比例不是每个任务都达到**（B-018）；**R 的终稿 D 在两个任务上略高于 v0**（D-108 的直接后果）。
- **干净检出里 pytest 起不来**（B-019）。
- **A2 没有覆盖"ideate 里来源不可用、改用 arXiv 不记失败"**：步骤文件的 A2 没有列它。
- **Semantic Scholar 有密钥仍然时好时坏**（B-001 的补充）。
- **步骤 12B 的 E（可用性测试）、F（P1）、六张截图、浏览器里的目视检查**：前三项要人或按步骤文件不必做；目视检查的清单在 DEVLOG 的 12B 条目里。界面历史估计偏低的问题没有修（见第五节末尾）。

## 八、花费

- OpenAI：今晚花了 1.836 美元（账本累计 1.647163 → 3.483535，总上限 50.00）。分项（约数，按当时记在 STATUS 里的账本读数相减）：第 0 项 0.015；09C 与 R 的验收约 0.44（含三次 DEV-01 full 的 v0、两条修订前的 R 链、G5）；步骤 13 的基线试跑 0.015；E3 两遍 1.09；R 修订后的验收链 0.13；E1 0.08；12B 的 quick 真实运行 0.076；S-005 之后的重跑 0（全部命中缓存）。没有任何一条命令超过 3 美元，累计没有到 15 美元。
- 单次运行上限：实验命令对单条命令把 `PAPERTRAIL_RUN_BUDGET_USD` 设为 3（`eval run` 把 v0 和各条链放在同一个运行里）。总上限和流水线的默认值没有动。`.env` 没有读过，密钥是否存在只通过 `papertrail doctor` 确认。
- GPTZero：27,298 词（上限 40,000）：E0 650，E1/E2/E3 的全文 26,060，校准 588。全部走官方 API，每个单元只扫一次。没有访问 gptzero.me 网页。
- 课程密钥没有用。

## 九、红线自查

没有 push、没有标签、没有改写历史；没有读 `.env`；没有访问 gptzero.me 网页；没有动 `eval/tasks/heldout/`（目录里今晚没有任何文件被读或写）。守卫和审计的严格度：动过的只有步骤文件写明的 A1（叠词误报）和第一节第 1 条的编号解析（顾问裁定不属于严格度，待你确认）。改过期望的测试有四处，原因都记在 DEVLOG：`test_draft.py` 里因 plan 提示词改版而改写的一条（原来验证旧示例运行复用 plan，现在验证已冻结的运行不会被重新规划），以及同一文件里把写死的 `plan@v2` 改成读当前版本号的一处；合入步骤 13 时按"R 已存在"改写的一条；基线引用初筛里把"服务不可用时判 not_found"改成"判 unchecked"的一条（更保守）；`test_smoke.py` 的占位命令测试改用还没实现的 `calibrate-style`。界面改造另外改了既有界面测试里找控件的方式（从按文案改为按键和常量，这是步骤文件要求的做法）和 `test_reauthor.py` 里 R 版本的显示名；每条测试原来验证的东西都还在验证，逐条说明在分身的交回报告里，我核对的是合入后全量通过，没有逐条重读这些测试。没有删除或跳过任何测试。

两处要说清楚的边界做法：(1) 12B 的真实运行脚本在自己的进程里把 `APP_PASSCODE` 置空以绕过演示用的口令门（界面测试同样这么做；`.env` 没有读也没有改）。(2) R 的成版规则修改（D-108）改的是今晚新加的臂自己的接受条件，方向是放宽；它不是"已有的守卫或审计"，由顾问在其权限内决定，但因为是看到开发集结果之后改的，所有地方都并列写了修改前后的数字。

## 十、早上建议的顺序

1. 看第一节的表，先定第 1 条。
2. 填 `eval/results/dev/audit/edits_sample.csv` 里 O 的 11 行，跑 `uv run papertrail eval audit-import --split dev`。
3. 扫 U3、U4；有时间做一篇 HE。
4. 把结果交给顾问复核，然后写预注册的两行、改默认策略、打 `v1.0-freeze`。
5. 让队友补人类参考段落、交留出任务。
6. 在浏览器里把新界面过一遍（第一节第 8 条），再约两位队友做可用性测试。
