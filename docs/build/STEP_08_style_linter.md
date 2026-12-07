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
