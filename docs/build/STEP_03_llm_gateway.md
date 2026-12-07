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
