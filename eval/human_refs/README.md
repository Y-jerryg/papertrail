# 人类参考段落的收集规范

这些段落有三个用途：校准风格诊断器和可读性带（`calib` 份）；人类读者研究里的"真实段落"（`study` 份）；GPTZero 的校准扫描（从 `study` 份里取几段）。两份互不重叠。

## 选哪些论文

1. **发表于 2022 年 11 月之前**（ChatGPT 发布之前，可以确信正文是人写的）。以期刊页面上的发表日期为准。
2. **题材是比特币或加密货币的预测、交易、市场分析**，方法偏机器学习或统计。题材要和系统生成的论文接近，否则读者和检测器分辨的是题材而不是作者。
3. **许可允许再分发**，例如 CC BY。在文章页面上确认许可条款，并把你看到的许可原文记进清单。许可不明或不允许再分发的论文，段落只能放在 `local_only/`（已被 `.gitignore` 排除），不进仓库，也不出现在公开的报告附录里。
4. 至少 5 篇，来自不同的作者团队和期刊，避免学到某一个人的文风。

已核实的起点（2026-12-03）：

| 论文 | 出处 | 核实情况 |
|---|---|---|
| Alessandretti, ElBahrawy, Aiello, Baronchelli, "Anticipating Cryptocurrency Prices Using Machine Learning" | Complexity, 2018, DOI 10.1155/2018/8983590 | 文章标注为 Creative Commons Attribution 许可的开放获取文章 |
| Sebastião, Godinho, "Forecasting and trading cryptocurrencies with machine learning under changing market conditions" | Financial Innovation, 2021, DOI 10.1186/s40854-020-00217-x | 开放获取已确认；具体许可条款需要你在文章页面确认 |

其余论文由你自己找并逐篇确认，不要假设某本期刊的所有文章都是同一种许可。

## 取哪些段落

- 正文段落，每段 80–200 词；
- Introduction、Related Work（或 Literature Review）、Methodology（或 Data、Experimental setup）三类各占约三分之一；
- 不取：摘要、结论、图表说明、以公式为主的段落、含 "Table 2"、"Figure 3"、"Section 4" 这类编号指代的段落、主要在报告本文实验结果数字的段落（系统生成的论文没有自己的结果，这类段落会成为线索）；
- 每篇论文取 6–8 段，不要都取自同一节。

## 怎么存

```
eval/human_refs/
├─ MANIFEST.csv
├─ calib/H001.txt  H002.txt ...
├─ study/H101.txt  H102.txt ...
└─ local_only/                # 不可再分发的文本，不进 Git
```

每个 `.txt` 只放一段原文，UTF-8 编码，保持原样（包括原有的引用写法；出题时由工具统一替换为 `[REF]`）。

`MANIFEST.csv` 的列：

```
id,split,source_title,authors,year,venue,doi_or_url,published_date,license,license_checked_on,section_type,paragraph_locator,words,file
```

- `split`：`calib` 或 `study`。分配办法：每篇论文的段落按取出的顺序交替分到两份，保证两份都覆盖每篇论文和每类章节。
- `section_type`：`introduction`、`related_work`、`methodology`。
- `paragraph_locator`：能让别人找到这段的描述，例如 "Section 2, paragraph 3"。
- `license`：照抄文章页面上的许可名称。

## 校验、署名与策略 R 怎么用这些段落（2026-12-07，步骤 09C）

- 校验：`uv run papertrail refs check`。检查 `MANIFEST.csv` 的列齐全、每个文件存在且是 UTF-8、一个文件一段、词数 80–200（用项目统一的计数器 `text.word_count`，它把 `price/return`、`[5–11]` 这类写法数成两个词，所以可能比按空格数多一两个）、不含 "Table 2" 这类编号指代、发表日期早于 2022-11-01、`calib` 与 `study` 不重叠、文件夹里没有清单外的文件。工具不改任何段落：不合格的列出来，由收集的人换。
- 署名：`uv run papertrail refs attribution` 从清单生成 [`ATTRIBUTION.md`](ATTRIBUTION.md)（题名、作者、年份、DOI、许可、段落编号）。CC BY 要求署名，清单一改就重新生成。
- 策略 R（按论断整段重写）每次给写作模型看两段同类的人类段落作为节奏和语域的示范。它只读 `calib/`，只用 `license` 和 `license_checked_on` 都已填写的行；`study/` 留给读者研究和 GPTZero 校准扫描，R 不读。最低要求是 `introduction`、`related_work`、`methodology` 三类各 2 段、来自至少 3 篇论文，不够时 R 报错并说明缺什么，没有"无范例模式"。
- 长度和编号指代是"收集规则"：违反时校验照常报告，但这段仍然可以当 R 的范例（顾问指令 S-003，DECISIONS D-101）。读者研究出题时的 80–200 词过滤不放宽。文件读不了、许可没填、类别不对、两份重复、发表日期太晚的行，R 一律不用。
- `license` 与 `license_checked_on` 只由在文章页面上看过许可的人填写。这两列为空的段落不进仓库。

## 数量

至少 36 段：`calib` 约 20 段，`study` 约 16 段。少于这个数时，在校准报告和评估报告里写明实际数量，并说明阈值和置信区间因此更不稳定。
