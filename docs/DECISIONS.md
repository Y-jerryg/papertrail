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
