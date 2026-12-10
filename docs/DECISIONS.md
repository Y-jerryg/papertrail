# 设计决定记录（DECISIONS）

> 每个在多个方案里做出的选择、每次偏离 `docs/SPEC.md` 的地方记一条。格式：背景、选项、决定、理由、影响、状态。
> 状态取值：`待确认`（需要你或老师拍板）、`生效`、`已被 D-xxx 取代`。

## 模板

```
## D-0NN 标题（日期，状态）
- 背景：
- 选项：A … / B …
- 决定：
- 理由：
- 影响：
```

---

## D-001 论文方向与目标 venue（2026-12-03，暂不确定，见 D-018）
- 背景：你想写比特币相关的论文；Track 要求检索"目标 venue"。
- 选项：A 短周期收益/方向预测 + ICAIF；B 波动率预测；C 链上分析或非法交易检测；D 其他。
- 决定（默认）：A。venue 作为偏好而非硬过滤。
- 理由：与你的 Kaggle 作业同领域，容易判断输出质量；该方向文献多，也有关于评估方法缺陷的已有讨论可供查新。
- 影响：`eval/tasks/dev/DEV-01.yaml`。改方向只需改这个文件和界面的示例按钮。

## D-002 GPTZero 路线（2026-12-03，生效：MVP 阶段用网页人工扫描加截图）
- 选项：A 购买 API 额度；B 网页人工扫描加截图。
- 决定（默认）：B，系统同时支持 A。
- 理由：课程允许截图作为证据；API 价格和免费额度未能核实；网页不允许自动化。
- 影响：步骤 10；评估的扫描分级（`full` 或 `lite`）。

## D-003 密钥预算上限（2026-12-03，已被 D-017 取代：MVP 阶段用个人 API）
- 决定（默认）：累计上限 10 美元，单次运行 0.60 美元。
- 理由：估算整个项目需要 7–9 美元；留出余量给演示和意外。估算未经实测。
- 影响：`.env` 里的两个上限；需要全队同意。

## D-004 一个人构建，队友通过文档了解（2026-12-03，生效）
- 背景：你的决定。
- 决定：不做开发分工。队友通过 DEVLOG、DECISIONS、TEAM_BRIEF、WALKTHROUGH、运行存档了解项目。
- 影响：课程规定必须由队友本人完成的四件事仍需安排（见 TEAM_BRIEF）；Teams.pdf 必须如实。

## D-005 固定流程用 LangGraph，文献检索用 agent（2026-12-03，生效；下半场另加一个重写 agent，见 D-016）
- 选项：A 全部手写顺序代码（队友早先规范的选择）；B 全部交给一个大 agent；C 流程用图、检索用 agent。
- 决定：C。
- 理由：课程把 LangGraph、LangChain 列为推荐框架，笔记的原则是"必须发生的事用图的边、开放性的事用 agent"；核查、冻结、守卫的先后必须有保证；暂停恢复、事件流、架构图都有现成机制。检索词和停止条件事先定不死，适合 agent。
- 影响：节点保持为普通函数，接线层很薄；步骤 11 有应急条款。

## D-006 循环内用本地风格诊断器打分，GPTZero 只在检查点（2026-12-03，生效）
- 选项：A 每轮调 GPTZero；B 每轮用本地 linter，GPTZero 只测修改前后。
- 决定：B。
- 理由：额度和费用；网页不可自动化；GPTZero 不告诉你改哪里；不能在评估指标上直接优化后再报告它。
- 影响：linter 分数与 GPTZero 分数是否一致成为一个要测量的问题，而不是假设。

## D-007 写作提示词不含风格规则（2026-12-03，生效）
- 决定：v0 用中性的学术写作提示词，风格全部留给循环。
- 理由：这样循环的作用才能单独测量；也不存在"故意把初稿写差"的问题，因为提示词是正常的写作要求。
- 影响："写作阶段就带规则"作为可选对照放在步骤 14。

## D-008 Experiments 一节写计划，不写结果（2026-12-03，生效；课程原文写明不需要跑完整实验）
- 理由：Track 原文说不需要跑完整实验；让模型写结果等于编造数据。
- 影响：论断类型限制、守卫里的"计划不能变成结果"检查；`Brief.user_results` 留作将来接入真实结果的入口。

## D-009 阅读层级以摘要为主（2026-12-03，生效）
- 选项：A 只读摘要；B 下载开放获取的全文。
- 决定：A 为 P0，B 为 P2。
- 理由：时间；摘要随接口直接可得且许可清楚。
- 影响：论断只能具体到摘要说到的程度，"部分支持"会偏多。这是要写进局限的。

## D-010 基线用同一模型的单次 API 调用（2026-12-03，生效，待老师确认）
- 理由：可复现、可自动化，并且把"系统的贡献"与"模型的差别"分开。
- 影响：如果老师要求网页版 ChatGPT 或 Claude，另加 B0-web，见协议第 3 节。

## D-011 依赖固定到课程示例环境的版本（2026-12-03，生效）
- 理由：课程示例代码就成了可靠的用法参考；这些库的版本比文档作者的知识新。
- 影响：步骤 01 的七个固定版本。

## D-012 人类参考文本取 2022 年 11 月前的比特币预测论文（2026-12-03，生效）
- 理由：确信为人写；同题材，避免把题材差异当成人机差异。
- 影响：时代差异无法完全消除，写进局限；评估里做去掉含近年年份段落的敏感性分析。

## D-013 PDF 文本提取用 pypdf 而不是 PyMuPDF（2026-12-03，生效）
- 理由：PyMuPDF 的开源许可是 AGPL，仓库要公开；`pypdf` 是 BSD 许可且课程示例在用。
- 影响：仅涉及 P2 的全文阅读。

## D-014 开源 humanizer 只作对照臂，不作下半场主方案（2026-12-03，已被 D-016 取代）
- 背景：GitHub 上有现成的 humanizer 技能（blader/humanizer，MIT）。问题是下半场为什么不直接用它。
- 选项：A 直接用它作为下半场；B 不用；C 作为对照臂 H，并参考它的模式清单扩充风格规则。
- 决定（提案）：C。
- 理由：它是一份给 agent 用的提示词，没有打分、循环和检测器接入，课程要求的"写、打分、改"与 GPTZero 前后分数仍要自己做；它的页面写明不以通过 AI 检测器为目标；它会添加"确知为真的具体细节"，在论文里等于新增无出处的事实，与守卫冲突；公开研究显示这类改写提示对 GPTZero 基本无效，所以预期它和 G 一样进入平台期。把它作为对照，G、H、O 三者的差别正好是 Track 要求的"测量平台期，再往前走"的证据。
- 影响：`docs/SPEC.md` §9 的策略表、`eval/PROTOCOL.md` 第 3 节、`docs/PROMPTS_V1.md` 13b、步骤 09。H 为 P1，时间不够时先砍。

## D-015 导出稿的 AI 使用说明改为配置项，默认关闭（2026-12-03 晚，生效）
- 背景：原设计在每份导出稿末尾固定附 AI 使用说明。开发者的决定：现在只是自己做 MVP 试验，稿件不会直接提交，不需要这段说明。
- 决定：`PAPERTRAIL_AI_STATEMENT` 默认 `0`。功能保留，可随时打开。
- 影响：向课程提交或对外分享稿件之前，由团队再决定是否打开。评估报告和系统文档本身会写明文本由系统生成，这一点不受本项影响。

## D-016 下半场保留两条流程：策略 O 与策略 H（humanizer 重写 agent）（2026-12-03 晚，生效）
- 背景：开发者提出，重写部分也用 agent，用开源 humanizer 技能来写，并把检索到的论文交给它；humanizer 添加的"确知为真的具体细节"只要确实出自检索到的论文，就不是没有出处的事实。
- 讨论：这个推理成立。此前"新增细节会被守卫拒绝"的说法，前提是重写者拿不到来源；给它证据工具并在事后核对，新增细节就可以是有出处的。原守卫要求数字和引用"一模一样"，会把这种合理的新增也拦掉，所以守卫需要第二种模式。
- 决定：两条流程都做，运行时用 `--strategy O|H` 选择，评估时并排比较。H 用增量守卫：原有的一个不能少；新增的必须带引用、引用属于本次运行、新数字能在被引来源原文里找到，并通过支持度审计。
- 已知的不确定：H 能否降低 GPTZero 分数未知；目前只读摘要，可用的细节有限；humanizer 是为 Claude 系 agent 写的通用写作技能，没有针对论文，需要包装说明；H 的成本高于 O。
- 影响：`docs/SPEC.md` §2、§7、§9；`docs/PROMPTS_V1.md` 13b；新增步骤 09B；参考实现的守卫增加增量模式和 6 个测试（已跑通）；评估对照变为五组 B0、v0、G、O、H。

## D-017 模型与提供方由开发者选择；MVP 阶段用个人 API（2026-12-03 晚，生效）
- 决定：三个角色的模型各由一个环境变量指定，格式 `提供方:模型名`；价格放在 `config/prices.yaml`；预算上限的数值由开发者自己定。课程发的全队密钥（共 16 美元）在 MVP 阶段不使用。
- 影响：所选模型必须先填价格才能真实运行；如果最终交付改用课程密钥，届时重新做一次能力探测并核对成本。评估时所有对照必须用同一个写作模型。

## D-018 先做 MVP；论文方向、评估题目、Teams.pdf、展示分工暂缓（2026-12-03 晚，生效）
- 决定：现在只做步骤 00–12 与 09B。演示与重点评估的论文方向留空；留出任务等与小组商量后再定；Teams.pdf 与展示分工暂不讨论。评估框架保留 Q1–Q3 三个问题和五组对照。
- 影响：开发阶段用 `eval/tasks/dev/` 里的 4 个任务当工作样例（它们不代表最终方向）。风格规则的校准和人类参考段落的收集依赖论文方向，一并推迟；MVP 阶段风格规则用初值。课程的截止时间不因此改变：12/10 17:00、12/11 18:30、12/13 23:59。

## D-019 仓库先放在开发者个人的 GitHub 账号下（2026-12-03 晚，生效）
- 影响：提交前仓库必须公开并出现在幻灯片第一页；届时确认仓库归属和协作者。

## D-020 ruff 不检查 `reference/`（2026-12-04，生效）
- 背景：步骤 01 首次运行 `uv run ruff check .`，`reference/` 里三个参考模块报 25 个问题（长正则行超过 110 字符、import 排序）。
- 选项：A 改写参考文件让它通过 lint；B 在 ruff 配置里排除 `reference/`。
- 决定：B（`pyproject.toml` 的 `[tool.ruff] extend-exclude = ["reference"]`）。
- 理由：`reference/README.md` 要求"移植时保持行为不变，先让 golden 用例通过"；把长正则拆行有改变行为的风险，而这个目录在步骤 09 验收后就删除。移植进 `src/papertrail/` 的代码照常受 ruff 检查，所以这不是放宽对我们自己代码的检查。
- 影响：`reference/` 删除时一并删掉这行配置。

## D-021 价格表放在 `config/prices.yaml`，只经 `config.py` 读取；测试与真实存档隔离（2026-12-04，生效）
- 背景：`CLAUDE.md` 说"模型名、价格、上限只出现在 `config.py`"，SPEC §6 与 D-017 说价格放 `config/prices.yaml`。
- 决定：价格数据放 `config/prices.yaml`（每个 `提供方:模型名` 一条，含输入、缓存输入、输出单价与核对日期），代码里只有 `config.py` 读它；模型缺省名与预算缺省值写在 `config.py`。初值按 SPEC §6 填入（文档作者 2026-12-03 从 OpenAI 定价页抄录，构建时没有重新核对）。
- 另：`config.py` 支持环境变量 `PAPERTRAIL_HOME` 覆盖项目根（`.env`、`runs/`、`cache/`、`ledger/` 的位置）。`tests/conftest.py` 对每个测试把它指到临时目录、删除密钥环境变量、阻断外网连接（`live` 标记的测试除外），从结构上保证 `uv run pytest` 不联网、不花钱、不碰真实存档。
- 影响：换模型时先在 `config/prices.yaml` 补条目；步骤 03 的 `doctor` 会对没有价格的模型报 FAIL。

## D-022 2026-12-04 夜间无人值守构建的默认决定（2026-12-04，生效）
- 背景：开发者授权当晚连续执行步骤 01–12 与 09B，不回复提问，并预先给出下列默认决定。这里逐条记录，具体执行情况写在各步骤的 DEVLOG 条目里。
- 决定：
  1. 多个可行方案按 正确 > 简单 > 省钱 > 快 选择。
  2. 花费：单条命令预计不超过 1 美元可直接执行，当晚累计不超过 6 美元；每次真实运行前后看 `uv run papertrail budget`。
  3. 模型：提供方 OpenAI，三个角色用 `.env.example` 里的缺省值；价格按 SPEC §6 填进 `config/prices.yaml`。
  4. Semantic Scholar 限流或不可用：退避重试后改用 arXiv 单源，记入 BLOCKERS。
  5. 步骤 08 只做文件开头说明的 MVP 部分：不收集人类参考段落，不校准。
  6. 步骤 09B：上游 `SKILL.md` 下载失败就把 09B 记为阻塞，继续后面的步骤，只用策略 O。
  7. 步骤 10 只做工具（扫描计划、导出、导入、报告），真实的 GPTZero 扫描留给开发者。
  8. 没有 GitHub 远端：CI 配置照写，以本地验收为准，CI 结果记为待确认。
  9. 根目录的 `PaperTrail_构建文档_全文阅读版.md` 移出 Git 跟踪并加进 `.gitignore`，本地文件保留（提交 f1d05ea）。
  10. 各步骤的"人工验收"全部跳过，逐条记入 `docs/OVERNIGHT_REPORT.md` 的"待人工验收"。
  11. 不在仓库目录之外增删改文件。因此步骤 01 的干净检出测试改在仓库内已被忽略的 `build/clean_checkout/` 里做，测完删除，而不是步骤文件写的 `$env:TEMP`。界面只用自动化冒烟测试验证，不启动不会自己结束的前台进程（如 `streamlit run`）。
- 影响：所有被跳过的人工验收、没跑的 CI、真实 GPTZero 扫描都在夜间报告里列为待办。

## D-023 数据契约在 SPEC §4 之上的补充（2026-12-04，生效）
- 背景：步骤 02 按 SPEC §4 写 `schemas.py` 时发现，`docs/PROMPTS_V1.md` 和后续步骤要用的几项信息在 §4 里没有字段：第 7 节 `novelty_judge` 输出 1–5 的 `score`，SPEC §8 的 `pick_idea --auto` 按它选想法；第 11 节 `support_audit` 每条结论带一句 `reason`；第 16 节 `revision_audit` 有 `meaning_preserved`、`citation_attachment_ok`、`fluency_ok` 三项判断。另外几处类型没写全：`stage_status: dict[str,str]` 存不下输入哈希；`mode`、`status`、`models` 没有取值范围；`CallRecord` 的 token 数读不到时怎么办没说。编号格式只有例子，没有规则。
- 选项：A 严格按 §4 的字段表实现，多出来的信息塞进现有字段（分数写进 `rationale`，理由塞进 `issues`，阶段输入哈希另存文件）；B 补字段与约束，同时修改 SPEC §4。
- 决定：B。具体改动如下，SPEC §4 已同步：
  1. 新增 `NoveltyCheck.score: int|None`（1–5）。
  2. 新增 `AuditRecord.reason: str|None` 和 `checks: dict[str,bool]`。`verdict` 的取值按审计类型区分：support 取 supported/partial/unsupported/contradicted，revision 取 pass/fail。revision 的 `verdict` 必须与"`checks` 全部为真"一致。
  3. `RunManifest.stage_status` 的值从字符串改为新模型 `StageRecord`，记录状态、输入哈希、输出文件指纹、起止时间和错误（理由见 D-026）。`mode`、`status` 以及 `models` 的键（角色）改用枚举限定。
  4. `CallRecord.run_id` 允许为 `None`，用于运行之外的调用，如 `doctor --probe-llm`。三个 token 计数读不到时记 `None`，不写 0（§4 规则 1）。
  5. 新增 `TaskCategory` 和 `TaskMeta`，承载任务文件里 brief 以外的部分，由 `load_task` 拆出。
  6. 编号格式写成规则并校验：
     - 来源 `S01`；
     - 证据 `E03-2`，编号必须与来源键一致；
     - 想法 `I1`；
     - 段落块 `<节名>-p<n>`；
     - 论断 `<节名>-c<n>`，前缀必须是所在的节；
     - 修改目标是块 id 或 `section:<节名>`；
     - `DraftVersion.version_id` 只能是单个路径分量，因为它会成为文件名。
  7. 其他形状规则：
     - `Idea.gap_evidence_ids` 非空，只能引用存在且 `verbatim_ok` 的证据；
     - `read_level="abstract"` 时必须有摘要；
     - `source_db="upload"` 与 `access_mode="upload"` 成对出现；
     - `Block` 是单个段落，不含空行和标题行；
     - `DraftVersion.text_sha256` 必须等于各节规范 Markdown 的哈希；
     - `ScoreRecord` 的 mock 检测器与 mock 来源成对出现；
     - 时间必须带时区，统一转成 UTC；
     - `SectionPlan.word_budget` 满足 0 < 下限 ≤ 上限。
  8. 占位文本：可选文本字段里的空串、纯空白、`N/A`、`none`、`null`（不分大小写）统一变成 `None`；必填文本字段遇到它们直接报错。
- 理由：A 把结构化信息埋进自由文本，后续步骤还得再解析一遍，也违背"未知就是 None"。B 的每一项都对应提示词或存档的实际需要，不是新功能。SPEC 是权威，所以代码和 SPEC 一起改，避免两边不一致。
- 影响：
  - 步骤 06 用 `NoveltyCheck.score` 实现 `--auto`。
  - 步骤 07、09 的审计用 `support_audit_records` 和 `revision_audit_records` 生成 `AuditRecord`。
  - 给 LLM 的 Draft 模型（SPEC §4 新增的表）不含这些存档字段。

## D-024 跨对象校验规则的实现方式（2026-12-04，生效）
- 背景：SPEC §4 的四条校验规则里，有三条要看别的对象：
  - `observed_system_result` 要看本次运行的 brief；
  - "不得引用 `verbatim_ok=False` 的证据"要看证据集；
  - "mock 分数不进报告"要看数据的用途。

  单个 Pydantic validator 只看得到自己的字段。
- 选项：
  - A：只写显式检查函数（如 `check_plan(plan, brief, evidence)`），模型本身不管。
  - B：只用 Pydantic 的校验上下文（`model_validate(data, context=...)`）。
  - C：两条路都有，共用同一套规则函数。
- 决定：C。
  - 只涉及单个对象的规则写在模型 validator 里，任何时候都生效。例如 `literature_fact` 和 `observed_external_result` 必须有 `evidence_ids`。
  - 需要别的对象的规则写成 `claim_problems`、`idea_problems`、`score_problems`，输入是 `ContractContext(brief, evidence, for_report)`。
  - 从原始数据校验时，传入 `context=contract_context(brief=..., evidence=...)`。原始数据指 LLM 输出和读回的 JSON。嵌套模型同样生效，报错带出问题的位置，如 `sections.related_work.claims.0`。`RunStore.write_json` 和 `read_json` 都接受 `context=`。
  - 代码里直接构造的对象，用 `check_claims`、`check_plan`、`check_ideas` 检查，一次列出全部问题（`ContractViolation.problems`）。原因是 Pydantic 不会对已构造的实例按上下文重新校验。
  - `observed_system_result` 默认拒绝：上下文里没有 brief，或 brief 没有 `user_results`，一律不通过。其余跨对象规则在缺少输入时跳过，例如没传证据集就不查证据引用。
  - 报告和图表取分数之前，必须经过 `reportable_scores(records)`。遇到 mock 记录就抛 `ContractViolation`。
- 理由：
  - A 依赖每个调用者都记得调用，漏一次，伪造的论断就进了存档。
  - B 管不到代码里直接构造的对象。
  - C 的两条路共用一套规则函数，不会出现两份规则不一致。
  - 默认拒绝，是因为"我们的方法取得了某结果"一旦被放过就是伪造，宁可报错。
- 影响：
  - 步骤 07 的 `plan` 节点写 `plan.json` 时，应传入带 brief 和证据集的 context，让证据规则在写盘前生效。
  - 读回含 `observed_system_result` 的计划时，必须传 `context=contract_context(brief=...)`，否则读回失败。这是有意的。
  - 步骤 10（`scan report`）和步骤 13（`eval report`）的报告代码必须经过 `reportable_scores`。

## D-025 `text.py` 移植时的三处行为变化（2026-12-04，生效）
- 背景：步骤 02 要求移植 `reference/text_utils.py` 并保持行为不变，同时新增全角引号、弯引号等用例。新增用例暴露了参考实现的两个问题，SPEC 另有一项需要：
  1. 全角引号与括号不被当作引号和括号，包括 U+FF02 ＂、U+FF07 ＇、U+FF08 （、U+FF09 ）、U+FF3B ［、U+FF3D ］。因此 `He wrote ＂prices drift.＂ Then he stopped.` 不会在中间断句。
  2. `normalize_text` 不处理 CRLF，同一段文字以 CRLF（如 Windows 剪贴板）和 LF 保存时哈希不同。
  3. SPEC §8 `read` 的"引文必须是原文的逐字子串（空白规范化后比较）"需要一个函数来判定。
- 选项：A 完全保持参考行为，新用例照参考的现状写，等于把问题当成"预期"写进测试；B 修复这两处、新增判定函数，其余行为不变，用差分测试证明。
- 决定：B。
  1. `normalize_text` 先把 CRLF 和 CR 换成 LF，之后的 NFC 与 U+00A0 处理不变。
  2. 句子边界的闭合引号/括号集合和开引号集合加入上述全角字符。`et al.` 等缩写后的"句子没完"判断加入全角的 （［，；：，避免全角字符加入边界后把 `Smith et al. （2019）` 误断。
  3. 新增 `is_verbatim_quote(quote, text)`：两边做 NFC，把连续空白压成一个空格后比较子串；空引文返回 False。

  函数名、常量名和其余逻辑不变，`reference/` 不改。
- 理由：A 等于把已知错误写成测试。这两处改动只影响含 CR 或全角字符的输入。验证结果如下：
  - 参考的 4 个 golden 用例原样通过。
  - 临时差分脚本用 20,000 个随机的 ASCII/弯引号字符串，比较参考版和移植版的 9 个公开函数，0 处不同。脚本放在已忽略的 `build/scratch/`，用完删除，没有入库。
  - `uv run python reference/test_reference.py` 29/29 通过。
- 影响：
  - 含 CRLF 的文本，哈希与参考版不同，这正是目的。此前没有任何运行存档，所以没有旧哈希需要迁移。
  - 全角句末标点（．！？。）仍然不算句子结束，记入 DEVLOG 的"以后再说"。

## D-026 运行存档（`store.py`）的实现选择（2026-12-04，生效）
- 背景：SPEC §5 规定了 run_id 格式、原子写入、`stage_status` 标记，以及"输入哈希一致就复用"。步骤 02 还要求：Windows 上的重试、线程安全的追加、版本不可变、跨进程复用检查。其中几处细节 SPEC 没有定。
- 选项与决定：
  1. `stage_status` 存什么。A：保持 `dict[str,str]`，只存状态字，输入哈希另存；B：每个阶段一个标记文件；C：值改为 `StageRecord`，记录状态、输入哈希、各输出文件的 SHA-256、起止时间和错误。选 C：读一处就能判断能否复用，manifest 本身就是人能看懂的进度表。
  2. 复用条件。A：只比输入哈希；B：输入哈希相同，且输出文件都在、内容未变（指纹一致）。选 B，因为 A 会复用被人手改过或写坏的产物。为此 `stage_done` 必须列出至少一个已存在的输出文件。
  3. run_id 里的时间用 UTC，与存档里所有时间一致。代价是文件夹名不是本地时间：本机 UTC+8 的 00:42 创建的运行，名字是 `20261203-164216-…`。slug 取自 `task_id`，没有就取 `area`：小写 ASCII，最长 24 个字符，取不出时用 `run`。
  4. 版本不可变：路径里含 `versions` 目录的文件只写一次，再写抛 `ArtifactExistsError`。这也适用于修改链子目录，如 `revisions/O/versions/`。`write_version` 的目标文件夹必须以 `versions` 结尾。
  5. Windows 替换被占用的文件：`os.replace` 遇到 `PermissionError` 时，依次等 0.05、0.2、0.5 秒重试，共 3 次。仍失败就抛 `ArchiveError`：临时文件删除，旧文件保持原样，不退回非原子写。
  6. 并发：用一个进程级的 `threading.RLock`（`ARCHIVE_LOCK`），同时保护 JSONL 追加和 manifest 的"读-改-写"。不支持两个进程同时写同一个运行；跨进程只支持先后续跑。
  7. 写之前先按 schema 校验，不合格的数据不写盘，错误信息以 `refusing to write` 开头。读回时也校验，不合格就抛 `ArchiveError` 并指出是哪个文件。
  8. JSON 格式：UTF-8 无 BOM，`ensure_ascii=False`，缩进 2，LF 换行，`allow_nan=False`（NaN/Infinity 不是合法 JSON）。读取时容忍 BOM，因为 Windows 记事本保存会加 BOM。
  9. 输入哈希：`input_hash(**components)` 对规范 JSON 做 SHA-256。规范化方式：键排序；Pydantic 模型先转成普通数据；带时区的时间转 ISO 字符串；集合转成排序后的列表；拒绝无时区的时间和未知类型。
  10. manifest 的配置快照只含应用版本、预算上限和所选模型的价格，不含密钥。测试先设置假的密钥环境变量，再检查运行目录里所有文件都不含这些值。
- 理由：按 正确 > 简单 选择。每一项都有测试：
  - 模拟 Windows 文件锁；
  - 8 线程各写 100 条事件，6 线程各写 50 条账本；
  - 8 线程并发更新阶段状态；
  - 用一个真的子进程打开运行并检查复用。
- 影响：
  - 后续节点的标准写法：先 `h = input_hash(...)`，再 `store.check_reuse(stage, input_hash=h)`。不能复用就 `stage_started`，写产物，然后 `stage_done(stage, input_hash=h, outputs=[...])`；失败时调用 `stage_failed`。
  - 入口（CLI、界面）必须在 `RunStore.create` 之前调用 `config.load_env()`，否则 manifest 记下的是缺省模型和缺省预算。
  - 运行级的累计花费要在 `ARCHIVE_LOCK` 下用 `update_manifest` 累加。

## D-027 结构化输出：把严格 JSON schema 交给 `with_structured_output`，由网关自己解析和校验（2026-12-04，生效）
- 背景：SPEC §6 写的是 `with_structured_output(schema, include_raw=True)`，其中 schema 是 Pydantic 类。步骤 03 还要求两件事：schema 不合时带着错误重问一次；每次调用的用量都要入账。读本机 langchain-openai 1.6.0 和 openai 3.63.0 的源码，并用离线 HTTP 模拟（httpx 的 MockTransport，不联网）验证，发现三件事：
  1. 传 Pydantic 类时，OpenAI SDK 在调用内部就用这个类校验回复。校验失败直接抛 `ValidationError`，`include_raw=True` 兜不住，因为它只包住后面的解析器那一步。这样，一次已经付了钱的调用，用量就丢了。我们的 Draft 模型有 JSON schema 表达不了的校验器（如必填文本不许是 "N/A"），这类失败正是"重问"要处理的情况。
  2. `finish_reason="length"`（输出被截断）时，SDK 抛 `LengthFinishReasonError`，用量在异常的 `completion` 属性里。
  3. LangChain 的 `JsonOutputParser` 会把截断的 JSON 部分解析成功，不报错：`'{"product": "abc"'` 解析成 `{'product': 'abc'}`。
- 选项：
  - A：传 Pydantic 类，校验失败时尽量从异常里找回用量。
  - B：传由 Pydantic 类生成的严格 JSON schema，形如 `{"name", "schema", "strict": true}`。schema 用 OpenAI SDK 自己的 `to_strict_json_schema` 生成，所以发出的请求和传类时一样。网关对回复原文做严格的 `json.loads`，再用 Pydantic 校验。
- 决定：B。截断按 `finish_reason` 判断：Chat Completions 的 `LengthFinishReasonError` 转成 `finish_reason="length"`，并带上异常里的用量。截断和拒答都先记账，再抛专门的错误，不重问。
- 理由：
  - B 下每次调用的原始回复和用量都在手里，账本完整。
  - 重问时能给出确切的校验错误。
  - 不依赖 LangChain 宽松的部分解析。
  - 请求内容与 A 相同（同一个 `to_strict_json_schema`）。
  - 代价：`to_strict_json_schema` 在 SDK 的私有模块 `openai.lib._pydantic` 里。它的版本由 `uv.lock` 固定；升级 openai 后，`tests/test_llm.py` 的离线端到端测试会发现变化。
- 影响：节点拿到的是已校验的 Pydantic 对象。重问用的固定文本是提示词文件 `src/papertrail/prompts/schema_retry.md`，有版本号。

## D-028 各角色的请求参数：推理强度一律 low，输出上限与超时按角色设（2026-12-04，生效）
- 背景：步骤 03 要求每个角色的最大输出 token、超时、推理强度放在 `config.py`，推理强度默认设低以控制成本。
- 选项（推理强度）：A 不传，用模型默认值（可能是 medium）；B 全部 low；C 按角色分，例如 judge 用 low、writer 用 medium。
- 决定：B。
  - `writer`：最多 6000 个输出 token，超时 180 秒。
  - `agent`：4000 个，120 秒。
  - `judge`：4000 个，120 秒。
  - `judge` 另配 `temperature=0.0`，只在探测显示模型接受时才发送。2026-12-04 的探测显示，两个模型在 low 推理强度下都只接受默认值 1，所以实际不发送。
- 理由：
  - 推理 token 按输出计费，探测也证实了输出 token 已包含推理 token。low 是控制成本最直接的手段。质量不够时再按角色调高，以账本实测为准。
  - 输出上限要给推理 token 留余量，否则会被截断，而截断的调用照样计费。
  - 输出上限同时是调用前预算上界的依据：定得越大，接近上限时越早被拒绝。6000 对一节 350–450 词（约 600 个可见 token，粗估）留了很大余量。
- 影响：
  - writer 每次调用的预算上界约为 6000 × $4.50/M ≈ $0.027，再加输入。单次运行上限为 $0.60 时，最后约 $0.03 用不上。
  - B0 基线这类长输出调用，可以用 `max_output_tokens=` 单独放宽。
  - 可复现性靠缓存与存档，不靠采样参数（SPEC §6）。

## D-029 调用方式：Chat Completions，不用 Responses API（2026-12-04，生效）
- 背景：课程示例两种写法都有：`ChatOpenAI(model=..., temperature=0.1)` 和 `ChatOpenAI(model=..., use_responses_api=True, reasoning={...})`。步骤 03 要求由探测结果决定。
- 探测结果（2026-12-04）：两个模型两种方式都能用。Chat Completions 接受 `reasoning_effort="low"`；它的用量里输入、缓存输入、输出、推理 token 四项都有，和 Responses API 一样。
- 选项：A Chat Completions；B Responses API。
- 决定：A。`config.USE_RESPONSES_API = False`；网关建模型时显式传 `use_responses_api=False`，防止 LangChain 因为某个参数自动切换到 B。
- 理由：
  - B 没有带来我们需要的东西。
  - 在 B 路径上，langchain-openai 1.6.0 对 gpt-5 系列会悄悄删掉 `temperature`。
  - B 默认 `store=true`，回复会保存在 OpenAI 那边。如果以后改用 B，网关会传 `store=False`。
  - A 的请求更简单，出错时的异常类型也清楚。已用离线模拟验证：400、404、401、429、5xx、超时、连接错误分别对应 LangChain 的哪个异常，以及哪些可以重试。
- 影响：步骤 05、09B 的 `create_agent` 用同一个模型对象（`LangChainBackend.chat_model(...)`），也走 Chat Completions。以后若换成只支持 Responses API 的模型（如 `*-pro`），把开关改成 True 并重跑探测。

## D-030 账本与缓存的格式：新增 `CallRecord.cache_key`，`prompt_id` 带版本，缓存键加入提示词正文的哈希（2026-12-04，生效）
- 背景：步骤 03 的人工验收要求账本"只存哈希和 id"，但 SPEC §4 的 `CallRecord` 没有哈希字段。SPEC §6 的缓存键含 `prompt_id+版本`，不含提示词正文。
- 选项：
  - 账本：A 不改 `CallRecord`；B 新增可选字段 `cache_key`（请求的 SHA-256，也就是磁盘缓存的文件名），并把 `prompt_id` 写成 `<id>@<版本>`（步骤 02 的测试样例已经是这个格式）。
  - 缓存键：C 按 SPEC；D 在 SPEC 的基础上加入提示词正文的 SHA-256。
- 决定：B 和 D。另外，探测专用的 `cache_rejections=True` 会把参数被拒（HTTP 400）的结果也缓存起来（`cache/llm/xx/<key>.rejected.json`），再次请求时直接重放这个拒绝，不发请求。普通调用不缓存失败。
- 理由：
  - 有了 `cache_key`，账本每一行都能对应到缓存条目。"第二次全部命中缓存"可以逐行核对；同一请求的多次尝试也能串起来。字段是可选的，不影响已有数据。
  - D：改了提示词正文却忘了改版本号时，旧答案不会被当成新提示词的答案。
- 影响：
  - SPEC §4 已同步。
  - 缓存条目只存输出、产生它的那次调用的用量和花费、回复长度，不存提示词正文和变量。
  - 缓存命中的账本行，token 数为 None（这次没有发送任何 token），花费为 0。

## D-031 预算记账的细则（2026-12-04，生效）
- 背景：SPEC §6 只写了"调用前估上界、调用后按实际入账、超限抛 `BudgetExceeded`"。没有说节点最多 3 路并发时怎么算、失败的尝试怎么算、读不到用量怎么办。
- 决定：
  1. 上界 = 估算的输入 token × 输入单价 + 该角色最大输出 × 输出单价。输入 token 按"字符数 ÷ 3"估算，另加 schema 长度和每条消息 16 个 token。英文平均约 4 个字符一个 token，按 3 算是往高估。
  2. 预留：检查上限时，把正在进行的调用的上界也算进去（进程内一把锁）；调用结束后释放预留，按实际花费入账。这样 3 路并发不会一起越过上限。
  3. 每次尝试记一行账本：
     - 限流、5xx、超时、连接错误、参数被拒：`cost_usd=0`，token 为 None。这些请求没有返回用量，所以记 0；OpenAI 是否对它们计费，我们没有核对账单。超时的请求在服务端可能已经计费，这一点我们看不到，记为已知局限。
     - schema 不合、截断、拒答：按实际用量计费，因为内容已经生成了。
  4. 读不到用量时（没有 `usage_metadata`），按调用前的上界计费，状态记 `usage_missing`，token 数仍记 None，不估算。
  5. 缓存命中不计费，也不检查上限，所以超限后仍能读缓存。
  6. 累计花费从全局账本增量读取：只读新增的完整行，所以别的进程追加的行也能读到。运行的花费从该运行的 `calls.jsonl` 读，并写回 `manifest.cost_usd`。
  7. 50%/75%/90% 的警告，每个进程每个级别只打印一次，打印到 stderr，同时留在 `gateway.warnings` 里。
  8. 因为超限被拒绝的调用不写账本：它没有发生。
- 理由：正确 > 简单。并发和失败的尝试都要算清；宁可高估，不可低估。
- 影响：`papertrail budget` 显示的数字就是账本的和；失败的尝试在"By status"一行里能看到。

## D-032 能力探测的做法与 `capabilities.json`（2026-12-04，生效）
- 背景：SPEC §6 列了要探测的能力，但没有规定：怎么探；怎么判断"输出 token 是否包含推理 token"；第二次探测怎么做到不花钱。
- 决定：
  1. 每个不同的模型（writer、agent、judge 的配置去重后）先用 Chat Completions 做一次最小的结构化调用，同时传该角色的推理强度和 `temperature=0.0`。如果被拒，按错误里的 `param` 判断是哪个参数，再单独测另一个。两个都被拒时，才不带任何可选参数调用一次。最后用 Responses API 调一次。
  2. 判断"输出 token 是否包含推理 token"：可见文本每个字符至多一个 token，另外给 16 个 token 的余量（消息框架）。
     - 输出数大于"可见字符数 + 16"，而"输出数 − 推理数"不超过它：包含。
     - 输出数小于推理数：不包含。
     - 其余：未知。
     - 实测说明余量是需要的：16 个字符的回复，"输出 − 推理"是 16–19。
  3. 所有探测调用都走网关：记账、受预算约束、写缓存。参数被拒（HTTP 400）也缓存（D-030），所以第二次探测一个请求也不发。
  4. `capabilities.json` 记录每个模型每项能力的 yes/no/unknown，以及每一步的请求参数、结果和用量。如果 judge 的模型不可用、writer 的模型可用，就写 `fallbacks: {"judge": <writer 的模型>}`，网关据此回退。
  5. `config.OUTPUT_TOKENS_INCLUDE_REASONING` 和探测结论矛盾时，`doctor` 报 FAIL（成本会被低估）或 WARN（成本会被高估）。
- 理由：先合并测试、被拒再拆开，正常情况下每个模型只有 2 次计费调用；被拒的请求不返回用量。
- 影响：2026-12-04 的第一次探测实际花费 $0.000734（4 次计费调用，2 次被拒），第二次 $0。

## D-033 两次都不合 schema 的调用自动记入 `eval/failures.jsonl`（2026-12-04，生效）
- 背景：步骤 03 的常见问题表写的是"仍失败就抛错并写入 `eval/failures.jsonl`"。字段由 `eval/PROTOCOL.md` 第 7 节规定；`failures add` 工具在步骤 13 才做。
- 选项：A 由调用方（节点）记录；B 网关绑定了运行时自动记录。
- 决定：B。
  - 最后一次回复和错误存到 `runs/<id>/llm_failures/<提示词>-<键的前 12 位>-<时间>.json`。
  - `eval/failures.jsonl` 追加一行：`id` 形如 `F-YYYYMMDD-HHMMSS-xxxx`；`type` 为 `other`，因为 PROTOCOL 的类型表里没有"结构化输出失败"；`detected_by` 为 `runtime`；`status` 为 `open`；`root_cause` 和 `fix` 留空，等人工分析。
  - 没有绑定运行时（如 `doctor`）不记。
- 理由：失败案例要从第一天开始攒（CLAUDE.md）。靠每个节点记得去写，容易漏。
- 影响：
  - `config.failures_file()` 跟随 `PAPERTRAIL_HOME`，测试不会写到仓库里的文件。
  - 步骤 13 的 `failures add` 和 `eval report` 要接受这个 `id` 格式。PROTOCOL 的类型表以后可以加一个 `structured_output_invalid`。

## D-034 风格诊断器的配置文件、逐词权重与 `lint` 命令（2026-12-04，生效）
- 背景：步骤 08 第 3、4 项要求"从 JSON 读取配置（权重、阈值、逐词覆盖、目标密度）"和 `lint --file` 命令，但没有规定文件格式、逐词覆盖怎么表示、配置写错时怎么办、多节文件怎么算分。参考实现的 `lint(text, config)` 只做浅合并：未知键直接忽略，也不能按词覆盖权重。
- 选项：
  1. 文件格式：A 另起嵌套结构（`thresholds: {...}`）；B 与 `DEFAULT_CONFIG` 同形（阈值在顶层，权重在 `weights` 子对象里），再加 `word_weights` 和 `target_density` 两个键。
  2. 逐词覆盖的键：A 发现的规则名（`scaffold_phrase`、`llm_vocabulary` 等）；B `weights` 里的键（`scaffolding`、`promo_strong`、`promo_weak`、`transition`、`lexical`）。
  3. 配置有误：A 像参考一样忽略；B 报错。
  4. 多节文件：A 整个文件当一块打分；B 按 `#` / `##` 标题分节打分再合并。
- 决定：四项都选 B。文件可以只写一部分键，缺的取 `DEFAULT_CONFIG`（参考初值）；`target_density` 缺省为 `null`，MVP 阶段不设。`word_weights[权重键][词或短语]` 覆盖该词的权重，比较时不分大小写，只允许上面 5 个词表类权重键。权重为 0 的发现照样列出但不计分。未知键或未知权重、布尔/非有限/负数值、阈值越界、`word_weights` 用了非词表规则、拼错的词（规则永远匹配不到）、同一个词写两次，都抛 `StyleConfigError`；`lint()` 本身也先校验配置。`lint` 命令用 `--config` 显式指定配置，不给就用内置初值并注明 "not calibrated"；分节打分后合并，全文 D = 1000 × Σ权重 / Σ词数（SPEC §9），不是各节密度的平均。
- 理由：1B 让 `load_config` 的结果可以直接传给 `lint()`，校准脚本写出的文件和代码里的缺省值同形；2B 让 `word_weights` 成为 `weights` 的逐词细化；3B 符合红线 3（不静默兜底：键名拼错时校准实际上没生效却不会有提示）；4B 让 `lint --file v0.md` 打印的数与循环逐节打分的 D_k 一致。
- 与参考实现的行为差异：只有"配置有误时报错"一处。缺省配置下与参考逐字段相同（差分脚本 10,000 次调用 0 处不同，10 个 golden 用例原样通过）。
- 影响：推迟的校准步骤按这个格式写出 `eval/calibration/style_thresholds.json`，届时把路径常量加进 `config.py` 作为默认配置。步骤 09 计算 D_k 用 `combine_reports`，选工作项时忽略权重为 0 的发现。

## D-035 FK 年级保留参考实现，不改用 textstat（2026-12-04，生效）
- 背景：步骤 09 第 1 项允许 FK 年级改用 `textstat`，前提是两种实现在测试样例上结论一致。`textstat` 0.7.13 在步骤 01 已加进依赖。
- 核实到的事实：
  1. 已安装源码（`textstat/backend/utils/_get_cmudict.py`）的英文音节数取自 NLTK 的 `cmudict` 语料，语料不存在时调用 `nltk.download('cmudict')`；本机没有这个语料。在禁止下载的脚本里调用 `textstat.flesch_kincaid_grade`，确实走到了这次下载。
  2. 不需要语料的部分也不同：textstat 会在 "54.3%" 的小数点处断句，不认 `e.g.`、`et al.`，把 `[@S01]` 算一个词。守卫 golden 样例 `BEFORE` 上，我们算 2 句 23 词，textstat 是 3 句 25 词。
  3. 近似比较（把 CMU 词典换成空表，只用 pyphen 计音节，这不是 textstat 真实的英文行为）：8 对 golden 样例上"年级变化是否超过 3"的结论 8 对相同，但绝对值差很多（`BEFORE` 我们 6.34，近似版 3.71）。
- 选项：A 改用 textstat；B 保留参考实现。
- 决定：B。`tools/quality.py` 继续用 `papertrail.text.fk_grade`。
- 理由：A 的前提无法满足（真实的英文 FK 不下载语料就跑不起来）；`uv run pytest` 禁止联网，CI 每次都得下载，下载还会写到仓库外的用户目录；可读性带以后要在人类参考段落上校准，两种实现的绝对值不同，必须始终用同一个实现。
- 影响：`pyproject.toml` 里的 `textstat` 依赖目前没有代码使用，`doctor` 只报告它的版本。是否删除由开发者决定（删时同步更新 lock 文件）。

## D-036 Semantic Scholar 无密钥时不可用：当晚以 arXiv 为单一来源；S2 一次不可用后本会话不再请求；`tldr` 暂不请求（2026-12-04，生效）
- 背景：步骤 04 第一次真实调用 S2（B-001：没有密钥）。探测脚本对 S2 发了 5 个请求，每个最多重试 4 次（3、6、12、24 秒退避）：25 次尝试有 24 次 HTTP 429，没有 `Retry-After` 头；只有 `GET /paper/ARXIV:1812.09452` 在第 5 次尝试拿到 200。验收里的 `search --source s2` 结果见 DEVLOG。
- 选项：
  - A：继续以 S2 为主，靠更长的退避硬等；
  - B：按开发者当晚的默认决定（D-022 第 4 条），退避重试后改用 arXiv 单一来源，记 BLOCKERS；S2 客户端照样建好、照样测试，等有密钥再用。
- 决定：B。具体做法：
  1. S2 客户端照 SPEC §7 的文档写法实现；只有真实捕获过的部分（`/paper/{id}` 的返回、429 的返回体）有基于夹具的测试，检索接口的解析测试标为待定（夹具出现后自动启用），不造 S2 夹具。
  2. `LiteratureSession` 遇到一次 S2 的 `SourceUnavailable`（429/5xx/网络错误在重试后仍失败）就记下原因，本会话后续的 `search_papers` 直接返回"S2 earlier unavailable, use search_arxiv"，`get_paper` 跳过 S2。否则 agent 每次调用都要白等约 45 秒的退避。
  3. `fields` 里先不请求 `tldr`（`config.S2_REQUEST_TLDR = False`）：SPEC 标为未核实，探测也没能核实；如果 S2 对它返回 400，每一次检索都会失败。有密钥后重跑探测：检索接口返回 200 且带 `tldr` 就把开关改成 True。
  4. 薄切片只用 arXiv。
- 理由：没有密钥时 S2 实测接近完全不可用；B 不花钱、不造数据，S2 部分等密钥到了即可启用。
- 影响：步骤 05 的 scout 在没有 S2 密钥时应以 arXiv 单源完成（步骤 05 文件的常见问题表也这样要求），并在查询日志里写明"本次仅用 arXiv"。拿到密钥后：设置 `S2_API_KEY`，重跑 `uv run python scripts/probe_literature_apis.py`，把新捕获的检索返回复制到 `tests/fixtures/literature/`，核对 SPEC §7 里仍未核实的几项。

## D-037 去重与合并规则（2026-12-04，生效）
- 背景：步骤 04 要求"按 arXiv 号 / DOI / 规范化标题去重"。这个领域有大量通用标题（例如 "Bitcoin Price Prediction Using Machine Learning"），不同作者的不同论文可能同名；同一篇论文在 arXiv 与 S2（预印本和正式版）上标题的大小写、连字符也不同（探测实例：arXiv "The Price of BitCoin: GARCH Evidence from High Frequency Data"，S2 "The price of Bitcoin: GARCH evidence from high-frequency data"；作者 "Pavel Ciaian" 与 "P. Ciaian"）。
- 选项：A 只按标题；B 标题相同就合并；C 共享任一 id（arXiv 号、DOI、S2 id）即合并；标题相同时还要年份相差不超过 1 年、第一作者姓氏不矛盾（缺失视为不矛盾）。
- 决定：C。规范化标题：去重音、小写、标点换成空格、压缩空格。合并时"正式版"优先：带非 arXiv venue 的 S2 记录 > 其他 S2 记录 > arXiv 记录；同级取先见到的。主记录保留自己的 id、来源和已有字段，缺的字段（`None`、空作者表）由另一条补上；另一条的所有 id 进 `aliases`，以后用任何一个 id（任何写法：`arXiv:2001.03099v2`、arxiv.org 链接、`doi:` 小写等，见 `canonical_id`）都能查到同一条。一条新记录同时连上两条已有记录时，三条合成一条。
- 理由：把两篇不同的论文错并成一篇，会把一篇的摘要挂到另一篇上，等于伪造证据；漏并只是多一个候选。所以宁可漏并，也不错并。
- 影响：步骤 05 选中的 id 用 `CandidateStore.get` 映射回记录，任何别名都可以；合并后的记录 `source_db` 与 `external_id` 是主记录的。

## D-038 文献工具的形态（2026-12-04，生效）
- 背景：步骤 04 要求用 `@tool` 包装三个工具、docstring 写清用法、返回紧凑文本、完整元数据留在内存候选库；步骤 05 还要在这之上加 `ScoutSession`（候选库 + 查询日志 + 工具调用预算），由工具内部扣减预算。
- 决定：
  1. 工具由工厂函数 `make_search_papers_tool(session)`、`make_search_arxiv_tool(session)`、`make_get_paper_tool(session)`（或 `make_literature_tools(session)`）生成，绑定一个 `LiteratureSession`：持有两个客户端、`CandidateStore`、每次调用的 `ToolOutcome` 列表。每次工具调用先调 `session.before_tool(name, args)`：返回文本就直接用这段文本回答，不执行；执行后调 `session.after_tool(outcome)`。基类不限预算。步骤 05 的 `ScoutSession` 继承它、覆盖这两个方法即可，不用改工具。
  2. 失败不抛给 agent，而是返回 `ERROR: ...` / `NOT FOUND: ...` 文本，并写明下一步怎么做（例如改用 `search_arxiv`）。
  3. 模型看到的说明：docstring 里 `Args:` 之前的几段（When to use / What you get back / What it does not do）各自拼成一行、段间空行，作为工具描述；`Args:` 段变成每个参数的 schema 描述。不直接用 `parse_docstring=True` 生成描述，因为它会把各段连成一段。
  4. arXiv 关键词检索：每个词一个 `abs:词`，用 AND 连接；去掉英文停用词和布尔词；分类加 `cat:`，日期下限加 `submittedDate:[YYYYMMDD0000 TO 209912312359]`。步骤文件提示 `all:` 太宽。实测 `abs:bitcoin AND abs:price AND abs:prediction` 返回 133 条，前几条都相关。
  5. `get_paper`：候选库里已有摘要就直接返回，不联网；否则先问 S2，S2 没有摘要而有 arXiv 号时从 arXiv 补摘要；S2 不可用或不认识的 `ARXIV:` id 改问 arXiv；都查不到就返回 NOT FOUND，不进候选库。
  6. 工具返回里每篇的格式：`id | year | venue | citations`、标题、摘要前 200 字符；未知值写 `unknown`，arXiv 的 venue 写 `none (arXiv preprint)`。`limit` 超过 20 时降到 20。
- 理由：工厂加钩子不需要在步骤 04 实现步骤 05 的预算和日志，也不会挡住它；文本形式的错误让 agent 能自己改道，而不是让整张图失败。
- 影响：步骤 05 的 agent 用 `make_literature_tools(session)` 再加自己的 `select_papers`；脚本版 scout 可以直接用客户端（`ArxivClient.search`、`ScholarClient.search`）。

## D-039 文献 HTTP 层的细则（2026-12-04，生效）
- 背景：步骤 04 只写了"429/5xx 退避（有 Retry-After 就遵守，最多 4 次）、磁盘缓存 7 天、限速"。没有规定：超时和连接错误怎么办；Retry-After 很长（比如 1 小时）怎么办；哪些响应进缓存；User-Agent 里的联系方式有中文怎么办。
- 决定：
  1. 重试对象：HTTP 429、5xx、超时、连接/协议错误；最多 4 次；等待时间优先用 `Retry-After`（秒数或 HTTP 日期），没有就按 3、6、12、24 秒。`Retry-After` 超过 120 秒时不重试，立刻报 `SourceUnavailable` 并写明要等多久，不让一次检索卡住一小时。404 → `PaperNotFound`；其余 4xx → `LiteratureRequestError`，都不重试。
  2. 限速：每个服务一个进程级的限速器（S2 有密钥 1.1 秒、无密钥 3 秒；arXiv 3 秒），同一进程里的多个客户端共用。
  3. 缓存：`cache/literature/<服务>/`，键 = URL + 参数的规范 JSON（不含请求头，所以密钥不会进键或文件）；只缓存 HTTP 200；解析失败或 arXiv 返回错误条目时删除该条缓存再报错；读到坏文件打印警告后当作未命中。缓存命中的记录 `access_mode="cache"`，`retrieved_at` 是服务当初返回的时间。
  4. `User-Agent` 用 `config.user_agent()`，去掉非 ASCII 字符（httpx 发 HTTP 头只接受 ASCII，`PAPERTRAIL_CONTACT` 里有中文名会让每个请求都报错）。
- 理由：正确 > 简单。超时与 429 一样是暂时的；长时间睡眠对 agent 和界面都不可接受；不可读的响应如果进了缓存，7 天内会一直重放同一个错误。
- 影响：所有常量在 `config.py`（`LITERATURE_*`、`S2_*`、`ARXIV_*`）；测试用注入的时钟和 `sleep`，不真的等。

## D-040 测试夹具分两处：`tests/fixtures/raw/`（探测脚本的最新原始返回）与 `tests/fixtures/literature/`（测试用的冻结副本）（2026-12-04，生效）
- 背景：SPEC §7 要求"把真实返回裁剪后存成 tests/fixtures/"；步骤文件要求探测脚本把原始返回存到 `tests/fixtures/raw/`。验收命令先跑探测脚本、再跑测试；arXiv 的总数和排序、S2 的引用数都会随时间变化，探测一重跑，固定了具体数值的测试就会失败。
- 选项：A 测试直接读 `raw/`，只断言不随时间变的性质；B 探测脚本不覆盖已有文件；C 测试读一份冻结副本，探测脚本照常覆盖 `raw/`。
- 决定：C。`tests/fixtures/literature/` 存 2026-12-04 捕获的原样副本（文件都在 12 KB 以下，没有裁剪）；只有"S2 检索返回的解析"这个待定测试读 `raw/`，一旦探测捕获到真实的检索返回，测试就会自动启用。
- 理由：A 会让测试变得很弱，B 会让重跑探测看不到新的结果，C 两头都顾到。
- 影响：要更新夹具时，把 `raw/` 里的新文件复制到 `literature/`，并改测试里的期望值。

## D-041 失败日志的统一写入函数与新的 `detected_by` 取值 `build_agent`（2026-12-04，生效）
- 背景：D-033 把"两次都不合 schema"写进 `eval/failures.jsonl` 的代码放在网关的私有方法里。步骤 04 的工具和薄切片也要写失败案例。另外，夜间无人值守构建中，有些问题是编码代理审读输出时发现的：既不是系统自己发现的（`runtime`/`guard`/`audit`），也不是人发现的（`human`）。
- 决定：
  1. 新增 `papertrail.store.append_failure(...)`：字段按 PROTOCOL §7，`type`、`detected_by`、`status`、`severity` 不在允许范围内就报错。网关的 D-033 记录改为调用它，格式不变（原有测试照常通过）。
  2. `detected_by` 新增 `build_agent`：构建用的编码代理（Claude Code）审读真实输出时发现、人还没核实的问题。人核实后可以改成 `human`。PROTOCOL §7 已同步。
  3. 薄切片按（stage, type, summary）去重：重跑时，从缓存回放出相同的文字，不会把同一条发现再写一遍。
- 理由：写成 `human` 是不实的记录；评估报告要区分"系统自己发现了没有"。
- 影响：步骤 13 的 `failures add` 应调用 `append_failure`，并接受 `build_agent`。

## D-042 端到端薄切片的做法（2026-12-04，生效）
- 背景：步骤文件写"用 reference/style_lint.py 打分、用 reference/quality_guard.py 检查"；而步骤 08/09 已把它们移植进 `src/papertrail/tools/`，并证明默认配置下结果相同。
- 决定：
  1. 打分和守卫用移植版（`papertrail.tools.style_lint.lint`、`papertrail.tools.quality.check_revision`，严格模式）。不用参考版，因为参考模块要改 `sys.path` 才能导入。
  2. 只用 arXiv（D-036）：`search_arxiv` 工具检索 "bitcoin price prediction machine learning"（`date_from` 取 DEV-01 的 `year_from` 2018），取前 5 篇带摘要的论文，代码按顺序编为 S01–S05。
  3. 写作用一个小提示词 `thin_slice_related_work`：中性的学术写作要求，不含风格规则（D-007），与 `thin_slice.py` 一起在步骤 11 后删除。修改用 PROMPTS_V1 §14 的 `revise_targeted_block`（原文照搬，步骤 09 复用），只把句子级的发现发给它；段落级发现（对称、连接词密度）留给步骤 09 的 `revise_targeted_section`。
  4. "有没有改善"看加权问题数，不只看密度：密度在文字变长时也会下降。第一次运行时脚本只看密度，把"9.88 → 9.80"当成了改善，实际问题数没变（DEVLOG 有记录），已改正。
  5. 所有产物写进一个运行目录（`runs/<run_id>/sources.json`、`thin_slice/*`），两次 writer 调用都经过网关，并绑定到该运行。
- 理由：薄切片要暴露接口之间的问题，所以它用的必须是系统真正会用的那些模块。
- 影响：步骤 11 完成后删除 `scripts/thin_slice.py` 和 `src/papertrail/prompts/thin_slice_related_work.md`。

## D-043 agent 的每一轮模型调用经网关记账并缓存：`LLMGateway.call_external` + `GatewayBookingMiddleware`（2026-12-04，生效）
- 背景：步骤 05 要求 scout agent 的模型调用"同样走网关记账"，并加测试断言账本行数；常见问题表点名了"`create_agent` 直接拿了模型对象，绕过了网关"。`create_agent`（langchain 1.3.18）自己调用模型；读安装版源码确认：模型节点在每次调用外面依次套上中间件的 `wrap_model_call(request, handler)`，`handler(request)` 才真正绑定工具并调用模型。
- 选项：
  - A：包装一个自定义 `BaseChatModel`，在 `_generate` 里记账；
  - B：`AgentMiddleware.wrap_model_call` 中间件，把每一轮交给网关的一个新公开方法记账；
  - 缓存：C 不缓存 agent 的调用；D 缓存（键 = 模型 + 参数 + 提示词 id/版本/正文哈希 + 完整请求）。
- 决定：B + D。
  1. 网关新增 `call_external(role, prompt_id, request, send, input_chars, cache=True, node=None) -> (output, CallRecord)`：调用前按"估算输入 + 角色最大输出"检查两个上限并预留；`send()` 由调用方提供（中间件里就是 `handler(request)`）；限流/5xx/超时/连接错误按网关同样的规则重试；每次尝试一行账本；截断（`finish_reason=length`）和拒答先记账再抛错、不缓存；缓存命中不调用 `send`、记 `cache_hit=true`、$0。另加 `agent_chat_model(role)`（给 `create_agent` 的模型对象，与网关同一套参数）和 `usage_from_message`。
  2. `papertrail.agents.booking.GatewayBookingMiddleware`：请求的"身份"= 系统提示词、每条消息的类型/内容/名称/工具调用（id、名称、参数）/tool_call_id、工具的 OpenAI schema、tool_choice、model_settings；LangChain 每次随机生成的消息 id、用量和响应元数据不算在内。回复消息以 `message_to_dict` 存进缓存，命中时原样恢复。
  3. 关掉并行工具调用（`parallel_tool_calls=False`，经 `model_settings` 传给 `bind_tools`）：每轮只调一个工具，工具按固定顺序执行，回复里"剩余预算、已用查询"这类文字可复现，下一轮的请求也就可复现。代价是轮数多一些（每轮的输入大部分命中 OpenAI 的输入缓存）。
  4. `stop_when`：每轮之前问一次；agent 已登记选择（或被最终拒绝）时不再调用模型，返回空结果加 `Command(update={"jump_to": "end"})` 结束循环，不伪造任何消息。离线验证：在 `select_papers` 之后少一次模型调用。
- 理由：B 不改模型类，工具绑定、消息转换都仍由 LangChain 自己做；网关的预算、重试、账本规则只有一份实现。D 让同一份 brief 重跑时不花钱且得到同一条轨迹（真实验证：`scout --scout agent` DEV-01 的验收重跑 7 轮全部命中缓存，$0）。
- 已知局限：重放要求工具返回的文字完全相同。Semantic Scholar 无密钥时时而 429、时而 200，返回一变，后面的请求就全变，会重新花钱并得到另一条轨迹（真实发生过一次，DEVLOG 步骤 05 的运行 6）。
- 影响：步骤 09B 的重写 agent 直接复用 `GatewayBookingMiddleware`（换 `prompt_id`、`stop_when`）。测试：`tests/test_scout.py` 断言账本行数、角色、prompt_id、成本，重跑全部命中缓存且模型不被调用；另用离线 HTTP 跑通真实的 `ChatOpenAI` 类，检查请求体里的 `parallel_tool_calls: false`。

## D-044 脚本版 scout 的 venue 规则里"相关"的含义，以及 arXiv 查询过长时放宽一次（2026-12-04，生效）
- 背景：SPEC §8 与步骤文件："带 venue 的先试，少于 5 篇相关结果则去掉 venue 重查"。脚本版没有模型来判断"相关"。真实返回（`tests/fixtures/literature/s2_search_venue.json`，`venue=ICAIF`）：5 篇里只有 1 篇讲比特币价格，其余是股票、NFT、外汇。如果只数返回条数，5 篇就"够了"，不会放宽。
- 选项（相关）：A 只数返回条数；B 每次放宽前多调一次 judge 判断；C 标题加摘要包含查询的全部关键词（去停用词，按词干前缀匹配：`prediction` 匹配 `predictor`）。
- 决定：C。真实夹具上 C 判出 1 篇相关（"Is BTC Enough? ..."，确实相关），于是放宽。
- 另一条（第一次真实运行后加的）：arXiv 检索要求每个关键词都出现在摘要里（D-038），`scout_queries@v1` 给的 6–7 个词的查询大多 0 结果。除了把提示词改成 2–4 个词（v2）之外，代码加一道确定性的保险：多于 3 个关键词的 arXiv 查询返回少于 3 篇时，用它的前 3 个关键词（提示词要求核心主题词在最前）再查一次，查询日志记 `broadened_from` 和原因，并写一条事件。
- 理由：C 不花钱、可复现，偏严（宁可多放宽；放宽只是多拿候选，最终由 `scout_rank` 判断）；B 增加调用和复杂度。放宽查询这一条对应 `search_arxiv` 工具说明里给 agent 的"查不到就去掉一个词"，脚本版只能由代码来做。
- 影响：常量在 `config.py`（`SCOUT_VENUE_MIN_RELEVANT`、`SCOUT_ARXIV_BROADEN_BELOW`、`SCOUT_ARXIV_BROADEN_TO`）。回归测试用第一次真实运行捕获的 0 结果返回 `tests/fixtures/literature/arxiv_no_results.xml`（真实返回原样冻结，不是编造的）。

## D-045 选择的组合检查用模型给出的 `kind` 标签；任何问题都允许改选一次（2026-12-04，生效）
- 背景：常见问题表要求在 `select_papers` 里校验"方法类不少于 3 篇"，不满足返回提示让它重选一次；SPEC §8 还要求至少 1 篇综述或评测、尽量含近 3 年。代码要数"方法类"，就得知道每篇是什么类型。步骤文件对"选出的 id 不在候选库、剔除后不足下限"写的是直接转脚本版。
- 选项（类型从哪来）：A 代码按标题关键词判断（survey/review/benchmark…）；B 让模型给每篇选择标一个 `kind`（method / survey / evaluation / dataset / other），代码数标签。
- 决定：B。`PaperChoiceDraft` 新增必填字段 `kind`（因此 `select_papers` 的参数比 PROMPTS_V1 §1 多一个字段，`scout_agent` 与 `scout_rank` 提示词各加一句）。检查规则（`check_selection`）：
  1. id 不在候选库 → 剔除；同一篇论文换个写法再选一次 → 剔除；剩下的少于下限是"硬问题"。
  2. 多于上限、方法类少于 3、没有综述或评测、候选里有近 3 年（当前年份往前数 3 年，含当年）的论文却一篇没选，是"软问题"。
  3. agent：第一次有任何问题（软或硬）都退回并列出问题，允许改选一次；第二次仍有硬问题 → 最终拒绝，循环结束，转脚本版并记失败案例；第二次只有软问题 → 接受，问题写进 warnings；多于上限时按模型给的顺序截取前 N 篇。
  4. 脚本版：只调一次 `scout_rank`，不重问；软问题写进 warnings；硬问题直接报错（`ScoutError`），这一阶段失败，不用不相关的论文凑数。
- 与步骤文件的差异：剔除后不足下限时，步骤文件写"转脚本版"，这里先给 agent 一次改正的机会，第二次仍不足才转。理由：与组合问题的处理一致，并且剔除只说明某几个 id 写错了，不说明整个检索失败。
- 理由：类型是语义判断，标题关键词判断不了"评测类"；B 的标签同时存档（`search_log.json` 的 `selection.papers[].kind`），人能核对。
- 影响：SPEC §4 Draft 表与 §8 已注明；DEV-03 的真实运行里，第一次选择没有综述或评测被退回，agent 又查了一次，第二次加入一篇评测论文后被接受。

## D-046 scout agent 的工具调用预算、步数上限与兜底条件（2026-12-04，生效）
- 背景：步骤文件要求工具内部扣减调用次数、`recursion_limit` 约 25、超步数 / 不调 `select_papers` / id 不在候选库剔除后不足下限时转脚本版并记失败案例；没给预算的具体数字。
- 实测事实（离线脚本，安装版 langgraph 1.2.11）：每轮一个工具调用时，k 轮工具调用要 2k+1 步；`recursion_limit=25` 时最多 11 轮，第 12 轮就会抛 `GraphRecursionError`。
- 决定：
  1. 预算：full 模式 8 次（search_papers、search_arxiv、get_paper 计数，`select_papers` 不计），quick 模式 6 次。8 次检索 + 1 次选择 + 1 次改选 + 1 次被预算拒绝的调用 = 11 轮，正好在步数上限内。预算用完后，工具不执行，返回以 `ERROR: budget used up, call select_papers now` 开头的文字。
  2. 每次工具返回末尾附一行"剩余几次、已用过哪些查询"（常见问题表：防止反复用相近的词）。
  3. 兜底条件：`GraphRecursionError`；循环结束时没有被接受的选择（从没调 `select_papers`，或第二次仍被拒绝）；agent 的模型调用最终失败（`LLMCallError`，例如 D-049 之前的 400）。`BudgetExceeded` 和配置错误不兜底，直接让阶段失败：继续花钱或配置坏了都不该由脚本版掩盖。
  4. 兜底时新建一个会话跑脚本版，但继承"Semantic Scholar 已不可用"的状态（不再白等 45 秒）；agent 自己的查询日志、选择尝试和完整对话照样存档（`search_log.json` 的 `agent` 部分、`scout_agent_messages.json`）。每次兜底在 `eval/failures.jsonl` 记一条 `agent_fallback`（`detected_by=runtime`）。
- 理由：预算和步数上限两道闸互相配合，预算先起作用，步数上限只在模型不理会预算时兜住；兜底条件只针对 agent 自身的失败。
- 影响：数字在 `config.MODE_PARAMS` 与 `config.SCOUT_AGENT_RECURSION_LIMIT`。真实运行：DEV-01 用了 5–6 次、DEV-03 用了 6 次，都没碰到预算和步数上限。

## D-047 证据的编号与丢弃项的存放（2026-12-04，生效）
- 背景：步骤文件："通过的编号为 `E03-1` 这样的 id"，输出 `evidence.json` 和统计；SPEC §8："不合格的丢弃并计数"。`evidence_from_draft` 按模型给出的位置编号，包括没通过的条目，所以直接用会在通过的条目之间留下空号；丢弃的条目要留给失败分析。
- 选项：A `evidence.json` 存全部条目（含 `verbatim_ok=false`），编号带空号；B `evidence.json` 只存通过的条目，按模型给出的顺序连续编号；丢弃的条目另存，不给证据 id。
- 决定：B。
  - 规则：引句经 Unicode NFC 和空白规范化后必须是摘要的子串（`is_verbatim_quote`），不做"近似匹配"；同一来源完全相同的引句只保留第一条；每篇最多保留 5 条（SPEC §8 的 2–5，`config.EVIDENCE_MAX_ITEMS`）。
  - `evidence_report.json`：每篇来源返回几条、保留几条、丢弃几条、证据 id、调用花费和是否命中缓存；每条丢弃项的来源、在模型回复里的位置、引句、转述、原因（`not_verbatim` / `duplicate` / `over_limit`）和"差在哪里"的诊断（只差大小写、只差引号或破折号、只差标点空格、含省略号、改写或拼接）。诊断只用于分析，检查本身从不放宽。
  - 每条 `not_verbatim` 丢弃项在 `eval/failures.jsonl` 记一条 `evidence_not_verbatim`（`detected_by=guard`）。
- 理由：被丢弃的条目没有 id，就不可能被任何论断引用（比"有 id 但 `verbatim_ok=false`"更安全）；`evidence.json` 里全部 `verbatim_ok=true`，验收条件可以直接检查。
- 影响：步骤 06–07 只读 `evidence.json`。真实运行里 5 次 read（另有 4 次整次由缓存重放，不计）共返回 171 条证据，0 条被丢弃（`gpt-5.4-nano` 给的引句全部逐字），所以丢弃路径目前只有离线测试覆盖。

## D-048 `scout` 命令、运行模式参数与几个新的存档文件（2026-12-04，生效）
- 背景：SPEC §11 的命令是 `scout --brief <file> --scout agent|scripted`；SPEC §13 的模式参数只有来源数上限（quick 5、full 12），没有下限和 agent 的工具预算；SPEC §5 的文件表没有候选库、agent 对话和证据统计。
- 决定：
  1. 命令多一个 `--mode quick|full`（默认 full，6–12 篇）；模式参数集中在 `config.MODE_PARAMS`：quick 4–5 篇（下限 4 是为了能满足"3 篇方法 + 1 篇综述或评测"）、full 6–12 篇；工具预算见 D-046；修改轮数、目标耗时与成本按 SPEC §13 抄入。
  2. 命令依次跑 intake、scout、read，打印 run_id、查询日志摘要（每次查询的工具、过滤条件、返回数、是否缓存、venue 的处理）、来源表（键、年份、venue 或 arXiv 号、类型、有无摘要、证据数、标题、链接）、证据统计、按阶段的成本和总耗时。结束后 manifest 状态记 `interrupted`，并写一条事件说明"scout 命令只跑到 read，步骤 06 用 `ideate --run-id` 接着跑"。不用 `completed`，因为整条流水线并没有跑完。
  3. 新存档文件：`candidates.json`（产生选择的那个会话里工具返回过的全部论文，选择就是对照它检查的）、`scout_agent_messages.json`（agent 的完整对话，含系统提示词）、`evidence_report.json`（D-047）。
  4. 新增 `papertrail.store.append_failure_once`：同一任务、阶段、类型、摘要已经记过就不再追加。从缓存重放出来的同一失败只算一个案例（与步骤 04 薄切片的做法相同，D-041）。
- 理由：模式参数只放在 `config.py`（CLAUDE.md 约定）；这些文件都是审计和失败分析需要的原始材料。
- 影响：SPEC §5、§13 已同步。

## D-049 agent 角色的推理强度改为 `none`：Chat Completions 不接受"函数工具 + 推理强度"（2026-12-04，生效；修改 D-028 中 agent 一项）
- 背景：第一次真实运行 scout agent（运行 `20261203-190511-dev-01-c9da`），第一轮就返回 HTTP 400："Function tools with reasoning_effort are not supported for gpt-5.4-mini in /v1/chat/completions. To use function tools, use /v1/responses or set reasoning_effort to 'none'."。兜底按设计生效（转脚本版，因为缓存命中，花费 $0），并自动记了一条 `agent_fallback`。步骤 03 的能力探测只测了结构化输出，没有测"带工具"的调用，所以没有发现。
- 选项：A agent 角色改用 Responses API（保留推理）；B agent 角色在 Chat Completions 上传 `reasoning_effort="none"`。
- 决定：B（`config.ROLE_PARAMS["agent"].reasoning_effort = "none"`）。writer 和 judge 不变（仍是 low，它们不带工具）。
- 理由：B 是报错信息本身给出的做法，只改一个配置值；不产生推理 token，更便宜。A 要处理 Responses API 在 `store=False` 下多轮对话回传推理条目的问题（D-029 已决定不存 OpenAI 侧的对话），改动和风险都大得多。按 正确 > 简单 > 省钱 选 B。
- 验证：改后 DEV-01、DEV-03 的 agent 都跑通（DEVLOG 步骤 05）；离线测试断言 agent 请求体里 `reasoning_effort` 为 `none`。能力探测按"每个模型的第一个角色"测推理强度（mini 的第一个角色是 writer，仍测 low），所以 `capabilities.json` 不受影响。
- 影响：步骤 09B 的重写 agent 同样是 agent 角色、同样带工具，直接适用。SPEC §6 已注明。以后若要给 agent 推理能力，再评估 A。

## D-050 查新：检索方式、对比名单、给 judge 看之前编号，以及近邻论文并入来源的方式（2026-12-04，生效）
- 背景：步骤 06 要求每个候选想法做查新：`novelty_queries` 出 2 个检索词 → 用步骤 04 的工具检索（S2 优先，失败用 arXiv）→ 取最相关的 5–8 篇（已在来源里的论文也保留）→ `novelty_judge`；`closest_prior` 若不在来源里，就并入来源（新编号）并补抽证据。SPEC 没有说：
  - "最相关"怎么算；
  - judge 用键作答，而新论文这时还没有键；
  - 并入来源写到哪里。直接改 `sources.json`、`evidence.json`，scout 与 read 阶段记录的输出指纹就对不上，它们的复用与续跑判断会失效。
- 选项：
  - 并入方式：A 直接追加进 `sources.json`、`evidence.json`，同时改写 scout/read 的指纹；B 版本化文件（`sources_v2.json` …），读者要知道取哪一版；C ideate 阶段自己的文件 `novelty_sources.json`、`novelty_evidence.json`，再加一个返回并集的读取函数。
  - "最相关"：A 再调一次 judge 排序；B 关键词重合度打分；C 按服务返回的相关性顺序，两条检索词的结果交错排列。
  - 编号：A 只给进入 `closest_prior` 的论文编号（做不到：judge 作答前就要看到键）；B judge 看到的每篇新论文先编号，同一论文在整个阶段同一个键，只有进入 `closest_prior` 的并入来源。
- 决定：并入方式 C，"最相关" C，编号 B。具体做法：
  1. 检索：每个检索词先问 S2，不带 venue 和年份过滤（已有工作不论出处与年份都算）；S2 不可用后本会话只用 arXiv（与 scout 相同，D-036）。arXiv 要求每个词都在摘要里（D-038），返回少于 3 篇时，依次去掉一个关键词再查：从最后一个词开始，第一个（核心主题词）不去，某次到 3 篇就停，最多 3 次；每次放宽都写进查询日志（`broadened_from`）和事件。
     - 这与 scout 的"保留前 3 个词"（D-044）不同。原因见 DEVLOG 步骤 06：DEV-02 的 'bitcoin leakage embargo evaluation' 按 D-044 放宽成 'bitcoin leakage embargo'，留下的正是查不到东西的词；逐个去掉以后，'bitcoin leakage evaluation' 找到了讨论评估泄漏的论文。
  2. 对比名单：最多 8 篇（`config.NOVELTY_MAX_COMPARED`）。
     - 想法的"空白"所引来源（按引用顺序，最多 3 个）如果不在检索结果里，补在最后。
     - 其余位置是检索结果：两条检索词各按服务的相关性顺序交错排列，去重。
     - 已经是来源的论文保留原键（"已经在来源里的论文也保留在对比名单中"）。
     - 少于 5 篇时如实记为"对比偏少"的警告，不凑数。
  3. 编号：judge 看到的每篇不是来源的论文，在给 judge 看之前就分配下一个空闲键，接在 scout 的键之后。同一论文在本阶段内（按 id、别名和 D-037 的合并规则判断）始终用同一个键。
     - 只有进入某个想法 `closest_prior` 的新论文才并入来源，所以并集的键可能不连续，例如 S01–S07 之后是 S08、S12、S15、S16。参考文献编号由 finalize 按引用顺序生成，不受影响。
     - 如果后来的检索发现两个键是同一篇论文，保留较小的键，`closest_prior` 改用它（`novelty.json` 的 `same_paper_keys`）。
  4. 并入：
     - `novelty_sources.json`：`Source` 记录，`selected_reason` 写明它是哪些想法的最接近工作；
     - `novelty_evidence.json`、`novelty_evidence_report.json`：证据由与 read 阶段同一个函数 `extract_evidence` 抽取，逐字检查相同；
     - `sources.json`、`evidence.json` 永远不改。
  5. 读取：之后所有阶段通过 `papertrail.nodes.run_data` 的 `run_sources(store)`、`run_evidence(store)` 读取并集（另有 `run_ideas`、`run_choice`）。访问器检查以下几项，不满足就报错：
     - 键与证据 id 唯一；
     - 每条证据都属于并集中的来源；
     - novelty 文件正是已完成的 ideate 阶段写下的那一份（与 manifest 里的指纹核对）。
- 理由：
  - 并入：A 改变了 scout/read 的产物，它们的复用判断随之失效；而重新检索会因为 S2 时好时坏而分叉、重新花钱（D-043）。B 要求每个读者都知道版本号。C 不碰上游，读者只调一个函数。
  - 最相关：A 多花钱，B 要另一套启发式规则；C 免费、可复现，交错排列保证两条检索词都有代表。
  - 编号：judge 用键作答，B 是唯一可行的做法。
- 影响：
  - 步骤 07 必须用 `run_sources` / `run_evidence` / `run_ideas` / `run_choice` 读取，不能只读 `sources.json`、`evidence.json`。
  - 一次查新：S2 不可用时先有一次约 45 秒的退避，再加若干次 arXiv 请求（每次间隔 3 秒）。今晚 ideate 一次约 1–2 分钟。
  - SPEC §5、§8 已同步。

## D-051 `idea.json` 的格式（`IdeaChoice`），以及选了 `likely_already_done` 想法时的警告（2026-12-04，生效）
- 背景：SPEC §5 列了 `idea.json`，§4 没有对应的模型。步骤文件要求：用户坚持选 `likely_already_done` 的想法时，在 `idea.json` 里记录警告，后续论文不得声称新颖。`Idea` 模型没有放警告的字段。
- 选项：A `idea.json` 就是被选中的 `Idea`；B 新增存档模型 `IdeaChoice`，字段为：`idea`、`chosen_by`（auto/user）、`method`（auto_rule/choice_option/terminal/interrupt）、`reason`、`novelty_claim_forbidden`、`warnings`、`candidates_sha256`、`chosen_at`。
- 决定：B。校验规则：
  - 被选的想法必须已有查新结论；
  - `chosen_by=auto` 与 `method=auto_rule` 成对出现；
  - `likely_already_done` 不能由 `--auto` 选出；人选了它，就必须 `novelty_claim_forbidden=true` 并附警告（"present it as a re-examination"）；其他结论不得设这个标志；
  - `no_close_match_found` 另记一条警告："没找到接近的"不等于证明新颖，论文不得自称第一个；
  - 写盘时带上证据上下文校验，gap 引用的证据必须存在。
- 理由：A 放不下警告与来历。B 让步骤 07 只看一个布尔值就能决定写作约束（不得声称新颖），同时保留了是谁、通过什么方式、为什么选的。
- 影响：SPEC §4 新增 `IdeaChoice`，`tests/samples.py` 加了样例。步骤 07 的 plan/draft 要读 `novelty_claim_forbidden` 和 `warnings`。

## D-052 选择的实现：生成与等待分成 ideate、pick_idea 两个阶段；`decide` 函数；命令行的 `--auto`、`--choice N` 与终端提问（2026-12-04，生效）
- 背景：
  - 步骤文件：`pick_idea` 只做两件事，`interrupt()` 交出候选，恢复后记录选择；命令行下用编号选择，`--auto` 按规则选。
  - LangGraph 的 `interrupt()` 在恢复时会把整个节点从头重跑（本机安装的 langgraph 1.2.11 源码与离线实验 `build/scratch06/` 都确认：恢复后 pick 节点执行了 2 次，ideate 节点 1 次）。
  - 今晚的规则：任何命令都不能等键盘输入。
- 选项（终端）：A 只支持 `--auto`；B `--auto`、`--choice N`、终端提问三种，标准输入不是交互终端时不提问。
- 决定：B。具体：
  1. ideate（花钱）与 pick_idea 是两个阶段，各有输入哈希与产物。pick_idea 在 `decide` 返回之前不写任何东西（不写事件、不标阶段状态），所以在 LangGraph 里 `interrupt()` 之后从头重跑是安全的。
  2. `run_pick_idea(store, decide, *, override=False)` 的 `decide` 接收 `ChoiceRequest`，返回 `ChoiceAnswer`。`ChoiceRequest` 包含候选、查新结论、最接近工作的标题和 `--auto` 规则的建议；它的 `payload()` 是可 JSON 序列化的字典，也就是交给 `interrupt` 的值。
     - 现成的 `decide` 有三个：`auto_decider`、`fixed_decider(N)`、`interrupt_decider`。
     - `interrupt_decider` 内部调用 `langgraph.types.interrupt`，恢复值可以是 "I2"、2、"2" 或 `{"idea_id": "I2"}`。
     - 步骤 11 的 pick_idea 节点直接用 `interrupt_decider`。离线测试用一个两节点的图（`InMemorySaver` + `Command(resume=...)`）证明：ideate 只执行 1 次，恢复后没有任何模型调用，pick_idea 的事件只写了一次；新进程从存档续跑时不再提问。
  3. `--auto` 规则：排除 `likely_already_done`，其余取 judge 分数最高者；缺分视为最低；平分时取靠前的。全部被排除就不选（`NoIdeaPicked`，退出码 1），提示换方向（改 brief 后重新 scout），并说明也可以用 `--choice N` 坚持选（会记录警告）。
  4. 命令行：`--auto` 与 `--choice N` 互斥（argparse 互斥组）。两者都不给时，只有标准输入是交互终端才提问：
     - 回车取 `--auto` 的建议；q 退出；答案无法识别时最多问 3 次；选 `likely_already_done` 的想法要再输入 y 确认；
     - 标准输入不是终端，或输入已结束时，立即退出（退出码 2），提示 "use --auto or pass --choice N"；
     - 候选照常打印，方便接着用 `--choice`。
  5. 已记录的选择：
     - `ideas.json` 没变就复用，不再提问；`--auto` 也保留已有的选择，规则不覆盖人做的决定；
     - `--choice N` 与记录不同时覆盖，事件里记下"replaces I1"；
     - `ideas.json` 变了（例如重新生成），旧选择失效，要重新选。
- 理由：B 覆盖了演示（终端里点选）、脚本与夜间构建（`--choice`、`--auto`）和步骤 11 的图（`interrupt`）三种用法，而且没有一种会卡住。
- 影响：SPEC §8、§11 已同步。步骤 11 的图里，ideate 和 pick_idea 各是一个节点，`thread_id` 用 `run_id`。

## D-053 节点自己的检查与"重问一次"：网关的 follow-up 消息与 `check_retry`；ideate 阶段的各项检查（2026-12-04，生效）
- 背景：步骤 06 要求校验候选引用的证据 id 都存在；任务说明要求"带着具体错误重问一次，否则丢弃该想法并记录"。网关只对 schema 校验失败重问（D-027），而证据 id 是否存在要看本次运行的证据，schema 本身不知道；`ideas_from_draft` 遇到问题时，整批想法一起失败。
- 选项：
  - A 让 `IdeationDraft` 的校验读上下文，由网关的 schema 重问处理。第二次仍不合格就整次调用失败，所有想法一起丢掉。
  - B 另写一个单轮的"修正"提示词。要复述整个任务，模型也看不到自己上一次的回答。
  - C 给网关的 `call_structured` 加 `followup` 参数：在渲染后的提示词之后追加 (assistant, 上一次回复的 JSON) 和 (user, 问题说明) 两条消息，节点据此重问一次。
- 决定：C。具体：
  1. 网关：`followup` 只接受 assistant、user 两种角色和非空文本。它是缓存键的一部分，但只在提供时才加入，所以不带 `followup` 的调用，缓存键与以前完全相同（有测试断言），已有的缓存全部继续有效。
  2. 问题说明用一个带版本的提示词 `check_retry`，与 `schema_retry` 同类。
  3. ideate 对想法的检查：
     - 每个想法的 `gap_evidence_ids` 非空，每个 id 原样存在于本次证据中，对应证据 `verbatim_ok`；
     - 有问题就重问一次；第二次仍有问题的想法丢弃，写进 `ideation_report.json`、事件和 failures。丢弃的是整个想法，而不是删掉坏 id 后保留想法，因为 gap 的文字可能正是建立在那个 id 上；
     - 用户自己的想法（refine 的第一个）被丢弃时，整个阶段失败：变体不能代替它；
     - 一个想法也不剩时，阶段失败；
     - 多于 3 个想法时只取前 3 个，并记录。
  4. `novelty_queries`：按 arXiv 的方式（去掉停用词）数每个检索词的关键词，必须是 2–4 个，否则重问一次；仍不合格就照用，记一条警告，靠逐词放宽（D-050）兜底。
  5. `novelty_judge`，下列情况都重问一次：
     - `closest_prior` 里有没给它看过的键；
     - 结论是 `likely_already_done` 或 `related_work_exists`，却一篇也没点名；
     - `likely_already_done` 的分数高于 3（与"可辩护程度"自相矛盾，`config.NOVELTY_DONE_MAX_SCORE`）。

     重问之后仍有没看过的键，就删掉这些键、保留结论，并记一条 `novelty_miss` 失败案例；`closest_prior` 超过 3 个时只取前 3 个。
  6. 名称检查（步骤文件常见问题表里的可选项）：
     - 检查想法文本里的缩写、驼峰词和句中的大写词，在证据（引句与转述）、来源标题和 brief 中都找不到的，列为警告，不删除；
     - 下列不算名称：我们自己的编号（E03-2、S03、I2），常见的行情代码与指标名（BTC、USD、AUC、F1、MCC、Sharpe 等）。
- 理由：A 会因为一个想法有问题而丢掉全部想法。B 既要复述任务，模型也看不到自己的上一次回答。C 与网关已有的 schema 重问是同一种对话方式，改动小，能缓存，能测试。
- 影响：
  - 步骤 07 的 plan（"不合格带着具体错误重问一次"）可以直接用 `followup` + `check_retry`。
  - 第 4、5 项和第 6 项的通用词表，是第一次真实运行以后加的（DEVLOG 步骤 06），所以 ideate 阶段的版本号升到 3，提示词 `novelty_queries` 与 `novelty_judge` 升到 v2。
  - SPEC §6 的接口说明已同步。

## D-054 v0 的存档方式：核查前的初稿、strategy 标签、parent_id 与冻结规则（2026-12-04，生效）
- 背景：步骤 07 要求"冻结 v0：写 `versions/v0.json`、`v0.md`，之后任何代码路径都不得修改它"。SPEC §4 的 `DraftVersion.strategy` 有 `draft` 和 `repair` 两个取值，但没说 v0 用哪个；核查前的初稿放哪里、v0 的 `parent_id` 填什么、v0 存在以后上游阶段的输入变了怎么办，都没有规定。
- 选项：
  - 核查前的初稿：A 也写进 `versions/`（如 `versions/d0.json`，只写一次）；B 写成运行目录下的 `draft.json`、`draft.md`（draft 阶段的产物）。
  - v0 的 strategy：A 一律 `draft`；B 核查没有改动时 `draft`，有句子被修复或删除时 `repair`。
  - v0 的 `parent_id`：A 填 `draft`；B 填 None（v0 是版本链的根）。
  - v0 已存在、某个阶段的输入又变了：A 重新生成并在写 v0 时报错；B 阶段直接拒绝运行（`run_data.V0FrozenError`），`papertrail draft` 只报告存档。
- 决定：初稿 B，strategy B，`parent_id` B，冻结 B。具体：
  1. `draft.json` 是一个 `DraftVersion`（`version_id="draft"`、`strategy="draft"`、`accepted=false`，意思是"还没有作为 v0 被接受"），连同 `draft.md`、`draft_report.json` 是 draft 阶段的输出，v0 冻结之前可以因输入变化而重写。
  2. v0 由 verify 阶段写：`versions/v0.json`、`versions/v0.md`，`round=0`，`parent_id=None`，`accepted=true`；核查前后文本相同为 `draft`，否则为 `repair`。初稿与 v0 的哈希都记在 `verify_report.json`（`draft_sha256`、`v0_sha256`）。
  3. `versions/v0.json` 存在以后：plan、draft、verify 三个阶段只要不能复用存档（输入哈希变了），就抛 `V0FrozenError`，什么也不写，所以 `plan.json`、`draft.json` 始终是做出 v0 的那一份。`papertrail draft` 看到 v0 已存在且 verify 已完成，就只打印存档里的结果，不调用任何阶段（提示词以后改了也一样）。唯一的例外是崩溃续跑：verify 阶段状态为未完成且输入哈希相同，重算（全部命中缓存）后文本哈希与已有 v0 相同才算完成，不同就报 `V0FrozenError`。
- 理由：A 方案把初稿放进只写一次的目录，开发中改提示词重跑 draft 阶段就会撞上"已存在"；初稿不是修改链上的版本，放在 `versions/` 里会让步骤 09 读版本时多一个特例。strategy B 让标签本身说明 v0 是否被核查改过。`parent_id` 指向一个不在 `versions/` 里的 id 会误导读者，所以填 None，来历写在报告里。冻结 B 不花冤枉钱：A 要先把 plan、draft 重跑一遍（花钱）才在写 v0 时失败。
- 影响：步骤 09 用 `run_data.read_v0(store)` 读 v0，修改链 `chains/<chain>/versions/O-v1.json` 的 `parent_id` 是 `"v0"`；SPEC §5、§8 已同步。

## D-055 `verify_citations` 的规则细节（2026-12-04，生效）
- 背景：SPEC §7 只列了四项确定性检查（键存在、数字在证据里、结果性表述、无引用的已有工作提示），没有规定标记位置有多严、证据编号写进标记怎么办、没有证据的来源怎么办、数字怎么规范化、百分号怎么处理。
- 决定（`src/papertrail/tools/citations.py`，逐句检查）：
  1. 标记：只允许 `[@S01]` 或 `[@S01; @S04]`，每句一个，紧挨句末的 `.` `!` `?`（后面可以跟右引号或右括号）。句中间的标记（`marker_placement`）、一句多个标记（`multiple_markers`）、写错的标记（`malformed_marker`，如 `[S01]`、`[@S1]`、`[@S01, @S04]`）都是错误。正文里出现来源键或证据编号（`bare_key`，如 "S01 predicts ..."）也是错误：finalize 只把标记换成参考文献编号，读者不该看到我们的编号。
  2. 标记里写了证据编号（`[@E06-2]`）是 `malformed_marker`，但它指向的来源（S06）算作"提到过"：修复时给模型看 S06 的证据，改写可以用 `[@S06]`。这是第一次真实运行之后加的（DEVLOG 步骤 07）。
  3. 键必须是本次运行的来源（`unknown_key`），而且该来源必须有证据（`key_without_evidence`，例如没有摘要、没有抽证据的来源）：否则没有任何东西能支持这句话。
  4. 数字：带引用的句子里每个数字都必须出现在所引来源的证据引句里（只看引句，不看转述，因为引句才是逐字原文）。规范化与质量守卫相同（`quality.plain_numbers`）：先去掉引用标记，千分位逗号去掉（`1,000` = `1000`），末尾的百分号不参与比较（`54.3%` 与 `54.3` 互相匹配）。在此之前先去掉我们自己的编号（`S01`、`E03-2`），否则 "S01" 的 1 会被当成数字（第一次真实运行发现的误报，DEVLOG 步骤 07）。其余是严格的字符串比较：`54.30` 不等于 `54.3`，用英文单词写的数字不检查。无引用句子里的数字不检查（计划里的折数、窗口长度等）。
  5. 结果性表述：用守卫的 `RESULT_CLAIM_RE`，节的范围与守卫的 `PLANNED_SECTIONS` 相同（abstract、methodology、experiments、conclusion）。
  6. 新颖性表述（"novel"、"the first"、"for the first time" 等）：选中的想法 `novelty_claim_forbidden=true` 时是错误（会被修复或删除），否则是警告（查新不是新颖性的证明）。
  7. 警告：没有任何引用、却明显在说已有工作的句子（"prior work"、"previous studies"、"has been shown" 等，`PRIOR_WORK_RE`）。摘要按设计不带引用标记，不做这项警告。
- 理由：标记规则照 SPEC §4"放在句末标点之前"从严执行，因为步骤 09 的守卫和修改审计要依赖"一个句子挂一组来源"；数字规范化与守卫共用一套，修改前后的判断才一致。
- 影响：测试见 `tests/test_citations.py`；SPEC §7 已同步。

## D-056 修复的输出改为逐句的结构化结果，由代码拼回原文（2026-12-04，生效；偏离 PROMPTS_V1 §12 与 SPEC §4 的 Draft 表）
- 背景：PROMPTS_V1 §12 的 `repair` 返回"修改后的整节全文"，要求"其余句子逐字不变"。这条要求只能靠模型自觉；代码要做的是：对齐新旧两段文本，找出改了哪几句、有没有动别的句子、有没有加句子。对齐本身就容易出错（句子拆分、合并、段落重排）。
- 选项：A 照原样返回全文，代码用 difflib 对齐；B 返回逐句的结果 `RepairDraft{items: [{item_id, action: rewrite|delete, text}]}`，代码只替换出问题的句子。
- 决定：B。`RepairItemDraft` 的校验器要求 `rewrite` 带文本、`delete` 不带文本（不合格由网关按 schema 重问一次）；每个问题编号必须恰好回答一次（`check_retry` 重问一次，仍没有回答的句子删除并记录）。
- 改写还要过代码检查（`evaluate_rewrite`），任何一条不过就删掉原句并记录：确定性检查全部通过；只能用原句提到过的来源（不许新增引用）；原句带引用，则改写的每一句都要带标记（绝不改成无引用的断言）；不能与原句相同；以大写字母或数字开头、以句末标点结尾（保证拼回段落后句子边界不变）；不能是标题或多段。通过的带引用改写再送支持度审计，`supported` 或 `partial` 才保留。
- 理由：B 让"其余句子逐字不变"由构造保证，代码简单，可测试（`test_a_repaired_sentence_replaces_only_itself`）。代价是模型只能逐句改，不能顺手调整段落衔接；这一步只要求事实正确，衔接留给步骤 09。
- 影响：`schemas.py` 新增 `RepairDraft`、`RepairItemDraft`；SPEC §4 的 Draft 表已同步（12 不再是纯文本输出）。修复了的句子（severity 1）和删除的句子（severity 2）都写进 `eval/failures.jsonl`，类型按原问题：审计不支持 → `claim_unsupported`（`detected_by=audit`）；数字 → `number_mismatch`；结果性表述 → `status_upgrade`；未知键、无证据的键 → `claim_unsupported`；其余（标记格式、新颖性）→ `other`（这几类 `detected_by=guard`）。

## D-057 开发期间作废 DEV-01 的第一次 v0（2026-12-04，生效，一次性的人工操作）
- 背景：DEV-01 第一次真实运行写出了 v0（`runs/20261203-195706-dev-01-b224`），但生成它的代码有缺陷（DEVLOG 步骤 07 问题表）：数字检查把 "S01" 的 1 当成数字；Experiments 的作者把证据编号写进标记，起草阶段没有检查标记，修复也看不到证据，8 句全部被删，Experiments 从 373 词变成 110 词。v0 只写一次，代码不允许覆盖。
- 选项：A 保留这份有缺陷的 v0，只修代码；B 由编码代理手工把这次的 plan、draft、verify 输出连同 `versions/v0.*` 移到 `runs/<id>/debug/v0-attempt-1/`（附 README 说明原因和原来的阶段记录），从 manifest 删掉这三个阶段的记录，记一条事件，然后用修好的代码重跑；C 把运行复制成一个新的 run id 再跑。
- 决定：B。
- 理由：v0 是下半场所有"修改前"测量的起点，一个因已修复的缺陷而残缺的 v0 不能当起点；这份 v0 还没有被任何后续步骤使用；B 保留了全部原始文件和原因，验收命令仍用同一个 run id。A 让基线带着已知缺陷；C 让验收命令里的 run id 失效。"冻结"约束的是代码路径：`RunStore.write_version` 仍然拒绝覆盖，有测试；这次是有记录的人工存档操作，不是代码路径。
- 影响：第一次尝试写进 `eval/failures.jsonl` 的 23 条记录保留（它们是真实发生的失败），并补上根因。以后同类情况（v0 已被步骤 09 使用之后）不再这样处理，必须先问开发者。

## D-058 支持度审计的细节（2026-12-04，生效）
- 背景：SPEC §8 与 PROMPTS_V1 §11 只规定"每批至多 8 句，交给 judge，逐句结论"。没有规定：每句给哪些证据、模型漏答或多答怎么办、审计记录怎么与 v0 的句子对应、句子里同时说了我们的计划怎么判。
- 决定：
  1. 批大小 8（`config.SUPPORT_AUDIT_BATCH`），最多 3 批同时进行（`config.VERIFY_MAX_WORKERS`）。批的组成按阅读顺序，固定不变，所以重跑命中缓存。
  2. 每个条目给出句子原文和它所引每个来源的全部已核对证据（引句与转述）；来源不存在或没有证据时写明"没有证据"。
  3. 每个条目编号 1–8，回答必须每个编号恰好一次。"Item 3"、"#3"、"3." 这类写法规范化成 "3"（只去掉编号外面的标签，不改任何结论）；仍有缺漏就 `check_retry` 重问一次；再不对，verify 阶段失败，绝不替模型补一个结论。
  4. 提示词加了一句：句子同时描述本文的计划时，只判断它关于被引来源的部分（定位句"与 S08 不同，我们将……"否则总被判为不支持）。
  5. `AuditRecord.target` 是来历标签：草稿句子 `draft/<句 id>`，修复后的句子 `repair/<句 id>`（一次改写有多句时加 `-<k>`）。v0 的每个句子都带着自己的标签，按位置而不是按文本找到审计记录；第一次写的实现按文本查找，测试发现改写后的句子与别处一句相同时会拿错记录（来历记错），已改。v0 里找不到审计记录的带引用句子在最后的检查里删除。
  6. `partial` 保留，在 `audit/support_v0.json` 里标 `spot_check: true` 供人工抽查。
- 已知局限：审计看到的转述是模型写的，可能超出引句（DEV-02 的 E08-2：引句只有 "We identify future information leakage in Elliptic++."，转述却加了"因为位置切分没有按时间顺序"），审计因此判为支持。这句话按摘要原文是对的，但支持链依赖了转述。记入 DEVLOG "以后再说" 和 failures。
- 影响：`nodes/verify.py` 的 `audit_support` 可被步骤 09B 复用（策略 H 新增的带引用句子）。

## D-059 draft 阶段的做法（2026-12-04，生效）
- 背景：步骤文件要求五节并发（≤3 路）、每节只给相关证据、共享内容放前面、字数超出 15% 以上重写一次、项目符号或小标题重写一次且不许硬删、摘要最后写。没有规定重写怎么问、"超出 15%"怎么算、重写后仍不合格怎么办。
- 决定：
  1. 提示词布局：五节共享的部分（标题、想法、术语、受保护术语、查新结论、全文提纲、写作要求）在前，并且五次调用逐字相同；该节自己的部分（节名、字数、目标、论断、证据、`section_specific`）在后。`section_write` 因此调整了 PROMPTS_V1 §9 的顺序（第一次真实运行之前）。
  2. `section_specific` 的各节取值放在提示词文件 `prompts/section_specific.md` 里（正文是 YAML 映射，带 id 与版本），而不是写在代码里：提示词文字都在 `prompts/` 下、有版本。
  3. 每节的证据 = 该节论断引用的证据，按首次出现排序；没有证据的节明确写"(none: this section cites no prior work ...)"。
  4. 起草时由代码检查，发现问题就重写一次：用网关 `call_text` 新增的 `followup=`（与 D-053 的 `call_structured` 相同：上一次回复作为 assistant 消息，问题清单用新提示词 `text_retry` 渲染成 user 消息；不带 `followup` 时缓存键不变）。检查项：列表、标题行或节标题行；字数少于 下限×(1−0.15) 或多于 上限×(1+0.15)（容差在 `config.WORD_BUDGET_TOLERANCE`）；引用了该节证据之外的来源；`verify_citations` 会判错的标记（第一次真实运行之后加入）；计划性章节里的结果性表述；禁止声称新颖时的新颖性表述；摘要另外要求一段、不带引用标记。
  5. 重写后格式问题（列表、标题）仍在：阶段失败，绝不用字符串替换删掉；其余问题记为警告，交给 verify。
  6. 字数预算放在 `config.SECTION_WORD_BUDGETS`（SPEC §8 的数值）；正文各节用 plan.json 里记录的预算，摘要用 config（`DraftOptions.abstract_budget`）。
- 实测：两次真实运行里，并发的前 5 次章节调用 `cached_input_tokens` 全部为 0；只有重写那次（同一个提示词前缀）命中了 2,304 个缓存 token。共享前缀的布局在这两次运行里没有带来缓存命中，原因未核实。
- 影响：SPEC §6、§8 已同步。

## D-060 plan 阶段的做法（2026-12-04，生效）
- 背景：步骤文件要求一次 writer 调用、代码校验（论断类型与证据绑定、Experiments 的类型限制、证据 id 存在）、不合格带着具体错误重问一次；任务说明还要求把查新结论、理由和最接近的工作交给提纲，供 Related Work 定位；被判 `likely_already_done` 的想法不得声称新颖。
- 决定：
  1. `plan` 提示词显示：想法全文和查新结果（状态、分数、理由、最接近的工作及其年份和标题）、`novelty_claim_forbidden` 与选择时记录的警告、有证据的来源列表（键、年份、标题）、本次运行的全部已核对证据、用户已有的结果（没有就写 none）。第一次真实运行之后（v2）加了"论断文字里不写来源键和证据编号"。
  2. 检查分三类：结构问题（缺节、重复的节）重问后仍在 → 阶段失败（这一类已被 D-097 取代：回答的 schema 让它无法出现）；单条论断的问题（`literature_fact`/`observed_external_result` 没有证据、证据 id 不存在或未通过逐字检查、Experiments 里出现计划与假设以外的类型、没有 `user_results` 却用 `observed_system_result`、禁止新颖性时的新颖性表述）重问后仍在 → 丢弃该论断，写进 `plan_report.json`、事件和 failures；某节论断被丢光 → 阶段失败；软问题（每节 4–8 条、Related Work 没有引用有证据的最接近工作、术语里同一概念出现两次、可以声称新颖时的新颖性用词）只重问，之后记为警告。
  3. `plan.json` 由 `plan_from_draft` 生成，按节的规范顺序，并用 `contract_context(brief, evidence)` 写盘，读回时同样校验。
- 理由：丢弃单条论断而不是整个提纲，与 D-053 处理想法的方式一致；结构问题无法靠丢弃修复，只能失败。
- 影响：受保护术语由 `nodes/plan.protected_terms(store)` 读取，供步骤 09 的守卫使用。

## D-061 修改链的存档布局、公开接口与重跑行为（2026-12-04，生效；修改 SPEC §5、§11）
- 背景：步骤 09 要求同一个 v0 可以分别跑 O 和 G，产物"放在各自的子目录里互不覆盖"；SPEC §5 只有运行根目录下的 `versions/v1.json ...` 和一个示例路径 `revisions/O/versions/`。步骤 09B（策略 H）、10（GPTZero 取"最终版"）、11（流水线）都要按同一个约定找修改链的产物。还要决定：同一策略再跑一次 `revise` 会怎样。
- 选项：
  - 布局：A 都放运行根目录的 `versions/`（两条链的 `v1` 互相冲突）；B `revisions/<chain>/`（SPEC §5 的示例）；C `chains/<chain>/`（编排者给定的约定）。
  - 再跑一次：A 一律拒绝；B 重新生成并覆盖（不可能：`versions/` 只写一次）；C 输入相同就复用存档，只在因 `max_rounds` 停下且要求更多轮时接着跑，中断的链从最后一个完成的轮次续跑；输入不同就拒绝，不覆盖任何东西。
- 决定：布局 C，再跑 C。具体：
  1. 每条修改链一个目录 `runs/<id>/chains/<chain>/`，chain 默认是策略字母（`O`、`G`，09B 起 `H`）；`revise --chain <名字>` 可以另起一条链（名字是单个路径分量，不能是 `v0`）。
  2. 目录内容：`versions/<chain>-v<k>.json|.md`（第 k 轮的版本，只写一次；平台期的版本也保留，`accepted=false`；`parent_id` 是 `v0` 或上一个被接受的版本；`strategy` 为 O/G；每个工作项一个 `BlockDecision`）；`audit/revision_r<k>.json`（修改审计的每一对、记录、重问）；`rejected/r<k>-<目标>.json`（每个被拒候选：原文、候选、原因代码与说明、各项检查、审计记录；目标里的 `:` 换成 `-`，Windows 文件名不许有冒号）；`scores/style_<版本>.json`（v0 和链上每个版本的风格分数与全部发现）；`loop_report.json`（`schemas.LoopReport`）。v0 仍在 `versions/v0.json`。
  3. 版本号带链名前缀（`O-v1`、`G-v1`），所以 `ScoreRecord.unit_id = <run_id>/<version_id>/<scope>` 在一个运行里不会重复。
  4. `loop_report.json` 至少含 `strategy`、`rounds`（每轮的 D、八类分项、工作项、通过/拒绝数及原因分布、每个工作项的决定、成本、调用数、耗时）、`stop_reason`、`final_version_id`（最后一个被接受的版本；一个都没有就是 `v0`）；另有 `status`（running/done/failed）、`input_hash`、`max_rounds`、`min_gain`、`target_density`、守卫与 linter 设置、提示词与模型、起止分数、合计。模型的校验器保证这些字段互相一致（例如 `final_version_id` 必须是最后一个被接受的版本，`stop_reason` 必须与最后一轮的结果一致）。
  5. manifest 里的阶段名与账本里的节点名都是 `style_loop/<chain>`（`budget` 因此能按链看花费）；阶段完成时记录链目录里每个文件的指纹，复用前核对。
  6. 输入哈希包括：阶段版本、链名、策略、v0/plan/idea/文献文件的哈希、所用提示词的指纹、模型、循环与守卫参数、linter 配置；**不包括**轮数上限。
  7. 再跑：输入相同且已完成 → 只报告存档，不调用模型（除非因 `max_rounds` 停下且这次要求更多轮，此时从最后一个被接受的版本接着跑）；状态为 running/failed，或报告已完成而阶段还没标记完成（进程恰好停在两者之间）→ 从最后一个完成的轮次续跑（已成功的调用命中缓存；轮数上限不低于已存档的轮数）；续跑的轮次发现自己的版本文件已存在时，文本哈希、接受与否、parent 都相同才沿用，否则报 `ChainConflict`；输入不同 → 报 `ChainConflict`（退出码 2），提示用 `--chain` 另起一条链。
  8. 公开接口（`papertrail.nodes.style_loop`）：`run_revision_chain(store, gateway, strategy, rounds, *, chain=None, options=None) -> ChainResult`；`read_loop_report`、`chain_final_version`（链未完成时报错）、`read_chain_version`、`list_chains`、`chain_dir`、`chain_versions_folder`、`version_id_for`、`round_accepted`。
- 理由：C 是编排者给后续步骤定下的约定；每条链自成一个目录，互不覆盖，也方便整条链拷走或对比。再跑的规则同时满足"版本只写一次"和"跨进程续跑"（SPEC §5）：相同输入复用，扩展轮数不重做已有的轮次，改了提示词或参数绝不悄悄覆盖旧结果。
- 影响：SPEC §5、§11 已同步。步骤 09B 的策略 H 用 `chains/H/`，复用 `nodes/revision.py` 的打分、组装与审计（守卫用增量模式）；步骤 10 的"最终版"用 `chain_final_version`；步骤 11 的 finalize 取同一个函数的结果。夜间构建先用 `O-trial1`、`G-trial1` 两条试运行链跑真实调用，再跑验收用的 `O`、`G` 链（命中缓存），试运行链作为实验记录保留在运行目录里（DEVLOG 步骤 09）。

## D-062 修改循环的规则：工作项、局部分数、接受与停止（2026-12-04，生效；补充 SPEC §9）
- 背景：SPEC §9 写了算法的七步，但没有规定：节级发现有哪些、节工作项与段落工作项怎样不重叠；"本地加权分"是段落的还是节的；D 用不用四舍五入后的值；linter 一条有权重的发现都没有时怎么停；某次调用失败时这一轮怎么办。
- 决定：
  1. 只看权重大于 0 的发现（D-034）。一节只要有一条节级发现（段落号为 -1：句长均匀、段长均匀、段落形状均匀、连接词密度、破折号密度），就整节作为一个节工作项（`section:<节名>`），该节的句级发现一并交给它；没有节级发现的节，每个有句级发现的段落是一个段落工作项（块 id）。所以两类工作项不会重叠。策略 G 每节一个工作项，有没有发现都一样，也不把发现告诉模型。
  2. 局部分数是该工作项所在**节**的加权问题数（权重之和，不是密度）：节工作项比较整节，段落工作项把候选段落放回原节再比较。这样段落修改让整节变得更均匀时也算进去。候选必须严格低于原值才算有改进（`no_gain` 仅用于策略 O）。
  3. D = 1000 × Σ权重 / Σ词数，逐节 lint 后合并，与 `papertrail lint --file <版本>.md` 打印的数相同（有测试核对），判定用未四舍五入的值；D_{k+1} ≤ D_k × (1 − 0.03) 才接受（判定带 1e-9 的浮点容差）。`min_gain = 0.03` 是 SPEC 的缺省值，DEV-01 上 O 两轮的降幅是 23.2% 和 25.2%，G 是上升 22.0%，都远离这个边界，没有理由改。
  4. 停止原因：`target_reached`（每轮开始前、以及每个被接受的版本之后检查；MVP 不设目标，D-034）；`no_work_items`（新增：linter 已经没有可改的东西）；`no_accepted_changes`（不写版本）；`plateau`（版本照写，`accepted=false`；D 上升也归为平台期）；`max_rounds`。
  5. 任何一次模型调用最终失败（网关已重试过）就让整条链失败，不留下缺了候选的半轮；再跑时从最后完成的轮次续跑。
- 理由：节级问题（句长、段长的均匀）只能在整节范围内改，把它拆给段落会让 `no_gain` 永远判不出改进；局部分数取节的加权问题数，与最终 D 的口径一致，也避免"文字变长、密度下降"的假改进（D-042 的教训）。
- 影响：SPEC §9 已补充。

## D-063 守卫流水的参数与细则（2026-12-04，生效）
- 背景：步骤 09 要求在 DECISIONS 里记下长度比例、可读性带等参数的最终取值；守卫之外的几项检查（格式、引用复查、未点名句子、审计缺答）SPEC 没有写细。
- 决定（数值都在 `config.py`）：
  1. 质量守卫用严格模式，参数取参考实现的缺省值：长度比例 0.75–1.30（提示词要求 ±20%，守卫的硬限更宽：它防的是悄悄删内容和注水，内容有没有少由修改审计判断；短段落删掉一句套话就可能少 20% 以上）；不设可读性带（要用人类参考段落校准，已推迟，D-018、D-022），只限制 FK 年级变化不超过 3（两个方向都限制，防止靠简化文字降分；G 的 Related Work 因 −3.14 被拒）。
  2. 受保护术语 = `plan.json` 的 `protected_terms` + `terminology` 的值，守卫自己再加上原文里的大写缩写。
  3. 格式：段落工作项与摘要必须仍是一段；列表、标题行、三引号或代码块、段内换行一律拒绝（`format`），不做任何删改（与 D-059 一致）。
  4. 引用复查（`citation_check`）：对候选逐句跑 `verify_citations` 的检查，按代码计数，比原文多出任何错误**或警告**都拒绝；组装出的整版再查一次，若出现候选检查没发现的问题就报内部错误（逐句检查保证两者一致）。
  5. 策略 O 的段落工作项：没被点名的句子至少一半要原样保留（`unflagged_changed`，步骤文件常见问题表的做法；节工作项本来就要改句子形状，不做这项）。
  6. 修改审计：每轮一次调用，只送通过全部确定性检查的候选；每一对编号，答漏、答重、答了没问的就用 `check_retry` 重问一次，仍然没有答案的那一对拒绝（`audit:missing`），绝不当作通过；守卫的软标记（否定词、方向词、全部去掉含糊语）附在那一对后面交给审计。
  7. 拒绝一次就一直拒绝（阶段版本 2）：同一条链里，前面某轮拒绝过的同一处修改（原文与候选在空白之外完全相同）再出现时直接拒绝（`previously_rejected`），不再送审计，也不再记一次失败。
  8. 策略 G 不做逐项的 `no_gain` 与未点名句子检查，其余相同。
- 理由：第 7 条来自第一次真实试运行：第 2 轮再次请求未改动的 Introduction，缓存给出同一个候选，审计在另一批里通过了第 1 轮判为改变意思的同一对（把计划写成了现在时）。审计的结论依赖于同批的其他内容，重复送审等于"问到它同意为止"，与"拿不准就拒绝"相违背。第 4 条把警告也算作问题是从严的选择，代价是词面上的误报（G 的一例，见 DEVLOG），记入"以后再说"，没有放宽。
- 影响：`tools/quality.py` 未改动。被拒绝的原因代码：`format`、`unchanged`、`guard:<检查名>`、`citation_check`、`unflagged_changed`、`no_gain`、`audit:meaning`、`audit:citation_attachment`、`audit:fluency`、`audit:missing`、`previously_rejected`。

## D-064 修改循环写入 `eval/failures.jsonl` 的方式（2026-12-04，生效）
- 背景：步骤 09 要求每个被拒候选都追加一行失败记录，平台期也要记；同一份 v0 的试运行链和验收链会从缓存得到完全相同的候选，不能把同一个案例记两遍。
- 决定：
  1. 每个被拒候选一行（`stage` 为 `style_loop`，severity 1：原文保留，输出没有受损），`evidence_path` 指向 `rejected/` 里的文件。类型：只被审计拒绝 → `revision_rejected_audit`（`detected_by=audit`）；只有 `no_gain` → `no_gain`；只有可读性（可附带 `no_gain`）→ `readability_out_of_band`；其余 → `revision_rejected_hard`（`detected_by=guard`）。
  2. 平台期一行：D 上升为 `score_regression`，否则 `no_gain`；`detected_by=runtime`。
  3. 用 `append_failure_once` 去重：摘要写策略、轮次、目标、原因与原文和候选的开头，**不写链名和版本号**，所以从缓存重放的另一条链不会再记一遍；`previously_rejected` 不再记。
- 理由：评估报告要逐个分析失败案例，同一个模型输出被记两次会虚增数量。
- 影响：试运行链 `O-trial1` 在加入第 7 条规则之前跑的第 2 轮记了 3 条重复，G 的平台期因第一版摘要含版本号记了 2 条；这些行没有删除，`root_cause` 里写明是哪一条的重复（DEVLOG 步骤 09）。

## D-065 上游 humanizer 技能文件：固定提交、原样存放、使用前核对哈希（2026-12-04，生效）
- 背景：步骤 09B 要求从 `blader/humanizer` 下载 `SKILL.md` 与许可文件，原文不改，记录提交号与下载日期（BLOCKERS B-012）。
- 做法与事实：提交 `a32f24407364c74c812b43c15926d638bee1e072` 是 2026-11-19 的 main（编排者给定；GitHub API 显示它是 PR #344 的合并提交，2026-11-19T18:53:14Z，只改了 README）。2026-12-04 用 curl 从 `raw.githubusercontent.com` 下载到 `build/` 的空目录，两个文件都是 HTTP 200：`SKILL.md` 33,628 字节，SHA-256 `3013910ef5433dab12f0d2b86d9cf9e3421a253ef986518a68ef07aa29629bdc`（UTF-8、LF，元数据 version 4.0.0）；`LICENSE` 1,066 字节，SHA-256 `4ac4810254ab36d45419141aeb8e69bf50652cfafe5b2dab947d06d44e5cbf96`（MIT，Copyright (c) 2025 Siqi Chen）。逐字节比较后复制到 `src/papertrail/prompts/third_party/humanizer/`。
- 选项：A 只记录提交号；B 记录并在代码里核对 SHA-256；C 运行时从网上拉取。
- 决定：B。`config.py` 记录仓库、提交、下载日期和两个 SHA-256；`agents/rewriter.skill_text()` 每次使用前核对两个文件，缺失或不符就抛 `SkillFileError`；`run_revision_chain` 在 H 链开始前先检查（报 `ReviseError`，命令退出码 1，什么都不写）。新增 `.gitattributes`：`src/papertrail/prompts/third_party/** -text`，因为本机 `core.autocrlf=true`，检出时会把 LF 改成 CRLF，哈希就对不上了。
- 理由：原文不改是步骤文件的硬要求，只有核对哈希才算真正保证；C 让结果依赖网络和上游变化，不可复现。
- 内容的处理：`SKILL.md` 只当作数据：编码代理读它是为了写摘要（DEVLOG 步骤 09B），代码把它原样嵌进系统提示词；编码代理没有执行其中的任何指令。PROMPTS_V1 13b 记录的事实（26 种模式、来自 Wikipedia 的 "Signs of AI writing"、会"添加确知为真的具体细节"）与 v4.0.0 一致；`SKILL.md` 本身没有提到 AI 检测器（项目主页上"不以通过检测器为目标"那句这次没有核对）。
- 影响：README 加了致谢；以后要换上游版本，就下载新文件、更新 `config.py` 的提交与两个哈希（H 链的输入哈希随之改变，要另起链名）。

## D-066 包装说明 `rewrite_agent_h` 的每条规则、四个版本，以及每回合必须调用工具（2026-12-04，生效）
- 背景：PROMPTS_V1 13b 给了包装说明初稿，并要求读完上游原文后如有别的冲突就补规则、记 DECISIONS。真实调用后又发现两个问题：agent 不交稿、agent 不改写。
- 决定（v4，验收链 H 所用）：
  1. 布局：系统提示词 = 包装说明 + `SKILL.md` 原文，对每一节都相同。13b 放在系统提示词里的 `{section}`、`{cited_keys}`、`{protected_terms}` 移到用户消息；用户消息先列本次运行可以引用的来源（有已核对证据的来源：键、年份、标题、证据条数，对各节相同），再给节名、已引用的键、该节出现的受保护术语和原文。理由：输入缓存。实测第一回合之后每回合有 8,704–12,800 个输入 token 命中缓存（DEVLOG）。
  2. 开头（v4）：说明草稿由语言模型写成、该节有 SKILL 文档描述的那些模式，要求按 SKILL 改写。理由：前四次试跑模型从不改写（见第 5 点）；这正是该技能面向的场景，SKILL 自己对"没有痕迹的文字"会原样返回。
  3. 工具段：`check_draft` 用于完整的修改稿；`submit_section` 是唯一的交稿方式，回复正文不会被读取；10 次预算不含 `submit_section`，用完后每个工具都要求交稿；"每次回复都必须是工具调用"。How to work 四步（v3 加入）由 SKILL 自己的四步改编：读并 lint、需要时查证据、写改写稿并 check_draft、交稿；不规定改哪里、改多少。
  4. 九条优先于 SKILL 的规则及理由：①学术语体，可以用 "we"，不用第一人称单数、不对读者说 "you"、不加个人观点、幽默、反问、题外话或反应（13b 原有；"you" 与"反应"是读 SKILL 后加的：SKILL §11 的示例用 "You do not need…"，Voice 一节允许博客体保留观点、幽默、题外话并"加一句反应"）；②保留现有的每个数字、单位、引用标记，每句一个标记、紧挨句末标点，正文里不写来源键和证据编号（13b 原有；后半句对应 `verify_citations` 的标记规则，D-055）；③只在替换空洞表述时才加细节，必须由证据工具找到并带引用，新数字必须在该论文原文里，不凭记忆，每节最多 3 句（13b 原样；常见问题表"新增句子很多"；对应 SKILL 第 2 步"加入你确知为真的具体细节"）；④计划不写成结果（13b）；⑤不删、不改原有论断，不加强也不减弱（13b；SKILL 的"每句都要给读者新东西"、§2 删重复的收尾句、§9 删限定语、§17 删无出处的论断都可能删掉论断）；⑥不出错字和异常字符，长度在原文的 75%–150%（13b；守卫的长度范围）；⑦交稿前对完整的修改稿调用 check_draft（13b；"修改稿"是 v2 明确的）；⑧没有人回答问题，SKILL 让你"去问"缺的细节时改写成更简单的句子（读 SKILL 后加：How to work 第 2 步）；⑨SKILL 的 "What to return" 不适用，只能用 `submit_section` 交整节终稿（不交初稿、残留模式清单、说明、标题、列表），只有该节没有任何 SKILL 模式时才原样交，没有工具调用的回复即结束并保留原文（读 SKILL 后加：What to return 要求返回初稿、残留清单和终稿；v2、v4 改过措辞）。
  5. 代码层：`GatewayBookingMiddleware` 新增可选参数 `tool_choice`（缺省 None，scout 的请求和缓存键不变），重写 agent 传 `"required"`：每回合必须调用工具，所以会话只能以 `submit_section`、工具预算或步数上限结束。
- 版本演变（都在 DEV-01 上用单节试跑发现，花费见 DEVLOG）：v1 → v2：试跑 1，模型对原文两次 check_draft、三次查证据，然后把原文当作普通回复返回，没有交稿；v2 → v3：试跑 2，模型在 v2 下对原文 check_draft 后给了空回复（3 个输出 token），同时加了 `tool_choice="required"`；v3 → v4：试跑 3、4，会话以 `submit_section` 结束了，但 Conclusion 和 Related Work 交的都是原文，从未改写。v4 之后 Related Work 的试跑与 H-trial1 的五个会话都真的改写了。
- 不选的做法：a) 模型以文字结束时由代码追问一次（"你没有交稿"）：多一轮花费，规范里没有，`tool_choice` 更直接；b) 把最后一条回复里的文字当作交稿：违背"submit_section 提交并结束"，等于接受未经工具交出的文本；c) 换模型或给 agent 开推理（Responses API）：模型由开发者选择（D-017），API 方式是 D-049 的决定，都不是这一步该改的，记入"以后再说"。
- 每条规则都由代码再查一遍：守卫的增量模式、引用复查、支持度审计、修改审计。规则 ③ 的"最多 3 句"只由 check_draft 报告，硬限是长度（D-067）。PROMPTS_V1 本身没改，每版的改动写在提示词文件头和 DEVLOG。

## D-067 增量模式的确定性检查、"新增句子"的定义，以及被引数字的来源（2026-12-04，生效）
- 背景：步骤文件规定提交后的第一步是 `check_quality(..., source_texts=本次运行全部来源的原文, length_ratio=(0.75, 1.5))`；O/G 的流水在守卫之外还有格式检查和 `verify_citations` 逐句复查（D-063）。"新增句子"要计数、要在界面高亮，但守卫的 `new_cited_sentences` 是"原文里没有逐字出现的带引用句子"，改写过的旧句也算在内。
- 决定：
  1. `nodes/revision.py` 新增 `additive_checks`：格式（可以多段，不许列表、标题、代码块、段内换行）、"unchanged"、守卫增量模式（长度 0.75–1.5，FK 年级变化不超过 3，不设可读性带）、`verify_citations` 逐句复查（比原文多出的错误或警告都算问题，同 D-063 第 4 条）。`check_draft` 工具和提交后第一步用同一个函数，agent 自查的就是代码要查的。
  2. 引用复查里"数字必须出现在被引证据的引句里"，对策略 H 改为"出现在被引来源的原文（摘要）里"（`additive_citation_context`：引句数字并上摘要数字）。理由：SPEC §9 策略 H 第 5 条定义"有出处"为"句中新出现的数字能在被引来源的原文里找到"，agent 用 `get_source_text` 读到的就是摘要；引句本来就是摘要的子串，这只是把范围放到规范定义的大小。其余规则（标记格式与位置、键属于本次运行且有证据、计划性章节的结果性表述、新颖性表述、无引用的已有工作）不变。
  3. 支持度审计的对象是守卫的 `new_cited_sentences`，即新增或改写过的带引用句子：改写过的旧句也重新审计，因为改写可能改变它和来源的关系。
  4. "新增句子"（kind `added`）另用启发式判定，只用于计数和界面高亮：不在原文里逐字出现，并且至少一半的实词在原文里没出现过（数字照写，其他词小写后取前 5 个字母，去掉功能词）；其余改写过的带引用句子标为 `reworded`。阈值 `config.HUMANIZER_ADDED_MIN_NEW_WORDS = 0.5`。新增句子另用同样的办法对到最可能的证据条目（共享至少 3 个实词且占引句实词的 30%），用于统计"同一条证据被几节用过"（步骤文件常见问题表）。
  5. "每节最多 3 句"不做硬检查：启发式会有误差，按它硬拒绝会误杀；新增内容的硬限是长度 1.5 倍（常见问题表的做法）。check_draft 会报告看起来是新增的句子数。
- 影响：O/G 的检查不变（`describe_guard_failure` 只为增量模式的两种失败加了说明，O/G 不会产生它们，失败记录的摘要也就不变）。

## D-068 策略 H 的修改审计：独立提示词 `revision_audit_h`、五项检查、每节一次调用；字段按"为真的含义"命名（2026-12-04，生效）
- 背景：步骤 09 的 `revision_audit` 把"有任何增删"判为意思改变，不适合可以新增句子的 H。步骤文件要求 H 的口径：原有论断不得改变或消失，允许新增带引用的句子，没有引用的新事实性句子不通过；常见问题表还要求查"新增内容是否与该段论点相关"，并由 `fluency_ok` 查口语、第一人称、反问。
- 决定：新提示词 `revision_audit_h`（judge，结构化输出 `HumanizerAuditDraft`）：`claims_preserved`、`citation_attachment_ok`、`no_uncited_new_facts`、`no_off_topic_additions`、`fluency_ok`、`issues`，全部为真才通过。每节单独一次调用，不批量（D-063 第 7 条：批量审计的结论受同批其他内容影响）。守卫的软标记作为"提示，不是结论"附上；代码判定的新增句子也列给审计。
- 版本演变（都由真实试运行链发现，见 DEVLOG）：v1 的两个字段叫 `new_facts_cited`、`new_content_relevant`。H-trial1 里四节都没有新增句子，审计却对这两项答 false，issues 为空。v2 在提示词里写明"什么都没加时为真，每个 false 都要在 issues 里写明"，H-trial2 里仍是同样的回答。v3 把字段改名为"为真时的含义"（`no_uncited_new_facts`、`no_off_topic_additions`），并在 schema 里给每个字段加 description；H-trial3 里三节通过，Conclusion 因 `claims_preserved` 不通过，并写明了原因。结论：`gpt-5.4-nano` 按字段名回答布尔值，字段名必须读起来就是"真 = 没问题"。
- 不选的做法：在代码里"答了 false 却没写 issue 就重问一次"。这会变成"问到它同意为止"（D-063 第 7 条），没有采用。
- 影响：被 v1、v2 误杀的 7 条失败记录补了根因，状态改为 `fixed`。

## D-069 策略 H 不改 Abstract（2026-12-04，生效）
- 背景：步骤文件：Abstract 不走 agent（没有引用，不许新增事实），对它用策略 O 的段落修改或者保持原文，选哪种记入 DECISIONS。
- 选项：A 保持 v0 原文；B 在 H 链里对 Abstract 跑一次策略 O 的修改（节工作项、守卫严格模式、修改审计）。
- 决定：A。
- 理由：简单，不花钱；H 与 v0 的差别全部来自 agent，便于解释。B 会把 O 的提示词和审计带进 H 链；而 DEV-01 上 O 对同一个 Abstract 的候选已被审计拒绝过（O-trial1 第 1 轮），在另一批里再审一次，正是 D-063 第 7 条要避免的。DEV-01 的 O 终稿 Abstract 本来就等于 v0，两条流程终稿的 Abstract 相同，对比不受影响。
- 影响：H 终稿的 Abstract 保留 v0 的写法（v0 里 Abstract 的风格密度最高，14.12），评估时要注明。

## D-070 策略 H 一轮的版本何时被接受：至少一节通过全部检查；D 只记录、不设门槛（2026-12-04，生效，请开发者确认）
- 背景：SPEC §9 的接受规则（D_{k+1} ≤ D_k × (1 − 0.03)）写在"策略 O = 定向修改"的算法里，G 也沿用了（D-062、D-063 第 8 条）。SPEC §9 策略 H 和步骤文件只说"每轮结束给全文打分"；列出的闸是工具预算、提交后的守卫与审计、整节回滚。
- 选项：A 同 O/G：降幅不足 3% 时版本 `accepted=false`、平台期，终稿是 v0；B 至少一节通过就接受该版本，D 照常记录，不作为接受条件。
- 决定：B。`loop_report.json` 的 `min_gain` 记 0.0，`settings.round_acceptance` 写明规则；D 上升时记一条 `score_regression` 失败案例，版本仍然接受。轮数缺省 1，最多 2（`revise --strategy H` 的 `--rounds` 缺省 1，上限 2，SPEC §9 策略 H 第 6 条）。
- 理由：H 的思路不是压低 linter 分数，而是按 humanizer 技能改写，再用 GPTZero 和读者检验。人工验收第 2、4 项要读、要扫"H 终稿"；如果 linter 门槛把它退回 v0，这两项就没有对象了。各节的安全由守卫和审计保证，不依赖 D。
- 已知影响：H 的终稿可能 D 更高。DEV-01 上 H-v1 是 6.90 → 6.42（−7.1%），没有出现这种情况。若开发者希望 H 也用 3% 门槛，只需改 `style_loop` 里 H 的分支和 `min_gain`（H 链的输入哈希会变，要另起链名）。

## D-071 提交后检查的顺序与回滚规则；与 SPEC §9 策略 H 第 4 条的差异（2026-12-04，生效，差异待开发者确认）
- 背景：步骤文件第 5 项：(1) 守卫有硬失败就整节回滚；(2) 支持度审计判为"不支持"或"相反"的句子删掉后重跑 (1)，仍不通过就整节回滚，"部分支持"保留并标记；(3) 修改审计；全部通过才接受。验收测试要求"含无出处数字 → 整节回滚"。SPEC §9 策略 H 第 4 条却写"任一步不过：先删掉出问题的新增句子重试一次，仍不过则整节回滚"，包括守卫和修改审计这两步。
- 决定：按步骤文件和编排者的说明实现：守卫、格式、引用复查有问题直接回滚；审计判为不支持的句子删除后重查；修改审计不通过直接回滚。
- 理由：验收测试明确要求无出处数字整节回滚；无出处数字是编造的迹象，同一次提交里的其他改动也不可信；修改审计的结论不指出是哪一句，代码没法只删"出问题的新增句子"。agent 交稿前可以用 check_draft 自查所有确定性问题。
- 待确认：CLAUDE.md 要求规范与步骤文件不一致时先告诉开发者。当晚无法询问，SPEC §9 已注明这一差异。若要按 SPEC 的写法，需要先让修改审计逐句指出问题句。
- 其他细节：支持度审计复用步骤 07 的 `audit_support` 和 `support_audit` 提示词；新增可选参数 `evidence_text`，证据换成被引来源的摘要原文（步骤文件"证据用被引来源的原文"）。verify 自己的调用不传这个参数，请求与缓存键都不变。

## D-072 策略 H 的存档、失败记录和"超预算"的含义（2026-12-04，生效）
- 存档：沿用 D-061 的链目录 `chains/H/`，另加 `agent_traces/<节>.jsonl`、`agent_messages/r<k>-<节>.json`、`new_sentences/r<k>.json`、`system_prompt.md`。步骤文件写的轨迹位置是 `runs/<id>/agent_traces/`，这里放进链目录，免得两条 H 链（试运行链和验收链）互相覆盖。版本号 `H-v<k>`，strategy `H`；每节一个 `BlockDecision`（target `section:<节>`），`guard` 里有 agent 摘要（回合数、各工具调用次数、计数与被拒的调用、查过的证据、成本、耗时、轨迹文件）、各步检查、删除的句子、新增与改写句子清单、修改审计。被回滚的节写 `rejected/r<k>-section-<节>.json`（原文、提交稿、删句后的稿、各步检查、原因）。H 用自己的阶段版本 `H_STAGE_VERSION = 1`，O/G 的 `STAGE_VERSION` 不动，O/G 的输入哈希不变（已用 DEV-01 核对：O、G 链仍报告 "already run with the same inputs"）。
- 失败记录：每个被回滚的节、每个被删除的句子各一行；摘要不含链名和版本号，所以从缓存重放的链不会重复记录（D-064）。类型：没交稿或到步数上限 → `agent_fallback`（runtime）；只因原样交稿 → `no_gain`（runtime）；含 `guard:ungrounded_number` → `number_mismatch`（guard）；含 `support_audit` → `claim_unsupported`（audit）；只有审计的原因 → `revision_rejected_audit`（audit）；其余 → `revision_rejected_hard`（guard）；被删的句子 → `claim_unsupported`（audit）；D 上升 → `score_regression`（runtime）；同一条证据被两节以上用于新增句子 → `other`（runtime，常见问题表）。
- "超预算"：SPEC §9 策略 H 第 7 条的"超预算"按每节的工具调用预算理解（用完后每个工具都回答 "call submit_section now"；仍不交稿就保持原文）。网关的金额上限（单次运行、累计）照 §6 和 D-046 抛 `BudgetExceeded`，整条链失败、可续跑，不把花钱的问题掩盖成某节回滚。
- agent 的某次模型调用在网关重试后仍失败（例如 HTTP 400）→ 整轮失败（D-062 第 5 条）；已成功的回合都在缓存里，续跑不重复花钱。
- 测试用的 `RevisionOptions.agent_model`（每节一个模型的工厂）不进输入哈希；每个回合的完整请求都在缓存键里。

## D-073 扫描纯文本规则 `scan_text@v1`（2026-12-04，生效）
- 背景：步骤 10 要求人工粘贴与 API 扫描同一份纯文本，并写进评估报告。SPEC §10 和 PROTOCOL §5.2 只说"去掉引用标记和 Markdown 记号"，没有说标题、题目、参考文献、行内记号和段落分隔怎么处理。
- 选项：A 保留节标题，作为单独一行纯文本；B 只扫正文段落，不含任何标题。
- 决定：B。来源是存档版本的各节；每段删去引用标记连同前面的空白，去掉行内 Markdown（`**` `*` `_` `` ` `` `[x](链接)`），空白压成一个空格；一节 = 各段用一个空行相连；full = 六节按论文顺序用一个空行相连。词数用 `text.word_count`，哈希用 `text.text_sha256`；认不出的引用标记报错。
- 理由：标题和题目是固定标签，前后版本完全相同，不是被评估的文字；不含标题时全文词数等于六节之和，便于核对（DEV-01：1883 = 177+340+409+431+387+139）。行内 Markdown 现有存档里没有，但以后的策略可能产生，所以规则里写明。
- 影响：评估报告写明"扫描的是正文段落的纯文本，不含标题、题目、引用标记和参考文献，词数按 PaperTrail 的分词器计（与 GPTZero 的计数可能不同）"。规则一改（升为 v2），旧分数因哈希不同自动失效。B0 基线（步骤 13）按同一规则取文本。

## D-074 `final` 的解析顺序与 `--chain`（2026-12-04，生效）
- 背景：SPEC §10 只说扫"v0 与最终版"。finalize（步骤 11）当时还没写；DEV-01 有 O、G、H 和几条试运行链。
- 选项：A 只认 `report.json`；B 固定取链 O；C 按顺序：`--chain` → `report.json` 的 `final_version_id` → `PAPERTRAIL_STYLE_STRATEGY`（缺省 O）的链 → 唯一的链 → 报错。
- 决定：C。每条命令打印解析结果；`report.json` 存在但没有 `final_version_id` 就报错，不往下猜；指向未接受版本也报错；两个名字是同一版本时只扫一次。新增 `config.style_strategy()`：只接受 O/H，其他值报错，不退回缺省。
- 理由：finalize 之前也要能扫；按开发者选的策略取，与流水线一致（SPEC §13）；有多条链时不猜。
- 影响：步骤 11 的 finalize 必须在 `report.json` 写 `final_version_id`（和 `chain`）。DEV-01 当前解析为 O-v2。

## D-075 文本完全相同的单元共用一次扫描的分数（2026-12-04，生效）
- 背景：O 链只改了 Experiments 和 Conclusion，O-v2 的另外 4 节与 v0 逐字相同；GPTZero 额度未知（B-002）。
- 选项：A 每个单元都扫；B 哈希相同的单元只扫第一个，其余共用它的分数并注明。
- 决定：B。计划、待办清单、报告都标 "same text as …"；API 路线同一文本只发一次；某个单元如果自己导入了分数，就用它自己的。
- 理由：分数属于文本，哈希可以证明文本相同；重扫同一文本只浪费额度。DEV-01 要扫的词数从 7,550 降到 6,193。
- 影响：报告里未改动的节前后分数相同是规则使然，评估报告要说明这一点。

## D-076 人工录入的规则：数值、日期、截图、重复录入（2026-12-04，生效）
- 决定：
  1. 接受百分数（98、98%）或 0–1 小数；有一个值带 % 或大于 1 就按百分数处理。三者之和须在录入精度的舍入范围内等于 100%（整数百分数 99–101 可以），否则拒绝。存 0–1 小数，`values.precision` 记精度，`values.entered` 记原样字符串。预测类别不是概率最大的那一类时只警告，不拒绝。
  2. `scanned_at` = 扫描日期的 00:00 UTC（只知道日期），`values.scanned_on` 记原样日期。日期不能在未来，也不能早于导出日期（本地日历）。
  3. 截图必须存为 `eval/gptzero/<run_id>/<version_id>__<scope>.png`（或 `.jpg`），且是 PNG/JPEG；记录其 SHA-256（PROTOCOL §5.5：文件名与单元一一对应）。
  4. 导出时记下的哈希、文本文件当前哈希、由版本重算的当前哈希，三者一致才接受。
  5. 同一文本已有不同分数时要 `--replace`，旧记录移到 `scores/gptzero/replaced/`，不删除；原样再导入一次不改任何东西。
  6. 也可以把 `scans/todo.csv` 填好后 `--from-csv` 导入：先逐行校验，有一行出错就整份不导入；重新导出时保留已填的数值，前提是该单元文本没变。
- 理由：网页显示整数百分比，三个四舍五入后的数之和可能是 99 或 101；其余情况多半是输错。截图与单元一一对应，便于复核；防止"重扫到满意为止"时悄悄覆盖（PROTOCOL §5.7）。
- 影响：文件名用 `<version_id>__<scope>`（unit_id 含斜杠），SPEC §5 的 `scans/units/<unit_id>.txt` 应按此理解（§5 待同步）。

## D-077 GPTZero API 模式的细节（2026-12-04，生效；尚无真实调用）
- 决定：只解析 SPEC §10 列为已确认的字段（`documents[0].class_probabilities{ai,human,mixed}`、`predicted_class`、`confidence_category`、`document_classification`、`version`；`version` 先看 `documents[0]` 再看顶层）。`documents` 不是恰好 1 条、概率和偏离 1 超过 0.01、预测类别不是三类之一、缺字段，都报错，从不填默认值。原始返回在解析之前写入 `scores/gptzero/raw/<名>-<UTC 时间>.json`，从不覆盖。不自动重试（按词计费；失败后重跑会跳过已打分的单元）。单条命令最多 5,000 词（`config.GPTZERO_API_MAX_WORDS`，可用 `--max-words` 改）。User-Agent 不带联系方式。没有密钥时退出码 2，并说明人工路线。测试只用 `httpx.MockTransport` 和明确标为合成的数据（`synthetic_gptzero_body`）。
- 理由：返回字段以首次真实返回为准（SPEC §0、§10）；防止一条命令用光额度。
- 影响：第一次真实 API 调用后，核对原始 JSON，更新 SPEC §10，决定句级字段（`highlight_sentence_for_ai`）怎么用。

## D-078 流水线的接线：薄节点、统一外壳；下半场每个策略一个节点，verify 之后用条件边分派（2026-12-04，生效）
- 背景：步骤 11 要求把步骤 05–10 的阶段接成 LangGraph 状态图；`style_loop` 可以用"打分并决定 → 修改并守卫 → 回到打分"的条件边实现，也可以封装成一个内部循环的节点，二选一并记在这里。每个节点要有同一个外壳：start 事件、复用检查、执行、原子写、更新 manifest、带耗时与成本的 end 事件；异常时 error 事件、保存状态、向上抛出。
- 选项（循环）：A 把一轮拆成图节点，用条件边循环；B 每个策略一个节点（`style_loop_O`、`style_loop_H`），节点里调用 `style_loop.run_revision_chain`，verify 之后用条件边按 `state["strategy"]` 分派。
- 决定：B。
- 理由：A 要把链的轮次状态（`loop_report.json`、版本只写一次、中断后从最后一轮续跑、"拒绝一次就一直拒绝"、五种停止原因）搬进图的状态，业务逻辑就进了接线层，违背"节点只是薄薄一层"；这些规则在 `style_loop.py` 里已经有测试，停止原因 `max_rounds`、`no_accepted_changes`、`plateau`、`target_reached` 由 `tests/test_revise.py` 覆盖，`no_work_items` 之前没有测试，本步骤补在 `tests/test_graph.py`。B 仍把"下半场两条流程"画进图：`docs/architecture.mmd` 里 verify 之后有标着 O、H 的两条条件边。递归上限保持 LangGraph 默认的 25（一次运行最多 10 步）。
- 统一外壳（`graph._node`）的做法：
  1. 复用检查由各阶段函数自己做（输入哈希只有它们会算，外壳再算一遍就是重复的业务逻辑）。外壳读 manifest 里该阶段记录的 `finished_at`：执行前后没变就是"复用"，end 事件写明 reused、耗时、0 次调用。
  2. 外壳的事件带 `data.scope = "node"`、`step`、`attempt`，与阶段自己的事件（细节）区分；阶段原有的 start/end/error 事件不变（已有测试依赖它们）。
  3. 成本：节点执行期间 `calls.jsonl` 新增的行（花费、调用数、缓存命中数）。
  4. 异常：外壳写 error 事件（哪一步、原因、`uv run papertrail resume --run-id …`），manifest 状态改为 `failed`（Ctrl+C 为 `interrupted`），`pipeline.json` 记一条 failure，然后原样抛出。LangGraph 的 checkpoint 保留失败前的状态（`get_state(config).next` 就是失败的节点），同一进程里 `stream(None, config)` 从失败的节点续跑。
  5. pick_idea：`interrupt()` 恢复时整个节点重跑（D-052）。外壳在 `GraphInterrupt` 时写一条 interrupt 事件（恢复后不会再走到这里，所以只写一次）；重跑开始时，如果本 attempt 里这个节点最后一条外壳事件是 interrupt，就不再写 start。
- 影响：`graph.py` 只有接线代码。界面的用法见 `graph.py` 的模块说明和 DEVLOG 步骤 11。

## D-079 运行设置与尝试记录 `pipeline.json`；`run --run-id` 与 `resume`；没有 `--auto` 时怎么选想法；退出码（2026-12-04，生效）
- 背景：跨进程续跑要知道这次运行用的策略、是否 `--auto`、轮数；`InMemorySaver` 只在一个进程里有效。SPEC §11 只写了 `run ... [--run-id <id>]` 和 `resume --run-id <id>`，没说 `--run-id` 的含义，也没说非交互环境下怎么选想法。
- 选项（设置存哪里）：A 写进 `manifest.json`（`RunManifest` 是共享的数据契约，加字段要改 schema 与样例）；B 单独的 `pipeline.json`（图层自己的记账文件，不是任何阶段的产物，可以覆盖）；C 从 events 里反推。
- 决定：B。内容：`settings`（mode、strategy、chain、auto、auto_reason、max_rounds、rounds）和 `attempts`（每次 `run`/`resume` 一条：命令、开始与结束时间、状态 running/waiting/failed/stopped/completed、failures、每个节点的记录）。新 attempt 开始时，之前仍是 running/waiting 的标为 stopped（进程被杀、崩溃或一直没人回答）。
- `run --run-id <id>`：继续已有的运行，brief 必须与存档相同、mode 必须与 manifest 相同，否则退出码 2；策略、`--auto`、轮数用这次的参数。`resume --run-id <id>`：用 `pipeline.json` 里的设置（逐步命令做出来的运行没有这个文件，就用 manifest 的 mode 和 `PAPERTRAIL_STYLE_STRATEGY`）。两者的 mode 都以 manifest 为准。
- 选择想法：`--auto` 时按规则选；没有 `--auto` 时只在标准输入是交互终端时提问（与 `ideate` 命令同一个提问函数，回车取规则的建议），否则从一开始就由规则选，`idea.json` 记 `chosen_by=auto`，`auto_reason` 写 "standard input is not an interactive terminal"，命令开头也会打印这一句。这与 D-052 中 `ideate` 命令"非交互时退出码 2"不同：编排者对 `run` 的要求是非交互时由规则决定、绝不挂起。交互提问时输入结束或输入 q：退出码 2，运行停在 pick_idea（manifest `interrupted`），提示 `resume`。
- 退出码：0 完成；1 某一步失败（打印第几步、哪个节点、原因、确切的 resume 命令）；2 输入不可用（brief、run id、设置）或没有给出选择；130 Ctrl+C。
- 影响：SPEC §5、§11 已同步。

## D-080 Semantic Scholar 不可用的运行级记忆（2026-12-04，生效）
- 背景：B-001：没有密钥时 S2 多数回答 429，每条退避链约 45 秒。scout 发现 S2 不可用之后，ideate 的查新检索会新建一个会话再问一次 S2，又等 45 秒；quick 模式的目标是 4 分钟。开发者当晚的规则是"退避后只用 arXiv，并说明"。
- 选项：A ideate 传 `use_s2=False`（输入哈希随之改变；日志会写 "switched off"，不符合事实）；B 图层在 scout 之后从 `search_log.json` 的 `services.s2_error` 取出原因放进状态 `s2_unavailable`，ideate 的会话工厂预先把 S2 标为不可用，并在 ideate 的事件里写一句 "Semantic Scholar was unavailable earlier in this run (…, found by the scout stage), so these searches go straight to arXiv …"；C 进程级的全局记忆（会跨运行，超出"同一运行"）。
- 决定：B（`nodes/scout.session_factory_after_outage`，图的 ideate 节点使用）。
- 理由：B 符合"退避后只用 arXiv，并说明"；记忆来自存档，所以续跑时同样生效（scout 被复用时它的 `search_log.json` 仍在）；不进 ideate 的输入哈希（S2 可不可用是外部条件，与 scout 的输入哈希一样不计入）。
- 影响：同一运行最多一次约 45 秒的退避。`novelty.json` 里 S2 记为 "unavailable (HTTP 429 after 5 attempts)"。只作用于图里的流水线；单独运行 `ideate` 命令时行为不变。

## D-081 流水线的修改轮数（2026-12-04，生效）
- 决定：没有 `--max-rounds` 时，策略 O 用模式的上限（SPEC §13：quick 1 轮、full 2 轮）；策略 H 用 SPEC §9 策略 H 第 6 条的缺省 1 轮，且不超过模式上限（`config.pipeline_revision_rounds`）。`--max-rounds` 覆盖：O 1–5，H 1–2（与 `revise` 命令相同），超出范围退出码 2。
- 理由：SPEC §13 的"修改轮数上限"是上限；H 的缺省轮数 SPEC 另有规定，与 `revise --strategy H` 一致。

## D-082 finalize：产物格式、引用编号、参考文献条目、`report.json`、AI 使用说明（2026-12-04，生效；AI 使用说明的一处措辞待开发者确认）
- 背景：SPEC §8 只说"按引用顺序编号，生成参考文献表、final.md、report.json；参考文献由代码从 Source 元数据生成"，SPEC §5 另列了 `final_numbered.md`、`references.json`，没有规定各自的格式；D-074 要求 `report.json` 写 `final_version_id` 和 `chain`。
- 决定：
  1. 最终版本 = 本运行策略那条链的 `chain_final_version`（最后一个被接受的版本，没有则 v0）。
  2. `final.md`：论文题目（`plan.json`）、六节、存档里的引用标记 `[@S01]`（界面可以据此把句子追溯到证据）、参考文献以 `[S01]` 标注。`final_numbered.md`：同一篇论文，引用按首次出现编号 `[1]`、`[1, 3]`（一个标记里的编号升序、去重），参考文献 `[1] …`。
  3. 参考文献条目只用 `Source` 元数据：作者最多写 3 位再加 "et al."，没有作者写 "Authors not listed"，年份未知写 "n.d."，venue、arXiv 号、DOI 有才写，最后是链接；不猜任何值。只列被引用的来源，未被引用的来源另列在 `references.json` 的 `uncited_sources`。
  4. `report.json`：`final_version_id`、`chain`、`strategy`、`stop_reason` 与一句解释、轮数、v0 与终稿的风格密度、各节词数、引用数、本次调用的逐节点耗时与成本（finalize 自己除外）与合计、整个运行的花费（`calls.jsonl`）、模式目标与实测、`pipeline.json` 的各次 attempt、运行中出过的错误。实测时间 = 各 attempt 记录下的节点耗时之和（不含等人选择的时间；进程被杀时没跑完的那个节点不计）；实测花费 = 本运行 `calls.jsonl` 的全部花费。
  5. 复用：输入哈希含链的 `loop_report.json`、v0、`plan.json`、文献文件、AI 使用说明的设置与模板、阶段版本，不含计时表。输入不变时 finalize 被复用，`report.json` 保留它第一次写下的计时；续跑之后的 `report.json` 由完成那次的 attempt 写。
  6. AI 使用说明：PROMPTS_V1 §18 的原文存为 `prompts/ai_statement.md`（不是给模型的提示词，只借用 `load_prompt` 填变量）；`writer_model` 为 writer 的模型名（策略 H 且 agent 模型不同时两个都写）；`n_sources` 为本运行来源数；`human_check_clause` 为空（流水线不记录人工抽查）。`PAPERTRAIL_AI_STATEMENT=1` 才附在两个 Markdown 文件末尾；0 或未设置不附；其他值报错，不当作"关"。
- 待开发者确认：固定文本写的是 "papers retrieved from Semantic Scholar and arXiv"，而今晚所有运行的 S2 都是 429、来源全部来自 arXiv。设置缺省关闭，所以现在不会输出这句；打开之前请决定是否把"来源服务"也做成由代码填写的变量（改 PROMPTS_V1 §18 与模板版本）。
- 影响：`papertrail scan` 的 `final` 现在由 `report.json` 解析（已有测试）。SPEC §5、§8 已同步。

## D-083 实测耗时与成本对照 SPEC §13 的目标：都达到，quick 模式在新题目上只剩 4 秒余量；目标不改（2026-12-04，生效；是否采取提速措施待开发者决定）
- 背景：步骤 11 要求实测 quick 与 full 的耗时和成本，达不到时找最慢的两个节点并记录对策，不悄悄改目标。
- 实测（DEVLOG 步骤 11；时间 = 各节点耗时之和，成本 = 本运行 `calls.jsonl`）：
  - quick（目标 ≤ 4 分钟、≤ $0.35）：DEV-04 新题目、没有任何缓存 3.93 分钟 / $0.0953；DEV-01 2.81 分钟 / $0.0750（read 命中缓存）；DEV-03（被杀后续跑，两次 attempt 合计）2.95 分钟 / $0.0774；DEV-01 策略 H 这次 1.12 分钟 / $0.0973（v0 之前全部命中缓存；按第一次付费的价格算，整条流水线约 $0.159）。
  - full（目标 ≤ 10 分钟、≤ $0.60）：DEV-04 2.69 分钟 / $0.1111（新模式，几乎没有缓存；O 第 1 轮全部被拒，所以只跑了 1 轮）；验收命令 DEV-02 1.09 分钟 / $0.0210（v0 之前全部命中步骤 05–07 的缓存，不是冷启动的数字；按第一次付费的价格算约 $0.108）。
- 结论：所有运行都达到了时间和成本目标；成本离目标很远（最贵的一次 $0.111）。quick 模式在新题目上 3.93 分钟，离 4 分钟只差 4 秒，现场演示有超时的风险。
- 最慢的两个节点（quick 模式）：
  1. scout：59–88 秒，其中约 45 秒是 Semantic Scholar 429 的退避（每个运行都遇到，B-001），其余是 agent 的回合和 arXiv 的响应（DEV-04 有一次 arXiv 请求用了 19 秒）；
  2. ideate：61–94 秒（full 的 DEV-04 为 38 秒）：每个想法 2 个查新检索词，arXiv 请求之间至少 3 秒，0 结果时逐个去词重查（DEV-01 有 6 次放宽），加上 writer 生成想法、judge 查新和重问。
- 可以采取的措施（今晚都没有做，因为它们改变系统的行为或依赖外部条件）：(a) 申请 S2 密钥（B-001），每个运行省约 45 秒；(b) 没有密钥时 quick 模式不问 S2（实测几乎总是 429），省约 45 秒，但偏离 SPEC "S2 优先"；(c) quick 模式的查新每个想法只用 1 个检索词、或不做逐个去词的放宽，可省 10–30 秒，代价是查新更粗；(d) 演示用的题目提前跑一遍预热缓存（步骤文件允许的"慢任务提前跑"）：缓存回放的运行约 1 分钟（主要是 S2 的退避）。
- 决定：目标不改；把 quick 模式的余量不足记为演示风险；现场演示建议先做 (a) 或 (d)；(b)、(c) 改变系统行为，需要开发者同意后再做。

## D-084 界面结构与"当前运行"（2026-12-04，生效）
- 背景：步骤 12 要求四页、刷新后仍显示同一运行、AppTest 冒烟测试。
- 选项：A 回调型页面（`st.Page(函数)`）；B 文件页面；C 侧栏单选框自制导航。
- 决定：B。`st.navigation` + `src/papertrail/ui/pages/*.py` 两行入口脚本，渲染逻辑放在 `ui/research.py` 等模块。当前运行同时在 `st.session_state["run_id"]`（侧栏选择器的 key）和 URL `?run=`：每次运行都把会话值写回 URL；新会话（刷新）从 URL 恢复，URL 里的 id 不存在时如实提示，不猜。在页面主体里切换运行用 `state.request_run`（侧栏下次绘制前生效）。
- 理由：AppTest 1.66.1 的 `switch_page` 只认已注册的文件页；`st.navigation` 有独立的 URL 路径。
- 影响：测试用 `at.switch_page("src/papertrail/ui/pages/<页>.py")`。

## D-085 "点一句看证据"的交互（2026-12-04，生效）
- 背景：Streamlit 没有"点句子"的控件；步骤文件要求不引入自定义前端组件。
- 选项：A 每个带引用的句子一个小按钮；B 句子下拉框；C 自定义组件。
- 决定：A。带引用的句子在正文里标 [n]，段落下方一排 [n] 按钮；左边是固定高度、可滚动的正文容器，右边证据栏保持可见；所选句子黄底。证据栏：被引来源（标题链接、年份、venue）、每条已核对证据的引句与转述、支持度审计结论（v0 的或 H 链的）；没有审计记录的改写句说明由哪一版引入、过了哪些检查。
- 理由：一键直达，最接近"点句子"；可滚动正文避免证据出现在屏幕外。

## D-086 并排对比与风格诊断的呈现（2026-12-04，生效）
- 决定：按句子对比（规范化空白后的 difflib），灰 = 未变、红 = 删、绿 = 新；默认与 v0 比较，列出路径上每轮每个工作项的接受/拒绝及原因，被拒候选折叠显示原因和文本差异（来自 `chains/<链>/rejected/`）。风格图只叫 "style diagnostics (density per 1,000 words)"，并写明不是 AI 概率、不是 GPTZero 分数。
- 理由：整段差异太碎（步骤文件常见问题表）；默认与 v0 比，能看到一条链的完整经过。

## D-087 存档读取的缓存（2026-12-04，生效）
- 决定：每个读取函数用 `st.cache_data`，键 = 运行目录 + 戳（文件数、最新修改时间、总字节；`os.scandir`）。戳在同一目录 1 秒内复用；界面自己写入（人工编辑、导出、录入）后显式失效。缓存参数不以下划线开头（Streamlit 不哈希这类参数）。LLM 网关用 `st.cache_resource`。
- 理由：DEV-01 有 186 个文件，`rglob` 每次约 20 ms、`scandir` 约 5 ms，一页要读十几次。
- 影响：命令行在界面之外写入的内容，在下一次交互时出现（最多晚 1 秒）。

## D-088 人工编辑一段（human_edit）的规则与存档（2026-12-04，生效；补充 SPEC §5、§9）
- 背景：SPEC §9 策略表的 human_edit："界面里人工改某一段，走同一套守卫"。
- 选项（存档）：A 给 LoopReport 增加 strategy "human_edit"，写 `loop_report.json`；B 链目录 `chains/human/`，不写 `loop_report.json`，另记 `edits.json`。
- 决定：B。版本 `human-v<k>`（k = 尝试编号，写一次，strategy `human_edit`，parent = 被编辑的版本，可以是任何已存档版本），另有 `audit/revision_r<k>.json`、`rejected/r<k>-<段落>.json`、`scores/`、`edits.json`（每次尝试一条）。规则：策略 O 段落候选的确定性检查（格式、未变、`check_revision` 严格模式、`verify_citations` 逐句复查）+ 同一个修改审计（`revision_audit`，judge）；不适用 `no_gain` 和 `unflagged_changed`（分数照记）；拒绝过的同一修改直接拒绝、不再送审（D-063 第 7 条）；已接受的同一修改返回原版本（`already_saved`），不写、不调模型；没有密钥时确定性检查照跑但不接受、什么都不写；被拒的尝试记 `eval/failures.jsonl`（stage `human_edit`，类型按 D-064）；账本与事件节点 `style_loop/human`。`chains/human/` 里已有 `loop_report.json` 时拒绝写入。
- 理由：LoopReport 的规则是线性的，被拒的一轮就结束链；人工编辑可以从任何版本开始、被拒后可以再试，硬套会扭曲语义。不写 `loop_report.json`，`list_chains`、`scan` 的 final 解析和 finalize 就不会把人工编辑当成流水线的最终版。
- 影响：SPEC §5 需补 `chains/human/`；扫描人工版本要显式写 `--versions human-v<k>`。

## D-089 示例运行只读（2026-12-04，生效）
- 决定：`config.examples_runs_dir()` = `<home>/examples/runs`（跟随 `PAPERTRAIL_HOME`，测试不读仓库副本）。示例运行可以查看和回放，不能人工编辑、导出扫描单元或录入分数；`runs/` 与 `examples/runs/` 有同一 run_id 时以 `runs/` 为准。
- 理由：示例运行是提交进 Git 的文件，界面不应改动它们。

## D-090 回放模式（2026-12-04，生效）
- 选项：A 在一次脚本运行里循环 sleep 并逐条输出；B `st.fragment(run_every)` 定时推进。
- 决定：A。按事件时间戳的原间隔重放，每个间隔上限 2 秒，速度 1x/2x/5x/20x/即时，默认 5x；每个节点一个 `st.status`，节点结束时显示该步结果（从存档读）；任何交互都会中止回放。只读存档，不联网，无需密钥。
- 理由：简单、可测（即时速度下 AppTest 一次跑完）；B 需要额外的状态机。

## D-091 GPTZero 截图上传与录入（2026-12-04，生效）
- 决定：上传的截图存到 `scans.screenshot_path` 指定的位置（PNG/JPEG 按文件头判断）；已有内容不同的截图时不覆盖（那是先前扫描的证据），提示先移走；保存前先在界面校验三个概率和类别，避免为错误输入落下截图；然后调 `scans.import_manual_score`；成功后整页重跑，表格立即显示新分数。
- 理由：证据文件与单元一一对应（PROTOCOL §5.5），不能悄悄替换。

## D-092 界面里的"最终版"与下载（2026-12-04，生效）
- 决定：最终版的顺序：`report.json`（finalize）→ 配置策略的已完成链 → 唯一完成的主链（O/H）→ v0；人工编辑本身不算最终版，"最新人工编辑"单独提供下载。finalize 写过 `final.md`（`[@Sxx]`）和 `final_numbered.md`（`[1]`）时两者都提供；版本下载保留 `[@Sxx]` 标记并附被引来源列表。

## D-093 实时运行的线程与流式显示（2026-12-04，生效）
- 背景：步骤 12 第 1、2 项：从 Research 页开始运行，运行期间逐条显示进度、页面不能像卡死；在选想法处暂停并接受选择；刷新不重启运行；图和 checkpointer 放进 `st.cache_resource`。已安装的 Streamlit 1.66.1 只允许脚本线程调用 `st.*`，用户的点击、换页、刷新会让 Streamlit 在下一个 `st` 调用处抛出 `RerunException`/`StopException`（`runtime/scriptrunner/script_runner.py` 的 `_maybe_handle_execution_control_request`）。LangGraph 1.2.11 在单任务的超步里直接在调用 `graph.stream` 的线程里执行节点（`pregel/_runner.py` 的快速路径）；各阶段自己还用线程池（read、draft、verify、revision、humanizer）写事件。
- 选项（谁跑图）：A 页面的脚本线程里同步 `graph.stream`，`on_event` 直接写状态框；B 每个动作一个后台工作线程跑图，页面脚本线程只负责显示。
- 选项（事件来源）：a 只用 `PipelineDeps.on_event` 回调（经队列交给脚本线程）：只有节点外壳的 start/end/error/interrupt；b 读本运行 `events.jsonl` 新增的完整行：包括阶段自己的事件（检索词、放宽的条件、每个工作项接受或拒绝）。
- 选项（显示）：i 页面里的阻塞循环（同 D-090 回放）；ii `st.fragment(run_every=…)` 定时重画。
- 决定：B + b + i。
  1. `LiveRunner`（`src/papertrail/ui/live.py`，不依赖 Streamlit）：一个编译好的图、一个 `InMemorySaver`，`thread_id = run_id`；`ui/state.live_runner()` 用 `st.cache_resource` 保存，每个应用进程一个。依赖（真实网关与文献客户端，与 `papertrail run` 相同）在第一次实时动作时才创建，那时 `.env` 已加载。
  2. 开始、选想法、从断点继续各启动一个守护线程：`graph.stream(..., stream_mode="updates")` 跑到暂停、结束或出错；结果（waiting 及可选的想法、completed 及终稿版本与停止原因、failed 及原因）记在 `Job` 上，最后设置 `done`。
  3. 存档就是队列：页面的脚本线程每 0.25 秒读一次 `events.jsonl` 自本动作起点（字节偏移）以来新增的完整行（半行留到下次），逐条写进 `st.status` 框；标签每秒刷新（当前是第几步、已用时间），页面一直在动。只有脚本线程调用 Streamlit；多个会话（两个标签页、刷新后的页面）可以同时跟随同一个运行，各自从本动作的第一条事件开始显示。
  4. 状态框画在运行标题下的容器里，跟随循环放在页面最后执行（Streamlit 允许写入之前创建的容器），所以下面的来源、想法等部分已按当时的存档画好，不会出现上一轮的"陈旧"内容；动作停止后 `st.rerun()`，整页按新状态重画，状态框变成折叠的"Last live action in this app"框（标签写结果，内容是该动作写下的全部事件）。其他三页在本运行正在跑时只显示一条提示和指向 Research 页的链接，不阻塞。
  5. 一个应用进程同一时间只跑一个动作：再按开始、选择或继续会被拒绝并说明原因（控制花费；账本、缓存不用考虑并发）。正在等选择的运行不算"在跑"。
  6. 守护线程：停止应用（终端 Ctrl+C）时运行也停，存档里状态仍是 running；下次打开时页面说明情况并提供"从断点继续"（D-094）。
- 理由：A 让运行依附于某一次脚本执行：用户一点按钮、换页或刷新，Streamlit 会在 `on_event` 写状态框时抛出 Rerun/Stop 异常，这个异常从节点里抛出，运行停在半路；B 让运行与页面无关。a 每步只有开头、结尾两行，ideate 期间可能一分多钟没有新行，也不满足 SPEC §12"检索了什么词、放宽了什么条件"；b 覆盖全部事件，天然支持多个读者和刷新后重新跟随。ii 在 AppTest 里不会自动触发定时重跑，不好测；i 与回放一致，测试里一次 `run()` 就把一个动作跑到停止。
- 影响：新文件 `ui/live.py`（运行器）与 `ui/live_view.py`（页面部分），`ui/state.py` 增加 `live_runner`；第一部分留下的接缝函数改为 `LiveRunner` 的方法（`start_run`、`pending_choice`、`choose_idea`、`resume_run`、`follow`）。

## D-094 "从断点继续"的语义、出现的位置，以及重启后的选想法（2026-12-04，生效）
- 背景：步骤文件第 7 项：任何失败都显示"哪一步、原因、建议的下一步"和"从断点继续"按钮。编排者给了两种做法：`continue_pipeline(run_id)`，或同一进程仍有状态时 `graph.stream(None, …)`。
- 选项：A 同进程有检查点时 `graph.stream(None, config)` 续跑同一个 attempt，否则 `continue_pipeline`；B 一律 `continue_pipeline`（新 attempt，与 `papertrail resume` 相同），先删除该线程的检查点（`InMemorySaver.delete_thread`）。
- 决定：B。
- 理由：一条路径，同进程与重启后行为一样；`pipeline.json` 记下每次继续（command 为 "web app: continue from the breakpoint"）；每个已完成的步骤在进度里显示 "reused its archived results"，看得到没有重复花钱；与命令行 `resume` 一致，有 `tests/test_graph.py` 的跨进程续跑测试作依据。为什么先删检查点，用探针脚本实测过（`build/scratch12b/`，已删）：同一线程上给新输入时，LangGraph 不会把上次失败、尚未执行的节点和 START 一起调度（我原先的担心不成立），但会保留以前调用的状态值（合并型 reducer 的 `nodes` 里留着旧 attempt 的节点记录，普通字段留着旧值）；删除后新 attempt 的状态与新进程里的 `resume` 完全相同。代价：已完成的步骤各做一次复用检查（离线测试里每步约 0.1 秒）。
- 按钮出现在：(1) Research 页每个失败的流水线阶段框下（九个固定阶段和本运行策略那条修改链；试运行链、G 臂、人工编辑的失败不是继续流水线会重做的事，仍显示原来的命令行提示，没有按钮）；(2) Draft & Revise 页 Style diagnostics 里失败的修改链（同样只限流水线那条链），点了之后切到 Research 页跟随进度；(3) Research 页上存档说 running 或 interrupted、但本应用既没在跑、也不持有暂停状态的运行（应用重启过，或者另一个进程在跑：提示里写最后一条事件是多久以前，并提醒先确认没有别的进程在跑）；(4) 没有失败阶段可显示的失败运行（例如 --auto 规则一个想法也没选出）。示例运行只读，按钮禁用并说明原因。继续时用 `pipeline.json` 记录的设置（包括是否自动选想法），与 `resume` 相同。
- 重启后的选想法：只有本应用持有暂停状态（检查点里有 pick_idea 的中断）时 "Choose this idea" 才可用。应用重启后，按"从断点继续"：前面的步骤全部复用（测试里 0 次模型调用），运行重新停在 pick_idea，再选。没有做"一次点击 = 继续 + 选择"：那会把两个动作合成一个，出错时更难说清停在哪一步。

## D-095 示例运行 `examples/runs/`；`.gitignore` 与 `.gitattributes` 的两处修正（2026-12-04，生效）
- 背景：步骤文件第 9 项；编排者指定两个运行，要求逐字节复制，公开前扫描。
- 决定：复制 `20261203-235357-dev-01-b9fe`（DEV-01 quick，策略 O，终稿 O-v1，41 个文件，547,453 字节）与 `20261203-235704-dev-01-c743`（DEV-01 quick，策略 H，终稿 H-v1，52 个文件，723,697 字节），逐文件 SHA-256 比对一致。
- 扫描（`build/scratch12b/scan_examples.py`，用后删除；只输出类别、位置和打码的片段）：OpenAI/Anthropic/AWS/GitHub/Google/Slack 的密钥模式、Bearer 与 api-key 赋值、电子邮件、Windows 盘符路径、`/Users`、`/home`、UNC 路径、`.env` 变量的赋值与变量名、本仓库的目录名、本机用户名、用户目录名、主机名。两个运行都是 0 处。扫描脚本先在一个合成文件上验证过每一类都能检出。另外人工核对：manifest 的 `config_snapshot` 只有与 SPEC 默认值相同的预算（0.60 / 10.00）和价格表；H 链的 `system_prompt.md` 里的 SKILL 文本与仓库已提交的 `third_party/humanizer/SKILL.md` 相同（MIT，README 已致谢）。
- 两处仓库配置的修正：(1) `.gitignore` 的 `runs/` 没有前导斜杠，连 `examples/runs/` 也忽略了，与它上面的注释"curated samples live in examples/runs/"矛盾，示例运行根本提交不进去（`git check-ignore -v` 确认）；改为 `/runs/`（仓库里只有这两个名为 runs 的目录，其他不受影响）。(2) `.gitattributes` 加 `examples/runs/** -text`：本机 `core.autocrlf=true`，不加的话别人在 Windows 上检出会把 LF 换成 CRLF，副本就不再与存档逐字节相同（manifest 里有输出文件的 SHA-256）；先例是 `third_party` 那一行。
- 影响：示例运行在界面里只读（D-089），可以离线回放（D-090）；`tests/test_ui_live.py` 把提交的副本复制进测试的临时目录，渲染页面并回放两次（conftest 阻断网络）。

## D-096 网页里"自动选想法"的选项与 `pipeline.json` 里的命令名（2026-12-04，生效）
- 决定：Brief 表单加一个勾选框 "Pick the idea automatically (the --auto rule)"，默认不勾：运行停在 pick_idea，由人在想法卡片上选。勾选时 `auto_reason` 为 "the 'pick the idea automatically' option of the web app"。网页发起的 attempt 在 `pipeline.json` 里的 command 是 "web app: start" 和 "web app: continue from the breakpoint"。
- 理由：命令行有 `--auto`，界面要能做同样的选择；默认由人选，因为 Research 页正是演示"由人选择"的地方。

## D-097 plan 回答的结构：每个正文节一个必填字段（2026-12-04，生效）
- 背景：运行 `20261204-025414-dev-01-b542` 在 plan 失败："PlanError: the plan is unusable even after one re-ask: section related_work appears 2 times"。两次模型回答都在缓存里，重跑确定性复现：把这次运行和两条缓存拷进 `build/` 下的隔离目录、不设密钥（缓存未命中会直接报错而不会联网）、执行 `papertrail resume`，0.4 秒报同样的错，花费 $0。两次回答都把 Related Work 拆成两段：第一次 6 + 6 条（第一段泛泛定位；第二段是查新给出的三篇最接近工作 S10、S08、S02，每篇一条 `literature_fact` 加一条"我们的不同"），重问后 8 + 4 条，总数仍是 12，每段都卡在 4–8 条之内。根因：`PlanDraft.sections` 是列表、每项用枚举自报节名，严格 JSON schema 表达不了"每节恰好一次"，非法的回答照样通过 schema，只能在付费之后由代码拦下；直接诱因是提示词里"每节 4–8 条"与"最接近的工作逐篇写一对论断"（D-060）互相挤压，重问提示"每节只给一次、其余保持不变"化解不了这个冲突。归类：我们的 bug。账本里 10 个运行共 16 次真实 plan 调用，重复节只出现在这次运行的 2 次里。
- 选项：A 每个正文节一个必填字段，从结构上杜绝重复和缺节；B 代码合并重复的节并如实记录；C 结构性失败时换 nonce 重新采样一次。
- 决定：A。
  1. `PlanDraft.sections` 改为 `PlanSectionsDraft`，字段 `sec1_introduction`、`sec2_related_work`、`sec3_methodology`、`sec4_experiments`、`sec5_conclusion`（`schemas.PLAN_SECTION_FIELDS`），代码映射回五个节名；`SectionPlanDraft` 去掉 `section` 字段。`plan.json`（`PaperPlan`）格式不变。
  2. 字段名带前缀的原因：OpenAI 的 Structured Outputs 指南（developers.openai.com，"Key ordering" 一节）写明 "When using Structured Outputs, outputs will be produced in the same order as the ordering of keys in the schema."，而网关发出的 schema 键按字母排序（`sort_keys=True`）。不加前缀，模型会先写 conclusion 的计划，最后写 related_work；旧的列表结构下模型按论文顺序写。前缀用 `sec` 而不是 `s`：提示词里来源编号是 S01、S02。
  3. 网关解析结构化回答时，同一 JSON 对象里重复的键算 schema 校验失败（`json.loads` 默认静默保留后一个，会悄悄丢掉一节），走已有的"带着错误重问一次"。
  4. 不改 `plan.md`，不改每节 4–8 条的上限，不升 plan 的 `STAGE_VERSION`。
- 理由（正确 > 简单 > 省钱 > 快）：A 让重复和缺节对任何想法、任何提示都写不出来；Related Work 的全部论断落在一节里，超过 8 条只是已有的软警告（重问一次后记为警告）。B 是启发式修补：两个目标留哪个、两段重叠或矛盾怎么办都要猜；它只管重复不管缺节，非法状态仍可表达。C 碰运气：这个输入两次都拆，原因是系统性的，重采样可能再拆；每次发生多 1–2 次调用（约 $0.011–0.024），多 10–20 秒。
- 影响：
  - 缓存：schema 是缓存键的一部分，旧的 plan 回答缓存不再命中（不删除）；以后同一题目重跑，从 plan 起都要真实调用。
  - 已有运行：plan 的输入哈希不含 schema，`plan.md` 与 `STAGE_VERSION` 都没变，已有运行续跑时照常复用存档里的 plan，不会触发 `V0FrozenError`（测试用一个示例运行验证：复用、零调用）。`examples/runs` 不受影响。旧运行 `plan_report.json` 的 attempts 里留着旧的列表形状，只有 plan 节点写它，没有代码读它。
  - 检查与测试：D-060 第 2 点的"结构问题"一类不再存在。`check_plan_draft` 的缺节/重复检查、`plan_from_draft` 的"节出现两次"检查及其测试删除，由 schema 层面的测试取代：五个字段必填且只有这五个，缺节或多出一节通不过校验，重复键被解析拒绝，键按字母排序后正好是论文顺序。"缺节重问后失败"的测试改为"缺节的回答在 schema 层被拒（网关重问一次后失败）"。守卫从事后检查挪进了 schema，没有放宽。
  - 遗留（记入 BLOCKERS，冻结前决定）：4–8 条上限与逐篇成对论断的冲突仍在，现在表现为软警告和一次重问；所有结构化回答的键序都是字母序，没有经过设计。

## D-098 第二部分启用时的文档同步；`eval/PROTOCOL.md` 升到 v1.1（2026-12-07，生效）
- 背景：步骤 13–17 原先标为"第二部分（暂缓）"。12/07 用户和顾问写了 `docs/build/PART2_PLAN.md`，它的第 3 节要求把旧文件同步过来。同步发生在冻结标签之前，也在任何留出任务、任何 GPTZero 分数出现之前。
- 选项：A 只加新文件，旧文件不动，靠权威顺序解决冲突 / B 逐项改旧文件，让它们与新计划一致。
- 决定：B，按 `PART2_PLAN.md` 第 3 节逐项执行：
  1. `docs/SPEC.md`：§9 策略阶梯加 R（定义指向 `STEP_09C`），S4 并入 R，S3 标为不做（理由指向综述）；§9、§11 加 `revise --keep-going` 和 `eval run --arms`；§10 加"账号一次扫不下全文时的口径"；§12 指向 `STEP_12B`；§16 的优先级指向 `PART2_PLAN.md`。
  2. `eval/PROTOCOL.md` v1.1：对照臂 B0、v0、G、O、H、R，HE 只做演示任务；GPTZero 默认级别 lite，各级内容按"选定臂"重写；读者研究的 A1 改为冻结时选定的那条臂的终稿。文首有修订说明。
  3. `STEP_13`–`STEP_17`：页首的"暂缓"提示框换成一行入口说明；对照臂补 R；`eval run` 加 `--arms`；`eval report` 加 E6 的两张表；步骤 14 的平台期实验和"往前一步"改为以 `eval/EXPERIMENTS.md` 的 E1、E2、E3 为准。
  4. `docs/BLOCKERS.md`、`docs/BUILD_GUIDE.md`：状态和步骤索引。
  5. `CLAUDE.md` 的"当前阶段"一段不改，只写建议稿给用户（见 DEVLOG 同日条目）。
- 理由：协议允许冻结前修改并要求记入 DECISIONS；两处口径不一致的文档比一处改过的文档更容易让人在冻结后做错事。
- 影响：没有代码改动。PROTOCOL 的主指标（全文 `ai` 概率，v0 对终稿配对）、读者研究的题量和计分、诚实规则、不可降级项都没有变。`STEP_13` 的 `--arms` 和 E6 两张表由步骤 13 实现。

## D-099 `.gitignore` 的 `build/` 锚定到仓库根目录（2026-12-07，生效）
- 背景：`.gitignore` 第 13 行的 `build/` 没有锚定，`git check-ignore -v docs/build/PART2_PLAN.md` 命中它，`git ls-files docs/build` 是空的：`docs/build/` 下的全部步骤文件（`STEP_00`–`STEP_17`、`STEP_09B` 和 12/07 的四个新文件）从来没有进过仓库，而 `CLAUDE.md`、`BUILD_GUIDE.md` 都把它们当作仓库的一部分来引用。
- 选项：A 改成 `/build/` / B 保留 `build/` 再加一条 `!docs/build/`。
- 决定：A。
- 理由：这条规则本来要忽略的只是根目录下 Python 打包产生的 `build/`；A 把意图直接写出来，B 多一条例外规则。D-095 对 `/runs/` 做过同样的修正。
- 影响：`docs/build/` 下 23 个文件第一次进仓库。根目录的 `build/`（`build/handoff/`、`build/acceptance/`）仍被忽略，已用 `git check-ignore -v` 确认。

## D-100 策略 R 的设计取舍（2026-12-08，生效；规范见 `docs/build/STEP_09C_rewrite_arm.md` C、D、G 部分）
- 背景：O 只改被点名的地方，H 一有疑点整节回滚，G 整节重写但没有约束和择优。R 要做到"把全文真的改写一遍，同时保住内容"。步骤文件规定了算法骨架和三份提示词的原文；下面是规范已定的取舍和实现时由我定的细节。
- 规范已定的取舍：
  1. 写作模型看不到旧句子，只看论断卡、前后段的一句话要点、两段人类范例和硬约束。目的是打断"照着原句微调"。
  2. 版本的接受不要求 3% 的增益：至少一段被接受、全文 D 不高于上一版，这一版就是已接受的；增益不到 3% 时链以 `plateau` 停，但这一版保留为终稿；D 升高时这一版以 `accepted=false` 存档并登记失败案例。
  3. SPEC §9 原来的 S4（范例引导）并入 R；S3（检测器反馈）不做。
- 实现时定的细节：
  1. **一切以 v0 为锚。** 论断卡每一轮都从 v0 的段落抽（同一请求，第 2 轮起命中缓存，不花钱）；守卫、引用复查、审计都拿候选和 v0 的段落比，不和上一轮的改写比。这样意思不会一轮一轮地漂移，长度、可读性的限制也始终相对 v0。R 不改段落数，段落编号逐版不变，所以 v0 的段落总能对上。
  2. 第 2 轮起的工作项"仍有加权风格发现的段落"包括：段内有句级发现的段落，以及所在节有节级发现（句长、段长、段落形状、连接词密度）的段落；再加上一轮没有候选被接受的段落。不算节级发现的话，占 D 一半以上的对称性一类在第 1 轮之后就没有机会再改。
  3. "恰好 3 个候选"用三个必填字段 `candidate_1..3` 表达，不用列表（D-097 的教训：严格 schema 表达不了"恰好 N 个"）。论断卡和审计回答里标识段落的字段叫 `paragraph_id`、`item_id`，不叫 `id`（项目约定：面向模型的 schema 不带 `id`）。提示词原文没有改。
  4. 论断卡请求里每个段落写成"编号加逐句编号的句子"，句子由代码切分，避免模型和代码对缩写的切分不一致导致卡数对不上。
  5. 前后段的"一句话要点"取相邻段第一张卡的 claim，不另外调用模型；相邻段的卡没通过复核时写 "not available"。
  6. 第 5 步排序时，前面段落"在位"的是它排第一的候选（审计在排序之后、按节批量做，排序时还不知道谁会被接受）。审计后若改用了排第二的候选，后面段落的密度是按排第一的算的；最后由第 7 步的全文 D 兜底。
  7. 记录：`candidates/r<k>/<段落编号>.json` 存三个候选的全部检查结果；`rejected/r<k>-<段落编号>.json` 按 O 链的格式每个没有被接受的段落存一份（界面的"被拒的修改"直接读它，不需要特判）；每个被拒的候选在 `eval/failures.jsonl` 里一行。`RevisionRound` 的 `candidates`/`accepted`/`rejected` 按段落计，新增的 `candidates_generated`、`candidates_passed_checks`、`rewrite_ratio` 只在 R 的记录里出现。
  8. 审计五项的原因编码：`audit:claims`、`audit:certainty`、`audit:new_content`、`audit:citation_attachment`、`audit:fluency`，没有答复记 `audit:missing`；另有 `cards_mismatch` 和 `guard:exemplar_overlap`。密度升高的候选用已有的 `no_gain`。
  9. `revise --strategy R` 缺省 2 轮（与运行模式无关），最多 5 轮；流水线里是 `min(2, 模式的轮数上限)`，quick 模式因此是 1 轮。
- 影响：R 链有自己的 `R_STAGE_VERSION`，不改变 O、G、H 链的输入哈希。首次真实运行的结果（改写比例约 25%，未达 60%）和原因见 DEVLOG 步骤 09C 与 `build/handoff/QUESTIONS.md` 的 Q-003。

## D-101 人类范例池的规则与校验工具（2026-12-08，生效；顾问指令 S-002、S-003）
- 背景：R 给写作模型看两段人类段落。第一批 12 段由顾问从三篇 CC BY 论文的出版方 PDF 里提取（S-002）。校验工具用项目统一的计数器 `text.word_count`，`calib/H004` 数出 201 词（清单里的 200 是按空白切分数的），超出 README 的 80–200 一个词；如果据此排除，related_work 只剩一段，R 不能运行。
- 选项：A 范例池只排除"不可用"的行，"收集规则"类的问题照常报告但不妨碍当范例 / B 严格按校验结果排除 / C 校验改用空白切分计数。
- 决定：A（顾问 S-003 同意）。不可用 = 文件读不了或不是 UTF-8、不是恰好一段、split 或类别不对、必填列为空、发表日期不早于 2022-11-01、calib 与 study 文本重复、编号或文件重复。收集规则 = 词数不在 80–200、含 "Table 2" 这类编号指代。另外：只读 `calib/`；只用 `license` 和 `license_checked_on` 都填了的行；三类各至少 2 段、至少 3 篇论文，不够就报错说明缺什么，没有无范例模式。
- 其他：范例按 `run_id|section|段落序号|轮次|候选批次` 的 SHA-256 确定性选取；范例池的编号和文本哈希进入 R 链的输入哈希；`ATTRIBUTION.md` 由 `refs attribution` 从清单生成；`eval/human_refs/_inbox.txt`（S-001 的粘贴文件，已被 S-002 作废）加进 `.gitignore`。
- 影响：读者研究出题时的 80–200 过滤不放宽（步骤 13 的 `study build`）。H004 的 201 词、H006 含公式符号留给用户决定换不换（BLOCKERS B-017）。

## D-102 `revise --keep-going` 的语义与存档格式（2026-12-08，生效；`STEP_09C` F 部分）
- 背景：平台期实验要看"反复让模型改得像人"时分数怎么走，而现有规则是分数没改善就停，G 在一个任务上只有一个数据点。
- 决定：
  1. 带开关时，链不因 `plateau` 停：每一版照规则记录是否达标（`accepted` 真或假），无论是否达标都作为下一轮的输入；`final_version_id` 仍是最后一个达标的版本，所以 `scan`、`finalize`、报告里"终稿"的含义不变。仍然停止：到 `--rounds`、`no_work_items`、`no_accepted_changes`、出错。
  2. 只支持 O、G、R；H 的版本接受本来就不看增益，带开关直接报错。流水线和界面不用它。
  3. `loop_report.json` 的 `keep_going` 只在为真时写入；输入哈希也只在为真时多一个分量。不带开关的链，文件的字段和哈希与改动前完全一样（测试核对了字段集合和哈希）。同一条链不能中途开或关这个开关（报 `ChainConflict`）。
  4. `LoopReport` 的校验相应放开两处：`keep_going` 为真时未达标的一轮后面可以有下一轮、可以在未达标的一轮上以 `max_rounds` 结束；策略 R 可以在已接受的一轮之后以 `plateau` 结束（D-100）。其他策略、不带开关时的校验不变。
- 影响：验收运行 `…-f175` 的 `G5` 链 5 轮都有分数（10.59 → 10.60 → 10.61 → 10.54 → 10.78 → 10.80），终稿仍是 v0。

## D-103 冻结前的小修复 A1–A5 的决定（2026-12-08，生效；`STEP_09C` A 部分）
- A1 语病守卫的叠词误报：`DOUBLED_WORD_RE` 加 `(?!-)`，第二个词后面紧跟连字符时不算叠词（"depends on on-chain metrics"）。这是移植版与 `reference/quality_guard.py` 唯一的行为差异，参考实现不动。没有放宽：真叠词（"on on the chain"、"on on" 后换行、"The the on-chain"）仍被拒，有测试。
- A2 `stage_failed` 统一记失败：写 `runs/<id>/failures/<阶段>_<UTC 时间>.json`（错误、输入哈希、起止时间、该阶段的模型调用及其 cache_key、最近 20 条事件），并在 `eval/failures.jsonl` 追加一条严重度 3 的记录。类型按异常名分两类：预算、提供方、文献或检测服务、网络算 `infra`，其余算 `other`。同一任务同一错误只记一行（D-041 的口径）。记账本身出错时写一条 error 事件，不盖掉阶段自己的错误。运行 `…-b542` 12/04 的 plan 失败已补记，行内注明是事后补记。
- A3 v0 里普通名词短语被写成标题式大写：根因在 plan。plan 提示词要"canonical names"，模型有时把术语写成专名（"Mixed-Feature Model"、"On-Chain Metrics"），写作提示词要求"use these exact names"，于是照抄；受保护术语列表是小写的，不是来源。选的修法是改 plan 提示词（在源头修），不选"在写作提示词里叫它别大写"（治标，且术语表与受保护术语不一致）和"代码里把术语转小写"（分不出专有名词）。plan@v3 加了句内小写的规则和例子；首次 R 真实运行发现例子被模型照抄成术语（"the predictive model"、"held-out test set"），带冠词的术语名成了任何改写都保不住的受保护术语；plan@v5 去掉例子、禁止带冠词、要求每个条目有自己的 concept。受影响的测试：原来验证"示例运行在 D-097 之后复用 plan"的那条，改为验证"plan 提示词变了以后，已冻结的旧运行不会被重新规划"（顾问 S-003 核对过）。
- A4（B-015）"每节 4–8 条"与"最接近的工作逐篇写一对论断"冲突：采用 BLOCKERS 里记录的"成对论断只要求前两篇"，并取改动最小的做法：只改提示词一句（最接近的两篇各写一对，其余每篇一条 `literature_fact`），代码里"每篇最接近的工作都要在 Related Work 被引用"的检查不变，条数上限不变。不选放宽 Related Work 上限（要同时改提示词、配置和检查）和维持现状（冲突还在）。
- A5（B-016）结构化回答的键按字母序：冻结前不改。schema 是缓存键的一部分，改了会让所有结构化调用的缓存失效并改变已经验证过的行为。记为已知局限；新 schema 的字段命名不迁就字母序。
- 影响：plan 提示词从 v2 变到 v5，plan 阶段的输入哈希随之改变：12/04 的旧运行续跑到 plan 时会报 `V0FrozenError`（已冻结的不重做），回放、`revise`、`scan` 只读存档，不受影响；`examples/runs/` 不受影响。

## D-104 评估工具（步骤 13）的实现取舍（2026-12-08，生效）
- 背景：步骤 13 由一个分身在独立 worktree 里实现并做单元测试（零真实调用），主会话拣入后做真实验收。下面是对 `STEP_13`、`eval/PROTOCOL.md` 的解释和偏离。
- 决定：
  1. **系统运行到 v0。** `eval run` 直接调用各阶段函数（intake 到 verify，用 `--auto` 规则选想法），不走 LangGraph 流水线，所以这些运行没有 `pipeline.json` 和 `final.md`。这样 v0 不依附于任何一条臂。
  2. **各臂是同一个系统运行里的链**，链名就是臂的字母：G 2 轮、O 2 轮、H 1 轮、R 2 轮（`config.EVAL_ARM_ROUNDS`），都用 full 模式。只要了链的臂会自动补上 v0。一条臂失败不影响其余的臂，失败计入结果并写入 `eval/failures.jsonl`（stage `eval_run`）。
  3. **留出集的臂来自预注册文件。** `eval/PREREGISTRATION.md` 里要有 `heldout_arms: B0, v0, R, G` 和 `selected_arm: R` 这样的行；缺文件或缺行就报错。
  4. **B0。** 提示词变量：字数取各节预算中点之和取整到百位（1900）；没有目标会议时写 "not specified"；constraints 和起始年份不传（`baseline_plain` 没有这两个槽位）；输出上限 8000 token。六节齐全时另存一份 `versions/v0.json`（去掉它自己的引用标记，规则 `baseline_markers@v1`，不含参考文献表），这样现有的 lint 和 scan 可以直接用；`baseline.md` 保留原文；结构不完整的回答不生成版本，也就没有风格、可读性和扫描数。
  5. **B0 的切节。** Markdown 的层级就是层级：`## Methodology` 下面的 `###` 是它的小节，不管小节标题像不像别的章节名；一个章节只以嵌套标题出现时仍然算它存在（对基线从宽）。真实运行里第一份基线的 methodology 被记成 0 词，就是没有按层级归并造成的，已修（dcc3371）。
  6. **B0 的引用初筛。** 标题相似度 ≥ 0.90 且年份（±1）与第一作者不矛盾记 found；≥ 0.75 或有矛盾记 suspected；另有 unparsed 和 unchecked。**只有每个服务都作答了才会记 not_found**：某个服务不可用而其余服务查不到时记 unchecked（真实运行里 Semantic Scholar 返回 429 之后，arXiv 把 5 篇真实存在的期刊论文和专著"查无"，已修）。自动结论只是初筛，报告以人工复核的计数为准，两个数都给。
  7. **抽样。** 支持度抽样的版本是 `--arm`，否则是预注册的 `selected_arm`，否则 v0；自动审计的结论放在 `support_key.json`，不出现在给人填的表里（先抽后看）。M3a 只在抽到的句子与被审计过的 v0 句子措辞相同时计算。修改抽样只取已接受轮次里被接受的修改。种子固定为 `config.EVAL_SAMPLE_SEED`。
  8. **读者研究。** `study build --dry-run` 写到 `eval/study/dry_run/`、缺省用开发集；正式出题需要 `--arm` 或 `selected_arm`，可用的人类段落少于 8 段就拒绝；只用许可已填写的行；从不读 `calib/`；80–200 词的过滤不放宽。答案表在 `eval/study/private/`，已加进 `.gitignore`。
  9. **E6。** 表 1：v0 的段落对全部人类参考段落（calib 加 study），按段落的 D 算 AUC，报告两边的样本量。表 2：已扫描单元少于 5 个或 AI 概率的极差不到 5 个百分点时写"无法判断"，不报系数。
  10. **花费口径。** v0 的花费是该运行 `calls.jsonl` 里不属于任何链的调用之和；链的花费取 `loop_report.totals`；后来复用的部分保留第一次的数。
  11. **平台期汇总**（步骤 13 之外，E1 需要）：`eval plateau` 读指定链的逐轮记录，写 `eval/results/plateau/`（77567ec）。
  12. 图表是手写的 SVG，没有新增依赖。`RunManifest` 加了一个字段 `kind`（`pipeline` 或 `baseline`，缺省 `pipeline`），旧的 manifest 照常读。
- 影响：`eval run` 把 v0 和四条链放在同一个运行里，会碰到每个运行 0.60 美元的上限；实验命令按 `OVERNIGHT_PART2.md` 把 `PAPERTRAIL_RUN_BUDGET_USD` 对单条命令临时设为 3，总上限不变，流水线的默认值不变。

## D-105 修改审计的编号解析（2026-12-08，生效；顾问指令 S-004，用户可否决）
- 背景：策略 O、G 的修改审计（`revision_audit`，每轮一次批量调用）按编号把回答对回候选。审计模型经常把编号写成它在提示词里看到的整行标题，例如 "Pair 1 (Introduction, paragraph 2)"；`normalize_pair_id` 只认 "Pair 3"、"#3"、"3." 这类写法，于是整份回答被判成"答了没问的、该答的没答"，重问一次仍然如此，候选全部按 `audit:missing` 拒掉。12/08 的开发集运行里 4 次审计调用、13 个候选受影响，按编号开头的数字去读，审计实际判通过的 8 个、不通过的 5 个；O 在 DEV-02 上因此没有任何产出。12/04 的 F-20261204-001713-6542 是同一现象，当时在 B-016 里猜成了键序问题。
- 选项：A 修解析，取编号开头的整数 / B 不修，按现状报告 / C 改审计提示词里每一对的标题写法。
- 决定：A。只在回答的编号以可选的 "Pair"（或原来就认的 "Item"、"Id"、"#"）加一个整数开头、且整数后面不再跟字母数字时取这个整数。没有数字的编号、没问过的数字、漏答的对，照旧按 `audit:missing` 拒绝；同一个编号答了两次的处理不变。审计的提示词、三项检查、任一项为假即拒都没有动。
- 理由：这是读回答时的解析错误，不是审计标准的问题；现状是把审计已经给出的结论丢掉。不选 C：改提示词里的标题会改变审计模型看到的输入。
- 谁定的：构建代理先按"改动已有审计的处理，只有用户能定"停下并提问（Q-005）；顾问裁定它属于解析错误、不属于严格度，要求现在修并保留旧链、两套数字都报告，早上单独报给用户，用户可以否决。改动是单独一个提交（d56ee97），可以整笔撤回。
- 影响：O、G 链的 `STAGE_VERSION` 升到 3，已存档的 O、G 链原样保留，同名重跑会被拒绝并提示另起链名。修之前的开发集结果快照在 `eval/results/dev_before_audit_fix/` 和 `eval/results/plateau_before_audit_fix/`；修之后重跑的链另起名字。定版只用修后的数字（S-004）。策略 R 自己的审计和论断卡从一开始就按段落编号匹配，12/08 起也改成从回答里取出编号（`block_id_in`），避免同类问题。

## D-106 策略 R 在首次真实运行之后的修订（2026-12-08，生效；顾问指令 S-004）
- 背景：R 在 DEV-01 full 上的两次真实运行改写比例只有 25% 左右（验收线 60%），被接受的 5 段里有 3 段把"计划"写成了现在时。根因见 DEVLOG 步骤 09C：论断卡丢术语且限 30 词、候选偏短、按节密度淘汰会罚更短的候选、卡片把计划记成 states。
- 决定（都不碰已有守卫和审计的严格度；可读性守卫不动）：
  1. P1 写作提示词里的词数区间取原段的 0.95–1.20（`config.REAUTHOR_PROMPT_LENGTH_RATIO`），守卫仍是 0.75–1.30。
  2. P2 论断卡的代码复核加一条：句中的受保护术语和缩写必须逐字出现在这张卡的 claim 里。
  3. P3 `reauthor_cards` v2：claim 不超过原句长度，保留每个限定语和列举项。
  4. P4 第 5 步改为按该节的"加权问题数"淘汰和排序，不再按每千词密度；`STEP_09C` C 部分第 5 步和 SPEC 已同步。
  5. P6 论断卡的复核再加一条：status 为 our_plan 的卡 certainty 不能是 states。
  6. `reauthor_write` v2：硬约束加一句，our_plan 的卡用将来时或计划的说法。`reauthor_audit` v2：certainty_preserved 要求逐句核对时态和情态。不新增确定性的时态守卫，那一项留给用户。
- 约定：改完在 DEV-01（`…-f175` 的 v0）另起链名重跑并报告；改写比例仍不到 60% 就如实报告，不再为这个数字追加改动，R 以实测结果进入 E1、E2、E3（S-004）。之前 R 链里已被接受、把计划写成在做的几处保持登记为失败案例。
- 影响：`R_STAGE_VERSION` 升到 2，三份提示词升到 v2；12/08 凌晨的两条 R 链（`…-2ac0`、`…-f175` 的链 `R`）原样保留。

## D-107 开发集实验里的几处做法（2026-12-08，生效）
- **修后重跑不覆盖旧链。** `eval run --chains O=O-fix,G=G-fix` 让一条臂在同一个系统运行里另起链名重跑，状态文件把先前的结果留在 `earlier` 里，指标、抽样、读者研究出题都按状态文件记的链名读（提交 8147643）。理由：版本不可改写；修前修后要能并排核对。
- **E1 的链名。** 修前是 `G5`、`O5`，修后是 `G5-fix`、`O5-fix`，R 是 `R5`；平台期汇总读修后的三条，修前的汇总快照在 `eval/results/plateau_before_audit_fix/`。
- **GPTZero 走官方 API。** 用户当晚提供了密钥；每个任务的各版本在同一条命令里扫完，每个单元只扫一次，原始返回存 `runs/<运行>/scores/gptzero/raw/`。计划外多扫的单元都在记录本里写明（H 的终稿、DEV-01 上未被接受的 R5-v1、DEV-04 的 R-v2）。DEV-02、DEV-03 没有扫（E1、E2 和定版规则第 3 条只需要 DEV-01、DEV-04）。
- **人类段落的校准扫描提前到今晚做**（顾问 S-004 对 Q-004 的答复）：只扫 `study` 份、去掉方括号数字引用标号（`human_ref_text@v1`，已写进 PROTOCOL 第 5 节），命令 `scan calibration`，记录在 `eval/gptzero/calibration/`。
- **单次运行上限。** 实验命令对单条命令把 `PAPERTRAIL_RUN_BUDGET_USD` 设为 3（`OVERNIGHT_PART2.md` 允许），总上限和流水线的默认值没有动。

## D-108 策略 R 的成版规则改为比较全文加权问题数（2026-12-08，生效；顾问指令 S-005）
- 背景：D-106 把第 5 步的淘汰改成了按加权问题数，但第 7 步仍按全文 D（每千词密度）决定一版是否被接受。开发集上 R 在 DEV-01 接受了 12/16 段（加权问题数 21.5→21.0，词数 2031→1924，D 10.59→10.91），在 DEV-02 接受了 15/16 段（加权问题数 12.5→12.5，词数 2062→2050，D 6.06→6.10），两版都因 D 略升被整版作废，终稿退回 v0。
- 选项：A 第 7 步也比较全文加权问题数 / B 维持现状如实报告 / C 两者取其一即接受。
- 决定：A（顾问 S-005）。至少一段被接受、且全文加权问题数不高于上一版，这一版就被接受；D 照常记录和报告；长度由长度守卫管。第 8 步"增益不到 3% 就停"仍按 D 计（指令只改第 7 步）。
- **这是事后修改，要写明：** 规则是在看到开发集（E3）的结果之后改的，发生在冻结之前，改的是今晚新加的臂 R 自己的规则，不涉及已有的守卫和审计。旧链（各运行里的 `R`、`R5`）原样保留，重跑的链另起名字（`R-w`、`R5-w`）。记录本、预注册草稿里都注明。
- 影响：R 的终稿的 D 可能略高于 v0（步骤 09C 验收第 4 条"终稿的 D 不高于 v0"在这种情况下不成立，以加权问题数不升为准）。定版规则第 4 条比较的仍是终稿 D 的均值，所以这条修改会让 R 在 DEV-01、DEV-02 上的终稿 D 从 v0 的数变成略高的数。`R_STAGE_VERSION` 升到 3。

## D-109 步骤 12B：界面改造里的几处选择（2026-12-08，生效）
- **页名。** Start、Draft & Revise、Evaluation、History & export。模块名和文件名不变（`research.py`、`runs_export.py`），所以页面路径和测试里的路径不变。理由：页名是给读者看的，文件名是给代码看的，改文件名只会让历史和测试变乱。
- **进度条的五步，以及"这一步做完了"的判定（只读存档，不读内存）。** 1 Brief：intake 不在运行也没有失败。2 Papers & idea：`idea.json` 存在。3 First draft：`versions/v0.json` 存在。4 Revision：这篇论文的那条链的循环报告已完成（链名取自 `pipeline.json`；分步做出来的论文，O/H/R 任一条完成即算）。5 Evaluation & export：已导出，且初稿与终稿的每个不同文本都有分数（只读的示例运行导出过即算完成）。当前步（第一个没做完的）的状态：它的某个阶段失败或运行状态是失败 → failed；有想法但还没选、运行被中断、或还有文本要扫 → waiting；清单写着 running 或 created → in progress；否则 not started。
  - 没有 `pipeline.json` 的分步论文不看清单里的状态：那个字段只描述最后一条命令。
  - "是不是这个界面在跑它"和"还剩多久"在绘制时才加上，不进缓存。缓存的键是运行目录加文件夹时间戳（步骤文件"常见问题"里要求的做法）。
- **不写自定义前端组件（步骤文件 D 的要求）带来的三处折中。** 进度条用 `st.columns` + `st.page_link` + 一个按钮；差异用 `st.html` 里的 `<del>` / `<ins>`；"复制"是一个弹出层里的 `st.code`（用它自带的复制图标）。因此：窄屏时不会自动退回 Inline 视图（Python 侧看不到视口宽度，`st.columns` 会自己堆叠，切到 Inline 只要点一下）；没有一键写入剪贴板。
- **时间和花费的估计只来自这台机器上的历史运行。** 同一模式下已完成的流水线论文（有 `final.md`）的 `duration_s` 与 `cost_usd` 的中位数，旁边写"based on N past runs"；一次都没有时只显示 `MODE_PARAMS` 的目标和单次运行上限，不编数字。已知的偏差：命中缓存的重跑也算在里面，会把估计拉低（本机 14 次 quick 运行给出"约 1 分钟、0.064 美元"，而今晚一次不命中缓存的 quick 运行见 DEVLOG 的实测）。没有在这一步修：要区分"缓存重放"需要读账本，属于界面之外的数据口径，记在 DEVLOG 的"以后再说"。
- **不只靠颜色。** 删掉的词是底色加删除线，新增的词是底色加下划线；状态和判定都是符号加文字；GPTZero 的数字不配"好/坏"的颜色。
- **每屏一个主操作。** 进度条上的按钮按 Start → Draft → Evaluation → History 轮换；页面自己有主操作时不显示它。
- **扫描向导多一个必填项"GPTZero's verdict"。** 现有的导入函数要求 `predicted_class`；不从三个数字推出它，因为那等于记录了一个没人从页面上读到的值。单选，没有默认值。向导打开时导出待扫文本，所以现有规则"扫描日期不早于导出"会拒绝打开向导之前做的扫描（规则没有动）。
- **想法卡片上只做显示层面的清理。** 缺口陈述末尾的一串证据编号在卡片上截掉，新颖性理由里的来源键换成"paper n"或题名；原文留在卡片的展开区。"Suggested"徽标调用流水线自己的 `pick_idea.auto_pick`，界面只写那句话。
- **原因编码一律过文案表，未知编码原样显示。** `ui/wording.py` 是唯一的映射；测试从各模块的常量和守卫源码里枚举出 34 个编码，逐个要求有句子。理由：新加的编码不该让界面报错，也不该被悄悄吞掉。
- 影响：界面之外没有任何文件改动（17 个界面文件、8 个测试文件、README）；`ui/live.py` 里写进 `pipeline.json` 的三个常量没有改名。

## D-110 步骤 09D（探针实验）阶段 A 的几处选择（2026-12-08，生效）
- **三段探针的选法。** 在看到任何检测器分数之前选定：P-A = DEV-01 `related_work-p2`（引用加数字），P-B = DEV-01 `introduction-p2`（无引用无数字的论述段），P-C = DEV-02 `methodology-p2`（写计划，带引用）。原计划 P-B 取 DEV-04 的 Introduction，但 DEV-04、DEV-03 的 Introduction 段落都不到 120 词；改取 DEV-01 的第二段，为的是三段在"要保住什么"上各不相同。
- **基座模型走网关，但不是流水线角色。** 新增 `config.PROBE_ROLES = ("base",)`、`ALL_ROLES`，默认 `ollama:llama3:text`，`config/prices.yaml` 里记价格 0；调用经 `LLMGateway.call_external` 记账和缓存。`ROLES` 不变，所以 `doctor`、能力探测、运行清单都不涉及它，已有调用的缓存键不变。代价：`schemas.Role` 多一个取值，`test_roles_match_the_configured_roles` 的断言从"等于 `ROLES`"改成"等于 `ALL_ROLES`，且前三个仍是原来的三个"（不是放宽：账本本来就应该能记下配置里的每个角色）。备选是不走网关直接调 Ollama，违反"所有模型调用走网关"，没选。
- **基座模型的采样参数。** 原始续写模式（`raw: true`，不套模板）；温度 1.0、top_p 0.95 是步骤文件定的；另外关掉 Ollama 默认的 top-k 截断和重复惩罚（`top_k: 0`、`repeat_penalty: 1.0`），因为要的是"模型本来的分布"，而 Ollama 的默认值会改变它。种子由层级、段落、尝试序号算出。实测：模型常驻时同一请求结果相同，冷启动后的第一次不同；所以每次生成前先发一个不入档的预热请求，复现靠网关的磁盘缓存和 `generation/` 里存的全部样本。
- **本地检测器跑 CPU，自己组装模型。** 模型卡的示例代码（继承 `PreTrainedModel`）在本机 transformers 5.27 上报错，改为按模型卡描述的结构组装（编码器 + 掩码均值池化 + 一个线性层），权重用 `safetensors` 严格加载。这样只可能加载 safetensors，名字或形状对不上就报错。缓存目录按 huggingface_hub 自己从环境变量解析的结果检查（必须有 `HF_HOME` / `HF_HUB_CACHE` / `HUGGINGFACE_HUB_CACHE` 之一，且在仓库外），代码里不写路径。
- **R1 不合格，本地检测器不进任何决策。** AUC 0.707 和 0.393，学术版把 12 段人类段落全判成 AI。事先写下的规则生效：B1 的待扫样本按固定种子随机抽，B3 不按本地分数选。E6 不用它重做。分数仍然逐个记录。
- **B2、B3 的"作者笔记"不直接用 R 的论断卡。** 存档的卡大多就是原句（B-021），基座模型看到原句只会照抄。另加提示词 `probe_notes`（judge 模型）把每句写成简短笔记，代码检查数字、术语、不带引用、不超过原句 60% 的词数、与原句没有连续 8 个词相同。8 而不是 6：笔记必须保留数字和限定词，它们自己就会凑出 6 个词（第一次真实调用里 "approximately 65.23% in under a year" 被算成 6 个词）；这条检查是这一步新加的，不是已有守卫。卡仍然提供每句的状态和引用标记，审计仍然对照卡。
- **框架里用人类范例做"笔记 → 正文"的示范。** 范例段落也生成笔记（它们可以带作者名，因为原文就有）。B2：笔记列表在前、段落在后；B3：一条笔记一句正文交替。步骤文件写的是"框架 + 笔记 + 已定下的句子"，没有规定版式；交替版式是我定的，理由是让模型在写第 i 句时紧挨着第 i 条笔记。
- **比守卫多一条检查：编造的引用。** 基座模型会自己写 "[12]"、"(Smith 2019)"、"et al."。守卫只管本次运行的 `[@Sxx]` 标记，所以另加 `invented_reference`，B2 的样本和 B3 的候选句都过它。只加严，不放宽。
- **B3 在过句级检查的候选里取哪一个。** 步骤文件写的是"本地分数最低的"；R1 不合格后，8 候选那次取种子顺序的第一个。按第 4 节重跑 16 候选时改为取"覆盖笔记实词最多的一个"（词面上的内容贴合度）：候选多了，总得有个不靠检测器的挑选标准，而失败的原因正是内容走样。这一处改动写在重跑的预期里，早于重跑。
- **同一段扫描文本只登记一次。** 判重用的是去掉引用标记后的文本哈希，所以两段只差引用标记的文字算同一段（检测器看到的确实是同一段）。扫描工具在总词数超过 8,000 时拒绝发送。（更正标记，2026-12-08 10:30：用户把这个上限提到了 10,000，见 D-112。）
- **没做的**：R4（开源改写小模型）整级跳过，步骤文件允许；E6 没有用本地检测器重做（它不合格）；`eval report` 没有改。

## D-111 步骤 09D：追加的 B4、R3 的做法、R5 的处理（2026-12-08，生效）
- **B4 是事后追加的一轮。** 用户看过 B3 及其重跑的结果后要求再试，限时两小时、GPTZero 不超过 1,500 词；它不在步骤文件原来的判定表里，记录本在运行之前写明了这一点。判定仍用原第 4 节，不放宽任何检查。
- **句首怎么由代码给定。** 取原句的前 3–6 个词，到第一个动词短语为止。项目里没有词性标注器，也不为此加依赖：用一张助动词表加一张不易与名词混淆的常见学术动词表找前 6 个词里的第一个动词，把紧跟着的助动词、not、动词一并带上（不超过 6 个词）；找不到动词就取 6 个词；至少给模型留 3 个词去写。15 个句首在运行前逐个列进了记录本。备选是让 judge 模型来定句首，没选：用户要求由代码给定，而且那样又多一个不可复现的环节。
- **judge 的句级检查看什么。** 新提示词 `probe_sentence_check`：候选句对照它的笔记，回答四个问题（说了笔记的意思、归属、计划还是已完成及确定性、没有多出内容），四项全真才通过。归属和"计划 / 已完成"的标准由代码从该句论断卡的 status、certainty 写成一句说明给 judge；judge 不看原句（整段最后仍由 `reauthor_audit` 对照原段和卡把关）。候选逐个采样，先过确定性的句级检查再问 judge，第一个通过就停，不排序。
- **回退按论断卡写。** B4 新增提示词 `probe_card_sentence`（writer）。B3 的回退当时是按笔记写的（`probe_sentence`），与步骤文件"按卡写"不一致，这里如实记下；B3 的记录不改。
- **R3 的模型怎么接。** 只由环境变量 `PAPERTRAIL_SAMPLER_MODEL` 指定，没有默认值，不是流水线角色；调用走网关的 `invoke`（角色 writer，显式给模型和参数：温度 1.3、不带 reasoning_effort），提示词是策略 R 的 `reauthor_write@v2`，没有改动。`config/prices.yaml` 里 `openai:gpt-4o-mini` 的价格取自官方定价页的标准价，用户当天确认。
- **R5 的文本原样登记。** 用户的改写少了三个受保护术语；没有替用户改回去（那就不是"人改"了），按守卫不过登记，另跑审计并扫描作参考。为此加了 `probe audit` 命令，给生成层级之外登记的文本跑同一个 `reauthor_audit`。
  - **更正（2026-12-08 10:20）**：这段文字不是用户改的，是 ChatGPT 聊天界面的改写输出；"R5 的文本""人改"在这一条里都不成立，见 D-112。`probe audit` 命令照旧有用。

## D-112 更正：探针 R5-PA-01 不是人改，改标为 chat_rewrite（2026-12-08 10:20，生效）
- 背景：`R5-PA-01` 在 12/08 上午按"用户亲手改写的 P-A"登记为 `human_edit`，并被写成"E0 的 U4"。用户随后更正：它是在 ChatGPT 聊天界面里用一句提示词（"把这段话改成人写的，并且降低ai率"）让模型（用户说是 GPT-6 的"高级"）改写的原样输出。原标签错在把一段模型输出记成了人写的；错因是我按步骤文件 R5 的设定贴标签，没有向用户核实来源（详见 `eval/results/LAB_NOTEBOOK.md` 的"更正：R5-PA-01 的来源"）。
- 选项：A 删掉这条探针重新登记 / B 原地改标签并留下更正记录 / C 不动记录，只在文档里说明。
- 决定：B。新增方法 `chat_rewrite`（层级 RC："聊天助手在自己的界面里按一句提示词改写，由人贴进来；手工操作、非接口调用、可能带有界面自带的系统提示"）和 `probe relabel` 命令：只改方法、层级、生成器、备注，把改前的值、原因、时间追加到记录的 `corrections`；文本、哈希、守卫、审计、分数一律不动。编号 `R5-PA-01` 保留。
- 理由：A 会让同一段文字再扫一次（违反"同一段文本绝不扫第二次"）或者丢掉已有的原始返回；C 会让汇总表继续把它算在"人改"名下。编号不改，是因为 GPTZero 的原始返回和解析结果都按它存档，改编号等于动了原始扫描结果的归档；代价是编号里的 "R5" 与它的方法不符，探针 README 里写明了（探针自己的备注里没有这一句；汇总表的备注栏标着"labels corrected"）。
- 影响：
  - "R5 人改"和 E0 的 U4 都还没有做过。D-111 里"R5 的文本原样登记"一条按本条更正。
  - 汇总表里这一行现在归在 `chat_rewrite`；之后用户再交的同类文本编号是 `RC-P?-nn`。
  - 文档里已写出的说法：记录本三处、DEVLOG 的 10:03 条目、D-111、D-110（上限那一句）、BLOCKERS B-025 是原文保留、加更正标记；失败案例那一行（F-20261208-020333-c498）和探针 README 是就地改写的，都写明了更正，失败案例行里引了改前的说法、root_cause 和 fix。Git 的提交说明改不了（不改写历史）：`fd6e39d`、`0d6ca8a`、`6e37396` 三条里把它叫作 "the user's rewrite"，以这次更正的提交说明为准。
  - `update_probe` 不再能改方法、层级、生成器、备注和更正记录（独立复核指出原来可以绕过）；这些只能经 `relabel_probe` 改。同样的标签再改一遍、空的备注都会被拒。
  - 层级 RC 和 R7 不在 `docs/build/STEP_09D_detector_probe.md` 里（那是顾问起草的文件，我没有改）；要不要给步骤文件补一段，由用户和顾问定。
  - **补记（同日稍后）**：上面两处已经变了。用户要求在步骤文件末尾补"追加层级"一节，已补（第 10 节，含 B4、RC、R7）。用户说明了界面选项是"高"和提示词的版式，`R5-PA-01` 的标签因此又改了一次（第二条 `corrections`）：生成器写成"GPT-6，思考级别 高"，备注里写了提示词的版式，也写了编号为什么保留 "R5"；所以"探针自己的备注里没有这一句"和记录本里"'高级'指哪个选项还没问清"两句都已过时。
  - 流程上的改动：以后登记任何"外面来的文字"，先问清楚并记下它是谁、用什么、怎么得到的，再定方法；不按步骤文件的设定推断。
  - 用户同时决定：先不做阶段 C，先不发给队友改段落；探针的 GPTZero 总量上限提到 10,000 词（`config.PROBE_GPTZERO_WORD_LIMIT`）；接口复现（R7）先出计划。

## D-113 探针判定里的可读性条件改为单向（2026-12-08 10:47，生效；用户决定）
- 背景：步骤 09D 第 4 节原文是"FK 年级与 v0 原段相差不超过 2"。探针 `R5-PA-01` 的 FK 是 16.59，原段 18.84，低了 2.25，按原条件不过。
- 决定（用户原话）："FK 年级不得比原段高出 2 以上；变低不算变差。"
- **这是看到 R5-PA-01 的结果之后改的。** 用户同时规定：`R5-PA-01` 已记录的判定不改，新规则只用于之后登记的探针。
- 做法：规则在登记时写进每个探针的记录（`readability_rule`，现在是 `not_harder`）；没有这个字段的旧记录（12/08 上午及之前登记的 28 个）按原来的双向条件判。`probe.readability_ok` 按记录里的规则判，汇总表的 CSV 多一列 `readability_rule`，表头的说明写了两种规则各自适用于谁。
- 没有改的：循环自己的可读性守卫（`check_revision` 的"年级变化不超过 3"）是双向的，照旧；一个比原段简单 3 个年级以上的文本仍然过不了硬守卫。单向只是第 4 节判定里的那一条。
- 影响：之后登记的聊天界面样本和 R7 样本，写得比原段更易读不再因这一条被否。新旧探针在这一条上的口径不同，报告里要分开写。

## D-114 R7（聊天界面改写的接口复现）的做法（2026-12-08 10:47，生效；计划经用户批准）
- 背景：`R5-PA-01`（ChatGPT 聊天界面、一句提示词）被 GPTZero 判为 mixed，而系统自己的各种改写都判 AI。R7 要分开三个可能的原因：模型、提示词、接口调用没有的东西（界面自带的系统提示、偶然）。不在步骤文件原计划里，步骤文件末尾补了"追加层级"一节。
- 模型（都只从命令行给，代码里不写模型名）：
  - 最接近聊天界面的：用户说界面里选的是 GPT-6 的"高"，按用户的规则用 `openai:gpt-6-sol`、推理强度 high。对应关系的出处是 OpenAI 帮助文章"GPT-6 and other models in ChatGPT"（12/08 由核对代理读取并摘引："选中 GPT-6 时，即时、中、高和极高级别由 GPT-6 Sol 提供支持"），所以接口模型只是最接近，不一定是同一个。（更正标记，2026-12-08 11:05：这里原来写的是"它同时说聊天里的版本'为日常对话调过'"，出处标错了。这句话不在那篇帮助文章里；第一个核对代理是从 openai.com 的产品页和 ChatGPT 更新说明里摘的"tuned for everyday conversation"，第二个核对代理在帮助文章里没有找到。两处我都没有亲自读，只作线索。帮助文章另有两点没有记：模型菜单如果显示的是"最新"或 GPT-6.2，用的是 GPT-6.2 Sol 的一个版本；思考额度用完时可能回退到别的模型。用户说的是"gpt6"和"高"，这两种情况都无法从记录里排除。）聊天界面的"高"与接口的 high 是否等价，官方页面没有说。
  - writer 系列里比 mini 大的：`openai:gpt-5.4`，不发推理强度（该模型的默认是 none）。
  - 现在的 writer：`openai:gpt-5.4-mini`，推理强度 low（与流水线的 writer 设置相同）。
  - 价格：`gpt-6-sol` 2 / 0.20 / 10、`gpt-5.4` 2.5 / 0.25 / 15（美元每百万 token，官方定价页标准档，两个代理分别从定价页和模型文档页读到一致的数，用户确认后写进 `config/prices.yaml`）。
- 提示词：`user` 是用户给出的原样（提示词文件 `probe_rewrite_user`：段落在前，另起一行"把这段话改成人写的，并且降低ai率"；不加系统消息、不加任何别的话）；`generic` 是策略 G 的通用改写提示词 `revise_generic@v1`，不改动。
- 第一步：2 种提示词 × 3 个模型 × 3 段，各一个样本。回复原样取用，只压缩空白；回复分成几块时取词数最多的一块并记下来（这条规则在运行之前定）。每个样本都登记、过守卫和编造引用检查、过审计、扫描，不管过不过，因为第一步比的是检测器分数。
- 第二步：对第一步里三段平均 ai 最低的组合（并列时取判为非 ai 的段数多的，再并列取先登记的），加两行"以下术语原样保留：…""以下引用标记原样保留：…"再跑三段（`probe_rewrite_user_keep`；若最低的是通用提示词则用 `probe_rewrite_generic_keep`）。后一行是用户在批准时加的要求。
- 用户定的顺序：先扫四个聊天界面样本；若四个全是 1.000，接口上只跑"原句 × gpt-6-sol × 三段"共 3 个然后停；否则跑 18 个。
- 花费控制：每次调用按推理强度设输出上限（`config.PROBE_R7_MAX_TOKENS`）；命令在每次调用前把"已花的 + 这次的最坏情况"与预算比较，超了就不发（默认 0.45 美元，用户给这一步的上限是 0.50）。回复撞到输出上限记为失败样本，不重试。（更正标记，2026-12-08 11:05："默认 0.45、按单条命令计"已被下面"复核后的修订"取代。）
- 判定：原第 4 节加 D-113 的单向可读性条件。
- **复核后的修订（2026-12-08 11:05，在任何 R7 调用之前）。** 四个只读的检查代理在花钱之前审了 R7 的代码、请求路径、记录和用量。请求路径没有问题（本机的 langchain-openai 1.6.0 不按模型名改参数，`gpt-6-sol`、`reasoning_effort=high`、`max_completion_tokens` 都原样发出；官方模型页列出 Chat Completions 和这些推理强度）。按它们指出的问题改了这些：
  - **预算按整步算，不按单条命令。** 原来每条命令从 0 开始数，两条命令（第一步、第二步）加起来最坏能超过 0.50。现在命令从账本读这一步已经花了多少（节点 `probe/R7` 和 `probe/audit`，后者含聊天样本的审计），每个样本之前把"改写调用的最坏情况 + 两次审计调用的最坏情况"加上去，会超过 `config.PROBE_R7_STEP_BUDGET_USD`（0.50）就不发。
  - **我给用户的最坏情况算低了。** 计划里写的是 18 个样本最坏 0.36、第二步 0.08、合计 0.47。按代码里的输出上限和真实提示词重算：18 次改写调用最坏 0.441（`gpt-6-sol` 每次 0.041、`gpt-5.4` 0.023、`gpt-5.4-mini` 0.009），第二步最坏 0.123，25 次审计通常 0.03；全部最坏约 0.59，超过 0.50。现在的做法是由上一条的检查在 0.50 之前停下；停的时候是整个组合整个组合地停（循环顺序改成了"提示词 → 模型 → 段落"，先跑"原句 × 最接近的模型"）。
  - **断点续跑。** 每个样本一做完就写 `generation/R7/` 的记录（失败的也写）；已经登记过探针的格子不再发，失败过的格子不带 `--retry-failed` 也不再发。
  - **异常回复记为失败样本，命令继续**：撞到输出上限、空回复、拒答、接口报错、引用标记写法不合规以致生成不了扫描文本（原来最后这种会让命令崩溃，而且因为回复已缓存，重跑会在同一处再崩）。
  - **从回复里取段落的规则改细了（仍然在第一次调用之前定下）**：丢掉代码围栏行和不含拉丁字母的行（中文的引导语或说明）；首行不超过 15 个词且以冒号结尾的当作引导语丢掉；去掉引用块标记和首尾成对的引号；有空行隔开的几块时取词数最多的一块。做过的每一处都记在样本的 `flags` 和探针备注里，原始回复照存；取出的文本里仍有中文、或不到原段一半长，也打标记。打了标记的样本由我先读一遍再扫描。原来的规则只按空行分块，中文引导语会被当成正文去扫。
  - **第二步的"保留引用标记"一行写出每个标记出现几次**（P-A 的 `[@S08]` 出现两次，守卫是按次数数的）。
  - **判定按组合报。** 汇总表里 `api_rewrite` 一行把不同提示词和模型的样本混在一起，不是第 4 节的判定；`probe best` 按"提示词 × 模型"和步骤列出哪些段动了。
  - **顺序规则由命令执行**：没有 4 个已扫描的聊天样本（编号 `RC-`）时 R7 拒绝运行；四个的 ai 都不低于 0.9995（三位小数显示为 1.000）时，只接受"`user` × 一个模型、不带 `--keep`"。这个 0.9995 是我在看到任何聊天样本的分数之前定的。
  - `readability_rule`、`fk_grade`、`source_fk_grade` 列为固定字段，旧探针不会被悄悄改按新规则判。
- **没有改、但要说清楚的**：
  - 三个模型的推理强度不同（high / 不发 / low）。`gpt-5.4` 不发推理强度，官方模型页写它的默认是 none，也就是不推理。这样"模型"和"推理强度"在比较里是混在一起的：`gpt-6-sol` 和别的不同，可能是模型，也可能是推理强度。这是计划里批准的设置，没有改；结论只能写"模型和/或推理强度"。
  - `gpt-6-sol` 高强度的输出上限是 4,000（含推理 token），够不够不知道，账本里没有这个模型的任何调用。撞到上限的调用照样收费（最坏 0.041 美元）且没有样本。做法：先只跑一个格子（P-A × `user` × `gpt-6-sol`），看它用了多少推理 token，再跑其余的；这个格子成功的话之后不会重发。如果它撞了上限：停下问用户，不自己提高上限。
  - 接口调用超时会被网关重试最多 3 次，失败的那几次账本记 0；如果 OpenAI 对被放弃的请求也收费，账本会少记。跑完后对一下 OpenAI 后台的用量。
  - `gpt-6-sol` 的模型页还列了一项"缓存写入"价格（每百万 2.50），价格表和网关的成本公式里没有；R7 的提示词只有约 250 个 token，远低于缓存的最小长度，不适用。

## D-115 用户改计划：不做四个聊天样本，R7 缩成 R7-lite，这是最后一次尝试（2026-12-08 11:30，生效；用户决定）
- **用户的决定**：不做四个聊天界面样本，去掉 R7 命令里"四个样本扫完才能跑"的限制；不跑 18 格的表。之后项目交给组员。D-114 里的顺序规则、18 格和"第二步加保留行"因此都不执行；为它们写的代码留着（命令行还能跑任意组合），那条限制和它的两条测试删掉了。（更正，2026-12-08 11:59：删掉的测试是一条；另一条去掉了聊天样本的准备，其余断言保留并改了名，见 DEVLOG "步骤 09D 收尾"。）
- **第一步 R7-lite**：`gpt-6-sol` 高推理强度；提示词是用户的原句加一行"要求：以下术语、数字、引用标记原样保留（引用标记按出现次数保留），只输出改写后的段落。术语：…。数字：…。引用标记：…。"（提示词文件 `probe_rewrite_user_lite`；这一行的措辞是我按用户的要求写的，三项的清单由代码从段落里取）。P-A、P-B、P-C 各 1 个样本，过硬守卫、编造引用检查、审计，扫描。
- **成的标准（用户定）**：至少两段 ai ≤ 0.50 或类别不是 ai，且守卫和审计全过，可读性按 D-113。不成：停，报告，默认策略按定版规则仍是 O，不再追加任何层级。
- **第二步（只有第一步成了才做）**：新策略 S（逐段用同一模型和提示词改写，每段 1 个候选、守卫不过可重试 1 次，过硬守卫和现有的修改审计才接受，按段接受后成版，第 2 轮只重试被拒的段落），在 DEV-01、DEV-04 上各跑一次并扫全文和六节。预算：每篇 1.50 美元、整步 5 美元、GPTZero 15,000 词，超了停下问用户。两篇终稿全文 ai ≤ 0.50 且守卫全过才把 S 写进定版建议作为候选；不改默认值，不打标签。
- 花费控制照旧：第一步仍受整步 0.50 美元（按账本）的限制，3 次调用最坏约 0.13 美元。
- 收尾（两种结果都做）：`probe.md`、记录本、DEVLOG、评估报告素材的"探针实验"一节、`docs/TEAM_HANDOVER.md`。

## D-116 密钥扫描脚本读取 `.env` 的值（2026-12-08 13:10，生效；用户明确要求）
- **背景**：CLAUDE.md 红线 1 规定不读取、不打印、不提交 `.env`，确认密钥是否存在只能用 `papertrail doctor`。用户这次明确要求写 `scripts/check_secrets.py`："在内存里读取 .env 里各个密钥的值……绝不打印密钥本身或它的任何片段"。只搜通用形态的话，查不到没有固定形态的 GPTZero 和 Semantic Scholar 密钥。
- **决定**：这是用户授权的一处例外，只限这个脚本。值在脚本进程的内存里比较，不写盘、不放进命令行参数、不打印，名字也只打印 `.env.example` 里有的（写错的行可能把值混进"名字"）。构建代理本身仍然不读 `.env`、不看这些值；判断命中时只看遮住密钥形态串之后的上下文。
- **影响**：只有手上有 `.env` 的人能搜真实的值，其他人跑这个脚本只能查通用形态。红线 1 对其他代码和对代理本身不变。

## D-117 风格规则集 v2 成为默认，开发集结果用 v2 重做（2026-12-10，生效；用户决定）
- **背景**：v1 规则在 4 个开发 v0 上只标出 5.5%–16.0% 的句子，修改循环改得很少。分支 `exp/lint-v2` 上按 Wikipedia "Signs of AI writing"（2026 年 10 月版）加了 9 条规则，另加 4 条补充规则（不是 Wikipedia 的），`triad_weak` 权重设为 0；实验结果见 `eval/results/lint_v2/summary.md`。实验里有 4 处修改把 "rather than" 换成 v2 不标的 "instead of"，句式没变、分数下降。用户决定：v2 成为系统默认，开发集 4 个题目的结果全部用 v2 重做并覆盖原结果；只收紧检查，不放宽任何守卫、审计或接受规则。
- **选项**：(a) v2 作为可选开关，默认仍是 v1；(b) v2 成为默认，v1 保留可选；(c) 删掉 v1。
- **决定**：(b)。`negative_parallelism` 加上 "instead of"（对 Wikipedia 字面清单的补充，报告里注明）。流水线、CLI、评估报告和界面评分默认用 v2；`--lint-rules v1` 仍可用，v1 的规则和输出不变。参考实现的 golden 测试和步骤 08 的配置测试显式指定 v1。解析后的配置总是写明 `rule_set`，再解析一次不会变；链的输入哈希里，v1 配置不带这个键（`hash_form`），所以 v2 之前存档的 v1 链哈希不变。
- **理由**：v2 标出的模式更多、更接近公开的"AI 写作迹象"清单，修改循环有更多可改之处；保留 v1 是为了能复现和对照 v1 的旧结果（快照在 `eval/results/dev_lint_v1/`、`eval/results/plateau_lint_v1/`）。
- **影响**：v1 和 v2 的 D 不能互相比较，报告写明所用规则集。用默认设置重跑旧链名会因输入不同被拒绝（不覆盖），新结果用新链名（G-v2、O-v2、H-v2、R-v2；平台期 G5-v2、O5-v2、R5-v2）。链的输入哈希只包含规则集名和权重，不包含规则代码本身：规则代码以后再改，要换新链名。规则集 v2 不改变守卫、审计或接受规则；上一轮读出的被审计放过的删改问题（`eval/failures.jsonl` 里 13 条）这次没有加新守卫（用户决定只做 "instead of" 一条）。
