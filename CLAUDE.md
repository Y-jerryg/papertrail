# PaperTrail：给 Claude Code 的项目说明

## 这是什么

NTU SC6117 课程 Capstone Track 5 的作品：一个写研究论文初稿的 agent。上半场，想法必须建立在真实检索到的论文上；下半场，用"写 → 打分 → 改"的循环让文字不像 LLM 写的，并用 GPTZero 和人类读者来检验。由一个人用 Claude Code 构建，队友靠 `docs/` 了解做了什么、怎么做的、出过什么问题。

当前阶段的目标是 MVP：步骤 00–12 加 09B。下半场保留两条流程，运行时二选一：策略 O（固定循环）和策略 H（humanizer 重写 agent），定义见 `docs/SPEC.md` §9。模型由我选，通过环境变量配置，不要把模型名写死在代码里。

权威顺序：`docs/COURSE_FACTS.md`（课程硬要求）> `docs/SPEC.md`（做成什么样）> `docs/build/STEP_xx_*.md`（当前步骤怎么做）。发现它们互相矛盾或有错，先告诉我，不要自己挑一个。

## 命令

- 安装依赖：`uv sync`
- 全部测试：`uv run pytest -q`　单个文件：`uv run pytest tests/test_text.py -q`
- 代码检查：`uv run ruff check .`　格式化：`uv run ruff format .`
- 环境自检：`uv run papertrail doctor`
- 参考实现的 golden 用例（移植完成前）：`uv run python reference/test_reference.py`
- 界面：`uv run streamlit run app.py`

## 红线

1. 不读取、不打印、不提交 `.env` 和任何密钥。需要确认密钥是否存在，只能通过 `uv run papertrail doctor`。
2. 不编造。没有跑过的命令不说跑过；没有的数据、引用、测试结果、分数不许造。分清"已实际验证"和"理论上应该可以"。
3. 不静默兜底。真实调用失败就报错并说明原因，不许用假数据、默认值或 mock 冒充成功。mock 和 FakeLLM 只出现在 `tests/`。
4. 不为了让检查通过而跳过、删除、放宽测试或守卫。
5. 花钱要克制。`uv run pytest` 不许产生任何 API 费用。运行会真实调用 OpenAI 的命令前先说预计花费；预计超过 0.50 美元的命令先问我。MVP 阶段花的是我个人的 API 余额，上限见 `.env`；课程发的全队密钥（共 16 美元）现在不要用。
6. 不用脚本或浏览器自动化访问 gptzero.me 网站。GPTZero 只走官方 API 或人工扫描后导入。
7. 不执行 `git push`，不改写 Git 历史，不把仓库设为公开。这些由我确认后自己做。
8. `eval/tasks/heldout/` 是留出集：不许据此调提示词、阈值或代码。打了冻结标签之后，任何会改变系统行为的改动都要先问我。
9. 库的用法以本机安装的版本为准。不确定时读已安装包的源码或官方文档，并参考课程示例代码；不要凭记忆写 LangChain / LangGraph / OpenAI 的 API。
10. 不扩大范围。当前步骤文件没要求的功能不做；想到的改进写进 DEVLOG 的"以后再说"。

## 每个步骤怎么干

1. 读当前步骤文件和它"先读"一栏列出的 SPEC 章节。
2. 先给计划：要建/改哪些文件、每个文件负责什么、怎么验证。等我确认再动手。
3. 实现。小步提交，随时能跑测试。
4. 跑该步骤"验收"里的全部命令，把命令和关键输出原样贴给我。失败就修，不要解释成"应该没问题"。
5. 更新 `docs/DEVLOG.md`；有设计取舍就更新 `docs/DECISIONS.md`；有外部阻塞就更新 `docs/BLOCKERS.md`。
6. `git add` 并提交（不 push）。然后停下，等我做该步骤的"人工验收"。

## 完成的定义

一个步骤算完成，必须同时满足：验收命令全部通过且我看到了输出；`uv run pytest -q` 和 `uv run ruff check .` 通过；DEVLOG 有这一步的记录；工作区干净（已提交）。

## 记录义务（这是队友了解项目的唯一途径，和代码同等重要）

- `docs/DEVLOG.md`：每个步骤一条，按模板写：做了什么、怎么做的、遇到的问题、根因、怎么修的、证据（命令与输出摘要、提交号）、教训、花了多少钱。问题写得越具体越好。
- `docs/DECISIONS.md`：每个偏离 SPEC 或在多个方案中做出的选择一条：背景、选项、决定、理由、影响。
- `docs/BLOCKERS.md`：需要我或队友或外部条件才能解决的事。
- `eval/failures.jsonl`：系统在真实运行中出的每一次错（检索不相关、论断不被支持、修改被守卫拒绝、分数不降反升等），一行一条。评估报告要求至少 10 个逐个分析的失败案例，从第一天开始攒。

## 出问题时

1. 停下，保留原始报错；写出能复现的最小命令。
2. 找根因，并归类：我们的 bug、库的用法不对、外部服务、环境、规范本身有误。
3. 至少想两个修法，按 正确 > 简单 > 省钱 > 快 的顺序选，并说明为什么不选另一个。
4. 修复；确定性逻辑补一条回归测试；重跑该步骤全部验收命令。
5. 写进 DEVLOG。规范有误就改 SPEC 并记 DECISIONS。
6. 同一个问题修了两次还不行：停，写清已知事实和两个候选方案，问我。
7. 外部阻塞（缺密钥、服务不可用、额度用完）：记入 BLOCKERS，把该功能标为待完成，继续做不受影响的部分。

## 约定

- 语言：代码、标识符、注释、docstring、提交信息、README、界面文字用英文；DEVLOG、DECISIONS、BLOCKERS 用中文；和我对话用中文。
- 提交信息按课程 Git 笔记：第一行不超过 50 个字符的摘要；需要时空一行写解决了什么问题、怎么解决的。
- Python 3.12，`uv` 管理一切；不用 `pip install`。新增依赖用 `uv add`，并在 DEVLOG 说明为什么需要。
- 主环境是 Windows + PowerShell：给我的命令要能在 PowerShell 里直接运行；文件读写一律显式 `encoding="utf-8"`；路径用 `pathlib`，不写死绝对路径。
- 模型名、价格、上限只出现在 `src/papertrail/config.py`。
- 所有模型调用走 `papertrail.llm` 网关；所有运行产物走 `papertrail.store`。

## 容易踩的坑

- 中文 Windows 默认编码不是 UTF-8，漏写 `encoding="utf-8"` 会在别人机器上才暴露。
- LangGraph 的 `interrupt()` 恢复时会把所在节点从头重跑，所以该节点里不能有花钱或有副作用的代码。
- Streamlit 每次交互都会从头重跑脚本：图和 checkpointer 要放进 `st.cache_resource`，运行状态靠 `run_id` 从存档恢复。
- Semantic Scholar 没有密钥时经常 429；检索词里的连字符要换成空格。
- 推理模型的输出 token 包含推理 token，成本可能是可见文本的几倍，以账本实测为准。
- `reference/` 是已验证的起点，移植时保持行为不变，先让 golden 用例通过再扩展。
