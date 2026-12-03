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

## 数量

至少 36 段：`calib` 约 20 段，`study` 约 16 段。少于这个数时，在校准报告和评估报告里写明实际数量，并说明阈值和置信区间因此更不稳定。
