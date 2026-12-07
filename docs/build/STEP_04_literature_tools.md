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
