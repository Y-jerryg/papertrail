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
