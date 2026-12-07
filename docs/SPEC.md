# PaperTrail 技术规范（SPEC v1.1，2026-12-03 晚，MVP 版）

> 这是"做成什么样"的唯一权威。`docs/build/STEP_xx` 讲"按什么顺序做"，`CLAUDE.md` 讲"干活的规矩"。
> 三者冲突时：课程原文（`docs/COURSE_FACTS.md`）> 本文件 > 步骤文件。要改本文件，先在 `docs/DECISIONS.md` 记一条。
> 用词：**必须** = 不满足就不算完成；**应该** = 默认要做，不做要在 DECISIONS 里说明；**可以** = 可选。

## 0. 这份规范里哪些是事实、哪些是设计

| 类型 | 例子 | 怎么对待 |
|---|---|---|
| 已核实事实 | 课程要求、模型价格、arXiv 接口参数（见 COURSE_FACTS、本文件 §7 的"来源"列） | 直接用 |
| 设计决定 | 架构、数据契约、循环规则、阈值初值 | 可以改，但要记 DECISIONS |
| 待构建时验证 | LangChain/LangGraph 具体 API、GPTZero 返回字段、S2 的 `tldr` 字段、模型是否支持 `temperature` | **不要相信本文件的写法，以本机安装的版本和真实返回为准**；课程代码 `Session2_Tutorial` 是这些库的用法参考 |

## 1. 产品定义

- **用户**：要写机器学习/数据科学方向论文初稿的研究生。
- **输入**：一份 brief（研究领域；可选的已有想法、目标会议/期刊、年份下限、约束）。
- **输出**：一份 1,500–2,200 词的英文论文初稿（Markdown），含 Abstract、Introduction、Related Work、Methodology、Experiments、Conclusion 六节；引用全部来自真实检索到的论文；附修改前后各版本、每轮打分、证据链、成本记录。
- **两个半场**（对应 Track 5）：
  - 上半场——想法必须真实：检索真实文献 → 抽取可核对的证据 → 生成并查新想法 → 写出有依据的初稿 v0。
  - 下半场——读起来不像 LLM：写 → 打分 → 改的循环，分数逐轮改善，且不能靠把文字改差来降分。
- **明确不做**：不跑论文里的实验（Experiments 一节写成"计划做的实验"，不出现自己方法的结果数字）；不自动化操作 gptzero.me 网页；不保证"GPTZero 判为人类"。
- **AI 使用说明**：导出稿末尾的 AI 使用说明是配置项 `PAPERTRAIL_AI_STATEMENT`，MVP 阶段默认关闭（D-015）。

## 2. 架构总览

```
brief ─► intake ─► scout ─► read ─► ideate ─► pick_idea ─► plan ─► draft ─► verify ─► [v0]
                    (agent)                     (人来选)                              │
                                                                                      ▼
                         finalize ◄── style_loop:  score ─► select ─► revise ─► guard ─► accept?
                            │                         ▲                                    │
                            ▼                         └────────────── 下一轮 ◄──────────────┘
                 final.md + report.json
```

- **固定流程用 LangGraph `StateGraph`**（课程笔记原则："必须发生的事用图的边"）。节点是普通函数 `(state) -> dict`，单元测试直接调函数，不经过图。
- **上半场的 `scout` 是工具调用型 agent**（LangChain `create_agent`）：查什么词、查几次、何时停，事先定不死，适合让模型决定。它有步数上限、工具调用预算和确定性的兜底（脚本式检索）。
- **下半场保留两条流程，运行时用 `--strategy` 二选一**：策略 O 是图里的固定循环（打分 → 定向修改 → 守卫 → 审计）；策略 H 是另一个工具调用型 agent（humanizer 重写 agent），可以从本次运行的证据里取有出处的细节。两者产出同样格式的版本和报告，之后都进入 `finalize`。
- **人在环**：`pick_idea` 节点用 `interrupt()` 暂停，等人选想法；`--auto` 时按规则自动选。`interrupt()` 所在节点在恢复时会从头重跑，所以**生成想法（花钱）和等人选择必须是两个节点**。
- **两套"记忆"分工**：LangGraph checkpointer（`InMemorySaver`）只负责一次会话内的暂停/恢复；`runs/<run_id>/` 下的人类可读存档负责审计、回放、跨进程续跑、评估取数。
- **应急**：如果 LangGraph 接线在步骤 11 卡住超过约 45 分钟，写一个顺序执行节点的 30 行 runner 顶上，并在 DECISIONS 记录。平时只维护图这一条路径。

## 3. 目录结构（目标形态，可在不改变职责的前提下合并小文件）

```
papertrail/
├─ CLAUDE.md  README.md  pyproject.toml  uv.lock  .python-version  .env.example  .gitignore
├─ app.py                      # Streamlit 入口：uv run streamlit run app.py
├─ src/papertrail/
│  ├─ config.py                # 所有常量：模型名、价格、上限、路径（模型名只出现在这里）
│  ├─ schemas.py               # 数据契约（§4）
│  ├─ text.py                  # 由 reference/text_utils.py 移植
│  ├─ store.py                 # 运行存档读写（§5）
│  ├─ llm.py                   # LLM 网关：结构化调用、缓存、账本、预算、重试、Fake（§6）
│  ├─ tools/                   # literature.py（论文记录、候选库、去重、HTTP 层）scholar.py arxiv.py paper_tools.py（LangChain 文献工具与 search 命令）citations.py style_lint.py quality.py detector.py ask_user.py
│  ├─ agents/scout.py          # agent 版 + 脚本版 scout
│  ├─ nodes/                   # intake scout read ideate pick_idea plan draft verify style_loop finalize
│  ├─ graph.py                 # StateGraph 接线
│  ├─ prompts/                 # 每个提示词一个 .md 文件，文件头含 id 与 version
│  ├─ export.py                # Markdown 导出、参考文献表
│  ├─ evalkit/                 # 基线、对照臂、指标、人类研究、报告
│  ├─ ui/                      # Streamlit 页面与组件
│  └─ cli.py                   # 命令行入口（§11）
├─ tests/                      # 默认不联网、不需要任何密钥
├─ eval/                       # 评估数据与结果：tasks/ human_refs/ calibration/ study/ results/ gptzero/ failures.jsonl
├─ examples/runs/              # 提交进仓库的示例运行（供无密钥回放）
├─ runs/ cache/ ledger/        # 运行产物，全部 .gitignore
└─ docs/
```

## 4. 数据契约（`schemas.py`，Pydantic v2）

通用规则（**必须**）：

1. 未知就是 `None`，不许用 `0`、`""`、`"N/A"` 冒充。可选文本字段里的 `""`、纯空白、`"N/A"`、`"none"`、`"null"` 由校验器统一变成 `None`；必填文本字段遇到它们直接报错（D-023）。
2. ID、哈希、时间戳、成本一律由代码生成；**给 LLM 的输出 schema 是另一套更小的模型**（不含这些字段，见下文"面向 LLM 的输出模型"），由代码转换成下面的存档模型。
3. 时间用带时区的 UTC；JSON 写盘 `ensure_ascii=False`、`encoding="utf-8"`。
4. 版本对象不可变：修改产生新版本，旧版本永不覆盖。

```python
SectionName = Literal["abstract","introduction","related_work","methodology","experiments","conclusion"]

class Brief:            task_id: str|None; area: str; given_idea: str|None; target_venue: str|None
                        year_from: int|None = 2018; constraints: list[str] = []; user_results: str|None; notes: str|None
class Source:           key: str                      # "S01" 起，代码按入选顺序编号
                        source_db: Literal["semantic_scholar","arxiv","upload"]; external_id: str
                        doi: str|None; arxiv_id: str|None; title: str; authors: list[str]; year: int|None; venue: str|None
                        url: str; pdf_url: str|None; abstract: str|None; tldr: str|None; citation_count: int|None
                        read_level: Literal["metadata","abstract","fulltext"]; access_mode: Literal["live","cache","upload"]
                        retrieved_at: datetime; selected_reason: str|None
class Evidence:         id: str                       # "E03-2" = S03 的第 2 条
                        source_key: str; kind: Literal["finding","method","dataset","limitation","definition","background"]
                        quote: str                    # 必须是我们手里原文的逐字子串
                        paraphrase: str; location: Literal["abstract","tldr","fulltext"]; verbatim_ok: bool  # 由代码判定
class NoveltyCheck:     queries: list[str]; closest_prior: list[str]   # Source.key
                        status: Literal["no_close_match_found","related_work_exists","likely_already_done"]; rationale: str
                        score: int|None               # 1–5，judge 给的"可辩护程度"，pick_idea --auto 用（D-023）
class Idea:             id: str                       # "I1" 起，代码编号
                        title: str; one_line: str; gap: str
                        gap_evidence_ids: list[str]   # 非空，且只能引用存在、verbatim_ok 的证据（D-023）
                        method_sketch: str; planned_evaluation: str; risks: list[str]
                        novelty: NoveltyCheck|None; origin: Literal["generated","user_given","user_refined"]
class IdeaChoice:       idea: Idea                    # idea.json，pick_idea 写（D-051）；idea.novelty 必须已有
                        chosen_by: Literal["auto","user"]; method: Literal["auto_rule","choice_option","terminal","interrupt"]
                        reason: str; novelty_claim_forbidden: bool   # 仅当查新结论为 likely_already_done 时为真
                        warnings: list[str]; candidates_sha256: str  # 做选择时 ideas.json 的哈希
                        chosen_at: datetime
class Claim:            id: str                       # "<节名>-c<n>"，如 "related_work-c3"
                        section: SectionName; text: str
                        kind: Literal["literature_fact","proposal","hypothesis","planned_experiment",
                                      "observed_external_result","observed_system_result"]
                        evidence_ids: list[str] = []
                        support_status: Literal["supported","partial","unsupported","contradicted","unverified","not_applicable"]
class SectionPlan:      goal: str; claims: list[Claim]; word_budget: tuple[int,int]
class PaperPlan:        title: str; terminology: dict[str,str]; protected_terms: list[str]; sections: dict[SectionName, SectionPlan]
class Block:            id: str; text: str            # 一个段落，id 如 "introduction-p2"
class Section:          name: SectionName; blocks: list[Block]
class BlockDecision:    target: str                   # block id 或 "section:<name>"
                        accepted: bool; reasons: list[str]; guard: dict|None; style_before: float; style_after: float|None
class DraftVersion:     version_id: str               # 单个路径分量（字母、数字、_ . -），不含斜杠
                        parent_id: str|None; round: int
                        strategy: Literal["draft","repair","G","H","O","S3","S4","human_edit"]
                        sections: list[Section]
                        text_sha256: str              # = 各节规范 Markdown（"## 标题" + 段落）的哈希，读回时核对（D-023）
                        accepted: bool; block_decisions: list[BlockDecision]; created_at: datetime
class ScoreRecord:      unit_id: str                  # "<run_id>/<version_id>/<scope>"，scope = "full" 或节名
                        detector: Literal["gptzero","style_lint","llm_judge","mock"]; text_sha256: str; words: int
                        values: dict; source_mode: Literal["api","manual","mock"]
                        raw_path: str|None; screenshot_path: str|None; detector_version: str|None; scanned_at: datetime
class AuditRecord:      auditor: Literal["support","revision"]; target: str
                        verdict: str                  # support: supported|partial|unsupported|contradicted；revision: pass|fail
                        issues: list[str]
                        reason: str|None              # 支持度审计的一句理由（D-023）
                        checks: dict[str,bool]        # 修改审计的逐项判断，全部为真才是 pass（D-023）
                        model: str; prompt_id: str
class StyleScore:       version_id; text_sha256; words; weighted_total; density   # 步骤 09 补充（D-061、D-062）：一个版本的
                        by_category: dict; by_section: dict[SectionName, SectionStyle]   # 风格分数，density 未四舍五入
class RevisionRound:    round; parent_id; outcome: Literal["accepted","plateau","no_accepted_changes","no_work_items"]
                        score_before; score_after|None; work_items; candidates; accepted; rejected; rejection_reasons
                        decisions: list[BlockDecision]; version_id|None; version_accepted|None; 成本、调用数、耗时
class LoopReport:       chains/<chain>/loop_report.json：run_id; chain; strategy; status; input_hash; max_rounds; min_gain
                        target_density; settings; start; rounds: list[RevisionRound]; stop_reason; final_version_id; final
class CallRecord:       ts; run_id: str|None          # 运行之外的调用（如 doctor --probe-llm）为 None
                        node; role: Literal["writer","agent","judge"]; model
                        prompt_id                     # "<id>@<版本>"，如 "evidence_extract@v1"（D-030）
                        cache_key: str|None           # 请求的 SHA-256，即磁盘缓存键；账本只存 id 和哈希，不存提示词正文（D-030）
                        input_tokens: int|None; cached_input_tokens: int|None; output_tokens: int|None   # 读不到就是 None
                        reasoning_tokens: int|None; cost_usd: float; latency_s: float; cache_hit: bool; status: str; error: str|None
class Event:            ts; run_id; node; type: Literal["start","progress","end","error","interrupt"]; message: str; data: dict
class StageRecord:      status: Literal["running","done","failed"]; input_hash: str|None
                        outputs: dict[str,str]        # 该阶段写的文件（相对运行目录）→ 文件字节的 SHA-256
                        started_at: datetime|None; finished_at: datetime|None; error: str|None
class RunManifest:      run_id; created_at; brief; mode: Literal["quick","full"]; git_commit: str|None
                        package_versions: dict[str,str|None]   # 含 python 版本；未安装为 None
                        config_snapshot: dict         # 只含非机密配置：应用版本、预算上限、所选模型的价格
                        models: dict[角色,"提供方:模型名"]
                        status: Literal["created","running","interrupted","failed","completed"]
                        stage_status: dict[str,StageRecord]    # 原为 dict[str,str]（D-023）
                        cost_usd: float; duration_s: float|None
class TaskCategory:     brief_type: Literal["area_only","idea_given"]; domain: Literal["bitcoin","other"]
class TaskMeta:         task_id: str; split: Literal["dev","heldout"]; category: TaskCategory
                        author: str|None; written_on: date|None
```

任务文件（`eval/tasks/**/*.yaml`）是 `Brief` 的超集，另有 `task_id`、`split`（`dev` 或 `heldout`）、`category{brief_type, domain}`、可选的 `author` 与 `written_on`；加载器 `load_task` 把它拆成 `Brief` 和 `TaskMeta`。未知键报错；文件名必须等于 `task_id`；放在 `dev/` 或 `heldout/` 目录里的文件必须声明同名的 `split`；`brief_type: idea_given` 与非空的 `given_idea` 成对出现。

面向 LLM 的输出模型（Draft，`schemas.py`）。不含 ID、哈希、时间戳、成本；全部字段必填（可能没有值的用 `X|None` 且不设默认值）；不用默认值、自由形式的 dict、tuple 以及长度、正则、数值范围这类 JSON schema 关键字（范围检查写成 validator，不出现在 schema 里），以适配 OpenAI 严格结构化输出。测试逐个检查它们的 JSON schema。

| Draft 模型 | 对应提示词（`docs/PROMPTS_V1.md`） | 转成存档模型 |
|---|---|---|
| `ScoutQueriesDraft`（`SearchQueryDraft`） | 2 `scout_queries` | 节点直接使用 |
| `PaperSelectionDraft`（`PaperChoiceDraft`，每篇另有 `kind`：method/survey/evaluation/dataset/other，D-045） | 3 `scout_rank`；也是 scout agent 的 `select_papers` 工具参数 | 步骤 05 按候选库映射成 `Source` |
| `EvidenceExtractionDraft`（`EvidenceDraft`） | 4 `evidence_extract` | `evidence_from_draft`：编号，并由代码判定 `verbatim_ok` |
| `IdeationDraft`（`IdeaDraft`） | 5 `ideate`、6 `idea_refine` | `ideas_from_draft`；ideate 节点逐个转换，引用了不存在或未核对证据的想法重问一次后丢弃（D-053） |
| `NoveltyQueriesDraft` | 7 `novelty_queries` | 节点直接使用 |
| `NoveltyJudgeDraft` | 7 `novelty_judge` | `novelty_from_draft`（`closest_prior` 只能是给 judge 看过的来源） |
| `PlanDraft`（`sections` 是 `PlanSectionsDraft`：每个正文节一个必填字段 `sec1_introduction` … `sec5_conclusion`，值为 `SectionPlanDraft`；`ClaimDraft`、`TermDraft`；D-097） | 8 `plan` | `plan_from_draft`（字段映射回五个节名） |
| `SupportAuditDraft`（`SupportVerdictDraft`） | 11 `support_audit` | `support_audit_records`（编号先规范化，D-058） |
| `RepairDraft`（`RepairItemDraft`：每个问题句 `rewrite` 带新句子或 `delete`） | 12 `repair`（D-056） | verify 节点逐句拼回原文，其余句子不动 |
| `RevisionAuditDraft`（`RevisionVerdictDraft`） | 16 `revision_audit` | `revision_audit_records` |
| 纯文本输出 | 9、10、13–15 | `section_from_text` 切段落块；`new_draft_version` 由代码填哈希与时间 |

校验规则（**必须**写成 Pydantic validator 并有测试）：

- `Claim.kind in {"literature_fact","observed_external_result"}` ⇒ `evidence_ids` 非空。
- `Claim.kind == "observed_system_result"` 只有在 `Brief.user_results` 非空时才允许出现；否则任何"我们的方法取得了某结果"都是伪造。
- `Evidence.verbatim_ok == False` 的证据不得被任何 Claim 引用。
- `ScoreRecord.detector == "mock"` 的记录不得进入任何报告或图表。
- 正文里的引用标记格式固定为 `[@S01]` 或 `[@S01; @S04]`，放在句末标点之前。

跨对象规则的实现方式（D-024）：只涉及单个对象的规则写在该模型的 validator 里；需要别的对象（本次运行的 brief、证据集）的规则读取 `ContractContext`。从原始数据校验时传 `Model.model_validate(data, context=contract_context(brief=..., evidence=...))`，嵌套的模型同样生效；对代码里直接构造的对象调用 `check_claims` / `check_plan` / `check_ideas`；任何报告或图表取分数之前必须经过 `reportable_scores`，遇到 mock 记录就抛错。`observed_system_result` 规则默认拒绝：上下文里没有带 `user_results` 的 brief，就一律不通过。同一套检查也用于 `Idea.gap_evidence_ids`（引用的证据必须存在且 `verbatim_ok`）。

另外的形状规则（D-023）：`Source.read_level="abstract"` 时必须有摘要；`source_db="upload"` 与 `access_mode="upload"` 成对出现；证据编号与来源键一致（`E03-*` 属于 `S03`）；`Block` 是单个段落（不含空行和标题行）；`DraftVersion.text_sha256` 必须等于各节规范 Markdown 的哈希；`ScoreRecord.detector="mock"` 与 `source_mode="mock"` 成对出现；时间必须带时区，存为 UTC。

## 5. 运行存档 `runs/<run_id>/`

`run_id = YYYYMMDD-HHMMSS-<slug>-<4位hex>`。每个节点结束时原子写入（先写临时文件再替换）自己的产物，并在 `manifest.stage_status` 标记完成；节点开始时若发现自己的产物已存在且输入哈希一致，直接复用（这就是跨进程续跑）。

实现（`store.py`，D-026）：`run_id` 里的时间是 UTC；`manifest.stage_status[阶段]` 是 `StageRecord`，记录状态、输入哈希和每个输出文件的 SHA-256，"可复用"= 状态为 `done`、输入哈希相同、输出文件都在且内容未变；任何 `versions/` 目录（包括修改链子目录如 `chains/O/versions/`）下的文件只写一次，再写报错；Windows 上替换被占用的文件时短暂重试 3 次，仍失败就报错，不退回非原子写。

```
manifest.json  events.jsonl  calls.jsonl  brief.json
search_log.json  sources.json  evidence.json  ideas.json  idea.json  plan.json
candidates.json  scout_agent_messages.json  evidence_report.json      # 步骤 05 补充（D-047、D-048）
ideation_report.json  novelty.json  novelty_sources.json  novelty_evidence.json  novelty_evidence_report.json   # 步骤 06 补充（D-050、D-053）
                                              # 之后的阶段经 nodes/run_data.py 读来源与证据的并集，不只读 sources.json/evidence.json
plan_report.json  draft.json  draft.md  draft_report.json  verify_report.json   # 步骤 07 补充（D-054、D-059、D-060）：
                                              # draft.json 是核查前的初稿（version_id "draft"，不在 versions/ 里，v0 冻结前可重写）
debug/                                        # 开发期间作废的尝试，人工移入并附 README（D-057），代码不读不写
versions/v0.json v0.md                        # v0 由 verify 写，parent_id 为 None，strategy 为 draft（核查没改动）
                                              # 或 repair（D-054）；读 v0 用 run_data.read_v0
audit/support_v0.json
chains/<chain>/                               # 步骤 09 起（D-061）：每条修改链一个目录；chain 默认是策略字母 O、G（09B 起 H），
                                              # 阶段名与账本节点名为 style_loop/<chain>
    versions/<chain>-v1.json .md ...          # 第 k 轮的版本，只写一次；平台期的版本也保留，accepted=false
    audit/revision_r1.json ...                # 每轮一次的修改审计
    rejected/r1-<目标>.json ...               # 每个被拒候选：原文、候选、原因；另各记一行 eval/failures.jsonl（D-064）
    scores/style_v0.json  style_<chain>-v1.json ...
    loop_report.json                          # schemas.LoopReport：strategy、rounds、stop_reason、final_version_id
                                              # （最后一个被接受的版本，没有则为 v0）等；读最终版用 style_loop.chain_final_version
    agent_traces/<节>.jsonl                   # 仅策略 H（步骤 09B，D-072）：每个模型回合与每次工具调用一行（工具、参数摘要、
                                              # 结果、分数），各轮都在同一文件里，带 round 字段
    agent_messages/r1-<节>.json ...           # 仅策略 H：每节每轮的 agent 对话（不含系统提示词）
    new_sentences/r1.json ...                 # 仅策略 H：每轮被接受的节里新增与改写的带引用句子（来源、审计结论、kind）
    system_prompt.md                          # 仅策略 H：渲染后的系统提示词（包装说明 + 上游 SKILL.md 原文）
scores/gptzero/<unit>.json  scores/gptzero/raw/<unit>.json
scans/plan.json  scans/units/<unit_id>.txt
final.md  final_numbered.md  references.json  report.json   # 步骤 11 的 finalize（D-082）：final.md 保留 [@S01] 标记，
                                              # final_numbered.md 按首次出现编号 [1]；report.json 含 final_version_id、chain、
                                              # strategy、stop_reason、逐节点耗时与成本、合计、模式目标与实测
pipeline.json                                 # 步骤 11（D-079）：图层的记账文件（不是阶段产物）：运行设置与每次 run/resume 的 attempt
```

## 6. LLM 网关（`llm.py`）

所有模型调用**必须**经过网关，节点里不许直接 new 模型对象。

| 角色 | 默认模型 | 用途 |
|---|---|---|
| `writer` | `openai:gpt-5.4-mini` | 写想法、提纲、章节、策略 O 与 G 的修改 |
| `agent` | `openai:gpt-5.4-mini` | scout agent、策略 H 的重写 agent |
| `judge` | `openai:gpt-5.4-nano` | 证据抽取、查新判断、支持度审计、修改审计 |

**模型由使用者选择（D-017）。** 三个角色各读一个环境变量：`PAPERTRAIL_WRITER_MODEL`、`PAPERTRAIL_AGENT_MODEL`、`PAPERTRAIL_JUDGE_MODEL`，值的格式是 `提供方:模型名`，上表是缺省值。实现上用 LangChain 的 `init_chat_model` 创建模型对象（以安装版本的文档为准），并为所选提供方 `uv add` 对应的集成包。价格放在 `config/prices.yaml`：每个模型三项（输入、缓存输入、输出，美元每百万 token）加核对日期。所选模型没有价格条目时，`doctor` 报 FAIL 并说明怎么补，因为没有价格就无法执行预算上限。

- 接口：`call_structured(role, prompt_id, variables, schema, *, cache=True, nonce=None) -> (parsed, CallRecord)`；`call_text(...)` 同理。另有关键字 `node=`（账本里记到哪个节点）和 `max_output_tokens=`（覆盖该角色的输出上限）；`call_structured` 与 `call_text`（步骤 07 起，D-059）还有 `followup=`：在提示词之后追加 (assistant, 上一次回复)、(user, 问题说明) 消息，供节点用自己的检查结果重问一次，只在提供时进入缓存键（D-053）。网关实例用 `LLMGateway(store=<RunStore>, node=...)` 绑定运行和节点，`bind(node=...)` 换节点。用 `init_chat_model` 建的 `ChatOpenAI` 的 `with_structured_output(<严格 JSON schema>, method="json_schema", include_raw=True)`，从原始消息的 `usage_metadata` 取用量。传给它的是由 Pydantic 类生成的严格 JSON schema，不是类本身；JSON 解析和 Pydantic 校验由网关自己做，这样校验失败的那次调用也能记上用量（D-027）。
- **能力探测**（`doctor --probe-llm`，花费应小于 $0.01）：两个模型是否可用、是否接受 `temperature`、是否接受 `reasoning` 参数、用量里是否有缓存命中数和推理 token 数。结果写 `capabilities.json`（不进 Git），网关据此组参数；文件不存在时用保守默认（不传 `temperature`，不传推理参数）并提示先运行探测。`nano` 不可用时 `judge` 回退到 `mini` 并记 DECISIONS。探测调用同样走缓存，被拒绝的参数组合（HTTP 400）也缓存，所以第二次探测不发请求（D-032）。
  - 已核实（2026-12-04 探测，花费 $0.000734）：`gpt-5.4-mini` 和 `gpt-5.4-nano` 都可用；Chat Completions 接受 `reasoning_effort="low"`；在该推理强度下 `temperature` 只接受默认值 1（传 0.0 返回 400）；Responses API 也可用；用量里有缓存命中数和推理 token 数；输出 token 已包含推理 token。网关采用 Chat Completions（D-029），所有角色的推理强度为 `low`（D-028）。例外：带函数工具的调用在 Chat Completions 上不能同时传推理强度（2026-12-04 第一次 scout agent 真实调用返回 HTTP 400），所以 agent 角色传 `reasoning_effort="none"`（D-049）。agent 的每一轮模型调用经 `LLMGateway.call_external` 记账、受上限约束并缓存（D-043）。
- **磁盘缓存**：键 = sha256(模型, 参数, prompt_id+版本, 提示词正文的哈希, 变量的规范 JSON, schema 哈希, nonce)（加入正文哈希见 D-030）。缓存命中不花钱、不计入预算，但在账本里记 `cache_hit=true`。想要"重新生成"时传新的 `nonce`。
- **可复现的含义**：推理模型不保证同输入同输出。本项目的可复现 = 缓存 + 存档；报告里的数字一律来自存档的运行，不承诺重跑得到相同文字。
- **账本与预算**：每次调用追加一行到 `runs/<id>/calls.jsonl` 和全局 `ledger/calls.jsonl`（写入要加锁，节点内会并发调用）。价格表在 `config.py`，带核对日期。单次运行和累计都有上限，超过抛 `BudgetExceeded`，流水线保存状态后优雅停止。累计花费到上限的 50%/75%/90% 时打印警告。记账细则见 D-031：每次尝试（含限流、被拒、schema 不合）各记一行；调用前按"估算输入 + 该角色最大输出"预留上界，并发调用的预留一起算；读不到用量时按该上界计费。
- **重试**：SDK 自带重试关掉（`max_retries=0`），自己做：限流/5xx/超时最多 3 次指数退避；schema 校验失败带着错误信息重问 1 次（同一 JSON 对象里重复的键也算校验失败，不静默保留后一个，D-097）；仍失败则抛出，**不许返回编造的默认值**。绑定运行时，两次都不合 schema 的那次调用另记一条到 `eval/failures.jsonl`（D-033）。
- **提示词缓存友好**：同一批调用共享的大段内容（证据包、提纲）放在消息前部，变化的部分放后面，以便命中 OpenAI 的输入缓存价。
- **FakeLLM**：按 `prompt_id` 返回预置结构化输出；全部单元测试用它。

价格表初值（OpenAI 官方定价页，2026-12-03 核对，每百万 token，美元）：`gpt-5.4-mini` 输入 0.75 / 缓存输入 0.075 / 输出 4.50；`gpt-5.4-nano` 输入 0.20 / 缓存输入 0.02 / 输出 1.25。推理 token 按输出计费。

## 7. 工具规范（Documentation.pdf 的工具表从这里生成）

| 工具 | 输入 | 输出 | 用途 | 不做什么 | 失败模式与处理 |
|---|---|---|---|---|---|
| `search_papers` | query, year_from, venue, limit≤20 | 论文列表（id、标题、年份、venue、引用数、摘要前 200 字符；不知道的值写 unknown） | 在 Semantic Scholar 按相关性检索 | 不下载全文；不判断论文质量；不保证 venue 名称能匹配 | 429/5xx/超时 → 退避重试最多 4 次（有 `Retry-After` 就等它，超过 120 秒不等、直接报错）；仍失败 → 返回明确错误文本，本会话不再请求 S2，agent 改用 `search_arxiv`（D-036）；无摘要 → `read_level="metadata"` |
| `search_arxiv` | query, category, date_from, limit≤20 | 同上（`ARXIV:` id；venue 写 "none (arXiv preprint)"，引用数 unknown） | 在 arXiv 检索预印本；关键词写成 `abs:词 AND abs:词 …`（D-038） | 没有"会议"概念，只能按分类/日期筛 | 请求间隔不足 → 自动等到 3 秒；XML 解析失败或 arXiv 返回错误条目 → 返回错误文本并记失败案例，该响应不进缓存 |
| `get_paper` | paper_id（S2 id / `ARXIV:` / `DOI:`） | 单篇完整元数据与摘要 | 补全摘要、核对元数据 | 不返回正文 | 候选库里已有摘要 → 直接返回，不联网；否则先问 S2，S2 没有摘要而有 arXiv 号 → 从 arXiv 补摘要；S2 不可用时 `ARXIV:` id 改问 arXiv；查无（404）→ 返回"NOT FOUND"，不进候选库，该来源不得入选 |
| `verify_citations` | 草稿文本、sources、evidence | 每个引用标记与每句带引用句子的检查结果 | 确定性检查：标记格式与位置（每句一个，紧挨句末标点）、正文里不出现来源键或证据编号、引用键存在且有证据、数字能在被引证据的引句里找到（与守卫相同的规范化）、计划性章节里禁用的结果性表述、禁止时的新颖性表述；无引用却在说已有工作的句子为警告（细则见 D-055） | 不判断语义支持（那是支持度审计的事） | 发现问题 → 交给修复环节；修复一次仍不过 → 删句并记录 |
| `lint_style` | 一节或一段文本、阈值配置 | `StyleReport`（逐句发现 + 每千词密度） | 循环里的"打分器"，定位六类症状 | **不是 AI 检测器**，不输出"AI 概率" | 分句出错会导致误报 → 用 golden 用例回归 |
| `check_quality` | 修改前后文本、节名、受保护术语、可读性带 | `GuardReport`（硬失败 / 软标记 / 指标）；传入来源原文时为增量模式（策略 H 用） | 防止靠改差文字降分；保护数字、引用、术语、计划/结果状态 | 不判断语义是否保持（软标记交给修改审计） | 硬失败 → 该块回滚 |
| `search_evidence`、`list_evidence` | 关键词，或来源键 | 本次运行已核对过引句的证据条目（编号、来源键、引句、转述） | 策略 H 的重写 agent 查找可以引用的具体细节 | 不联网；不返回未经核对的内容 | 没有匹配 → 返回空并说明，agent 不得因此编造 |
| `get_source_text` | 来源键 | 该来源我们手里的原文（目前是摘要） | 让重写 agent 核对细节的原话 | 不下载全文 | 来源没有摘要 → 返回说明文本 |
| `score_ai_likelihood` | 文本、unit_id、模式（api/manual） | `ScoreRecord` | GPTZero 打分（检查点用，不进每轮循环） | 不操作 gptzero.me 网页；不在文本变化后沿用旧分数 | 无密钥 → 生成待扫描单元供人工扫描后导入；字段解析失败 → 保留原始 JSON 并报错 |
| `ask_user` | 问题与选项 | 用户的选择 | 让人选想法（`interrupt`） | 不替用户做决定（除非 `--auto`） | 用户不在 → `--auto` 规则 |

接口事实与来源：

- **Semantic Scholar**（来源：其 OpenAPI 规范的一份公开副本，2026-12-03 阅读；**构建时必须用真实请求再确认**）：`GET https://api.semanticscholar.org/graph/v1/paper/search`；`query` 为纯文本，不支持特殊语法，**连字符词会导致无结果，要换成空格**；`fields` 逗号分隔；`year` 形如 `2019-2023`、`2019-`；`venue` 逗号分隔，接受名称或 ISO4 缩写；`openAccessPdf` 是无值开关；`minCitationCount`；`limit` 默认和上限都是 100；相关性检索最多返回 1,000 条；返回 `total / offset / next / data`。`GET /paper/{paper_id}` 支持 `CorpusId:`、`DOI:`、`ARXIV:`、`ACL:`、`URL:` 等前缀。`POST /paper/batch` 一次最多 500 个 id。密钥放请求头 `x-api-key`（有密钥时入门限速为每秒 1 次；无密钥走共享池，可能被限流）。`tldr` 字段是否可在检索接口请求**未核实**。
  - **2026-12-04 真实探测**（`scripts/probe_literature_apis.py`，原始返回在 `tests/fixtures/raw/`，DEVLOG 步骤 04）：
    - 无密钥时共享池基本不可用：25 次尝试有 24 次 HTTP 429，返回体 `{"message": "Too Many Requests. Please wait and try again or apply for a key for higher rate limits. ...", "code": "429"}`，**没有 `Retry-After` 头**。只有 `GET /paper/ARXIV:1812.09452` 在第 5 次尝试拿到 200。
    - 已核实：`/paper/{id}` 支持 `ARXIV:` 前缀；返回体只含所请求的字段加 `paperId`；`externalIds` 含 `ArXiv`、`DOI`、`MAG`、`CorpusId`（整数）；`openAccessPdf` 即使没有 PDF 也是对象，`url` 为空字符串（代码归一化成 `None`）；作者名可能是缩写（"P. Ciaian"，同一篇在 arXiv 上是 "Pavel Ciaian"）；`publicationVenue` 有 `id, name, type, alternate_names, issn`；标题大小写、连字符可能与 arXiv 不同。
    - 编排者复跑探测（2026-12-04 02:26）时有两次检索拿到 200，已核实：`/paper/search` 返回 `total / offset / data`（有下一页时另有 `next`）；`year=2018-` 与 `venue=ICAIF` 过滤有效：`bitcoin price prediction machine learning` 加这两个过滤返回 5 篇，`venue` 字段全是 "International Conference on AI in Finance"，`publicationVenue.alternate_names` 含 `ICAIF`；这 5 篇都有摘要，其中 3 篇另有 arXiv 号。冻结副本在 `tests/fixtures/literature/s2_search_venue.json`，解析测试已启用。
    - 仍未核实（相应请求仍是 429）："连字符导致无结果"、`tldr` 能否请求。代码按上面的文档写法实现并照样把连字符换成空格；`tldr` 在探测确认之前不请求（`config.S2_REQUEST_TLDR = False`，D-036）。
- **arXiv**（来源：官方 API 手册，2026-12-03 阅读）：`https://export.arxiv.org/api/query`；参数 `search_query, id_list, start, max_results, sortBy(relevance|lastUpdatedDate|submittedDate), sortOrder`；字段前缀 `ti au abs co jr cat rn all`；布尔 `AND OR ANDNOT`；日期 `submittedDate:[YYYYMMDDTTTT+TO+YYYYMMDDTTTT]`；返回 Atom XML；连续请求之间等 3 秒；同一查询一天内不必重复请求（要缓存）。
  - **2026-12-04 真实探测已核实**：HTTPS 直接 200（无重定向），`content-type: application/atom+xml; charset=utf-8`；Atom、OpenSearch（`totalResults`）、arXiv 三个命名空间；`all:bitcoin AND cat:q-fin.ST`、`submittedDate:[… TO …]`、`id_list` 都按手册工作；上界写 `209912312359` 表示"不限"，被接受；条目 id 形如 `http://arxiv.org/abs/2001.03099v1`（代码去掉版本号）；PDF 链接带 `title="pdf"`；arXiv 命名空间字段见到 `doi`、`journal_ref`、`comment`、`primary_category`；本次摘要都是一行，代码仍压缩空白。关键词检索写成每个词一个 `abs:词`、用 AND 连接（D-038）：`abs:bitcoin AND abs:price AND abs:prediction` 加日期下限返回 133 条，前 5 条都在讲比特币价格。
- 两个客户端都**必须**：磁盘缓存（按 URL+参数；只缓存 HTTP 200，7 天过期，解析失败的响应从缓存删除；请求头和密钥不进缓存）、限速、带 `User-Agent`（非 ASCII 字符去掉，HTTP 头只能是 ASCII）、把真实返回存成夹具供离线测试：`tests/fixtures/raw/` 是探测脚本每次重写的最新原始返回，`tests/fixtures/literature/` 是测试用的冻结副本（文件都小，没有裁剪，D-040）。没有真实返回的接口不造夹具，对应测试标为待定。

## 8. 节点规范

| 节点 | 做什么 | 关键规则 |
|---|---|---|
| `intake` | 校验 brief，建运行目录与 manifest | brief 不合法直接报错，不猜 |
| `scout` | 选出 6–12 篇（quick 模式 4–5 篇，D-048）来源，写 `sources.json` 与 `search_log.json` | 只能选工具结果里出现过的 id；先带 venue 检索，结果少于 5 篇再放宽并**如实记录**（脚本版的"相关"与 arXiv 查询放宽见 D-044）；组合要求：至少 1 篇综述或评测类、至少 3 篇方法类、尽量含近 3 年（按模型标的 `kind` 由代码检查，不满足可改选一次，D-045）；agent 超步数/超预算 → 脚本版兜底（预算、步数与兜底条件见 D-046） |
| `read` | 每篇来源抽 2–5 条证据 | 引文必须是逐字子串（规范化空白后比较），不合格的丢弃并计数；没有摘要的来源不产生证据（只有通过的条目编号，丢弃项及原因记在 `evidence_report.json`，D-047） |
| `ideate` | 给 3 个候选想法并逐个查新 | 每个想法必须写明：针对的空白（带证据 id）、方法草图、计划的评估、风险；查新 = 1–2 个定向检索 + judge 对比最接近的已有工作；查新时新发现的近邻论文并入 sources 并补抽证据；brief 带 `given_idea` 时改为"打磨该想法 + 查新"。实现（D-050、D-053）：证据 id 必须存在且已核对，否则带着问题重问一次，仍不合格的想法丢弃并记录（用户自己的想法不能落地则失败）；每个想法 2 个 2–4 词的检索词，S2 优先、不可用时 arXiv，不加 venue 与年份过滤，arXiv 结果少于 3 篇时逐个去掉一个关键词重查；judge 对比至多 8 篇（"空白"引用的来源至多 3 篇 + 检索结果按相关性交错），新论文在给 judge 看之前编号；`closest_prior` 中的新论文写进 `novelty_sources.json` 并补抽证据，`sources.json` 不改 |
| `pick_idea` | 等人选择 | 只做 `interrupt` 和记录；`--auto`：排除 `likely_already_done`，其余取 judge 评分最高者。补充（D-051、D-052）：缺分视为最低，平分取靠前者，全部被排除则不选并提示换方向；人可以坚持选 `likely_already_done`，`idea.json` 记 `novelty_claim_forbidden` 与警告；`decide` 之前不写任何东西（`interrupt()` 恢复时节点从头重跑） |
| `plan` | 产出 `PaperPlan`：统一术语、受保护术语、每节目标、每节的 Claim 列表与字数预算 | 每条 `literature_fact` 绑定证据 id；Experiments 的 Claim 只能是 `planned_experiment`/`hypothesis`。实现（D-060）：提示词带查新结论、理由与最接近的工作，供 Related Work 定位；代码检查后重问一次，仍不合规的论断丢弃并记录；各节齐全且只出现一次由回答的 schema 保证（每节一个必填字段，D-097）；`plan.json` 带 contract context 写盘 |
| `draft` | 按提纲逐节写（可并发，≤3 路），摘要最后写 | 写作提示词是**中性的学术写作提示词，不含"去 AI 味"规则**（风格在循环里处理并被测量）；只能引用提纲给定的证据对应的来源。实现（D-059）：共享内容在提示词前部；起草时检查格式、字数（预算 ±15%）、引用标记与结果性表述，不合格经 `text_retry` 重写一次；格式仍不合格则失败，不硬删 |
| `verify` | `verify_citations` 确定性检查 + 支持度审计（judge）→ 最多修复 1 轮 → 冻结 v0 | 修复后仍不被支持的句子**删除并记录**，不许改成无引用的断言；v0 一旦冻结不可变。实现（D-054、D-056、D-058）：修复逐句返回、由代码拼接；改写再检查、再审计；`partial` 保留并标记供抽查；v0 存在后三个阶段不再以新输入运行 |
| `style_loop` | §9 | 图里每个策略一个节点（`style_loop_O`、`style_loop_H`），verify 之后按 `--strategy` 用条件边分派，节点调用 `run_revision_chain`（D-078） |
| `finalize` | 取最后一个被接受的版本，按引用顺序编号，生成参考文献表、`final.md`、`report.json` | 参考文献条目由代码从 `Source` 元数据生成，LLM 不参与；按配置决定是否附 AI 使用说明（默认不附）。实现（D-082）：最终版本 = 本运行策略那条链的 `chain_final_version`；另写 `final_numbered.md` 与 `references.json`；输入不变时复用 |

字数预算（可配置，`config.SECTION_WORD_BUDGETS`）：Abstract 150–200；Introduction 350–450；Related Work 350–450；Methodology 350–450；Experiments 300–400；Conclusion 120–180。超出预算 15% 以上（`config.WORD_BUDGET_TOLERANCE`）重写一次（D-059）。

## 9. 风格循环（写 → 打分 → 改）

**打分器**：`lint_style`（`reference/style_lint.py` 的移植版）。全文分数 `D = 1000 × Σ权重 / Σ词数`，越低越好。六类症状各有分项。阈值和权重在步骤 8 用人类参考段落校准后存 `eval/calibration/style_thresholds.json`。

**一轮的算法**（策略 O = 定向修改）：

1. 对当前已接受版本逐节打分，得 `D_k`。若 `D_k ≤ target_density`（校准得到）→ 停，原因 `target_reached`。
2. 选工作项：有句级发现的段落 → 段落工作项；有节级发现（对称性、连接词密度）的节 → 节工作项（包含其段落）。
3. 每个工作项一次 `writer` 调用：给原文、发现列表（规则、命中文本、修改提示）、受保护元素（数字、引用键、术语）、"只改被点名的地方、其余逐字保留"的要求。
4. 守卫：`check_quality` 硬失败 → 拒绝；候选的本地加权分没有低于原文 → 拒绝（`no_gain`）；其余全部交给**修改审计**（`judge`，每轮一次批量调用）逐项判断语义是否保持、引用是否仍挂在原来的论断上、语法是否变差，不通过 → 拒绝。
5. 用通过的候选拼出新版本；一个都没通过 → 停，原因 `no_accepted_changes`。
6. 重新打分得 `D_{k+1}`。若 `D_{k+1} ≤ D_k × (1 − min_gain)`（默认 `min_gain = 0.03`）→ 接受并进入下一轮；否则该版本标记为未接受，停，原因 `plateau`。
7. 到 `max_rounds`（主流程默认 2，实验可到 5）→ 停，原因 `max_rounds`。

每轮写入 `loop_report.json`：`D`、分项、工作项数、通过/拒绝数及原因、成本、耗时。**被拒绝的候选和版本都存档**（它们是评估报告里失败案例的来源）。

实现（步骤 09；`nodes/revision.py` 与 `nodes/style_loop.py`，D-061–D-064）：

- 工作项只看权重大于 0 的发现。有节级发现（段落号 -1：句长、段长、段落形状、连接词密度、破折号密度）的节整节作为一个节工作项并带上该节的句级发现；其余节里有句级发现的段落各是一个段落工作项（D-062）。
- "本地加权分"是工作项所在节的加权问题数（候选放回原处后计算），必须严格下降；D 用未四舍五入的值判定（D-062）。
- 第 4 步之前另有确定性检查：格式（段落工作项与摘要仍是一段，无列表、标题、段内换行）、原文未变、`verify_citations` 的逐句复查（比原文多出错误或警告即拒绝）、策略 O 段落工作项中未被点名的句子至少一半原样保留；守卫参数见 D-063。同一条链里拒绝过的同一处修改再出现时直接拒绝，不再送审计（D-063 第 7 条）。
- 停止原因另有 `no_work_items`（linter 已经没有可改的发现）；平台期包括 D 上升（D-062）。
- 命令：`revise --run-id <id> --strategy O|G --rounds N [--chain <名字>]`；同一条链输入相同时复用或续跑，输入不同时拒绝并提示另起一条链（D-061）。
- `revise --keep-going`（2026-12-07，`STEP_09C` F 部分，只给平台期实验用）：带这个开关时，链不因 `plateau` 或某一版没达到增益规则而停，最新一版无论是否达标都作为下一轮的输入，每一版仍照规则记录是否达标；仍然停止的情况是到 `--rounds`、`no_work_items`、`no_accepted_changes`、错误。`loop_report.json` 记 `keep_going: true`，`final_version_id` 仍指向最后一个达标的版本。流水线（`run`、界面）不用这个开关，策略 H 不支持；不带开关时行为与原来完全一致。

**策略阶梯**（同一份 v0 出发，便于对比）：

| 代号 | 做法 | 优先级 |
|---|---|---|
| S0 | 不改（v0 本身） | P0 |
| G | 通用提示词"改得更像人写的"，整节重写，无定位信息 | P1（评估对照臂，课程原话里"提示写得像人"的那种做法） |
| H | humanizer 重写 agent：每节一个工具调用型 agent，系统提示词是我们的包装说明加上开源 humanizer 技能的原文；它可以从本次运行的证据里取有出处的细节；提交后走增量守卫、支持度审计、修改审计。详见下面的"策略 H" | P0（下半场的第二条流程） |
| O | 上面的定向修改循环 | P0（下半场的第一条流程） |
| R | 按论断整段重写：每段先抽成论断卡，写作模型只看论断卡和两段人类范例（看不到旧句子），每段 3 个候选，过全部硬守卫和 `exemplar_overlap` 后按节密度择优，再过审计。定义、算法和三份提示词见 `docs/build/STEP_09C_rewrite_arm.md`（2026-12-07 新增） | P0（下半场的第三条流程；默认用哪条在冻结时按 `eval/EXPERIMENTS.md` 的定版规则决定） |
| S3 | 检测器反馈：只改 GPTZero 标出的句子 | 不做（2026-12-07）：公开研究显示提示词和指令模型改写对当前的商业检测器基本无效，GPTZero 把"AI 改写过的 AI 文本"单独当作一类来学，理由见 `docs/research/ai-detection-evasion-review.md` |
| S4 | 范例引导：给 2 段人类参考段落作风格范例，并检查与范例无 6 词以上重合 | 并入 R（2026-12-07）：R 的写作提示词带两段人类范例，`exemplar_overlap` 就是这里的 6 词检查 |
| human_edit | 界面里人工改某一段，走同一套守卫 | P1 |

G 臂同样要过守卫并记录被拒情况（"通用改写弄丢了数字"本身就是要报告的发现）。

### 策略 H：humanizer 重写 agent

1. **粒度**：除 Abstract 外每节一个 agent 会话，并发不超过 3。Abstract 不允许新增事实，用策略 O 的段落修改或保持原文。
2. **提示词**：系统提示词 = 包装说明（`docs/PROMPTS_V1.md` 13b）+ 上游 `SKILL.md` 原文（固定提交、不改动、保留许可）。
3. **工具**：`lint_style`、`search_evidence`、`list_evidence`、`get_source_text`、`check_draft`（即增量模式的 `check_quality`）、`submit_section`。每节工具调用上限 10 次。
4. **提交后由代码执行的检查**，顺序固定：增量守卫 `check_quality(..., source_texts=…, length_ratio=(0.75, 1.5))` → 对新增的带引用句子做支持度审计 → 修改审计（原有论断不得改变或消失；没有引用的新事实性句子不通过）。任一步不过：先删掉出问题的新增句子重试一次，仍不过则整节回滚。
5. **"有出处"的定义**，四条都满足才算：句子带引用标记；引用键属于本次运行；句中新出现的数字能在被引来源的原文里找到；支持度审计判为支持或部分支持。前三条由代码检查，第四条由独立审计检查，模型自称"确知为真"不作数。
6. **轮数与记录**：默认 1 轮，最多 2 轮；每轮结束给全文打分；`loop_report.json` 与策略 O 同格式，另存 agent 轨迹（每次工具调用及其返回的分数）和新增句子清单。
7. **失败处理**：超步数、超预算、未提交 → 该节保持原文并记失败案例。
8. **与"同一内容修改前后并排"的关系**：H 会新增内容，并排展示时新增句子要单独标出；严格意义上"同一内容、两种写法"的例子从策略 O 的结果里取。

实现（步骤 09B；`agents/rewriter.py`、`nodes/humanizer.py`，修改链的轮次由 `style_loop.run_revision_chain` 调度；D-065–D-072）：

- 上游 `SKILL.md` 与 `LICENSE` 固定在提交 `a32f244…`（2026-12-04 下载），原样存于 `prompts/third_party/humanizer/`，每次使用前核对 SHA-256（D-065）。
- 系统提示词 = 包装说明 `rewrite_agent_h`（v4）+ `SKILL.md` 原文，对每一节都相同（输入缓存）；节名、已引用的键、受保护术语、可引用的来源放在用户消息里。每个回合都必须调用工具（`tool_choice="required"`），所以会话只能以 `submit_section`、工具预算或步数上限结束（D-066）。
- Abstract 不改，保持 v0 原文（第 1 条的"保持原文"，D-069）。
- 第 4 条的检查按步骤文件的写法执行（D-071）：确定性检查（守卫增量模式、格式、`verify_citations` 逐句复查，数字可来自被引来源的摘要）有任何硬失败就整节回滚；支持度审计（证据为被引来源的摘要）判为不支持或相反的句子删除后重跑确定性检查，仍不过则回滚；修改审计用独立的 `revision_audit_h`，每节一次调用，任一项为假就回滚。与本条"任一步不过：先删掉出问题的新增句子重试一次"的差异待开发者确认。
- 第 7 条的"超预算"按每节的工具调用预算处理；网关的金额上限（`BudgetExceeded`）照 §6 让整条链失败、可续跑（D-072）。
- 每轮的版本在至少一节通过全部检查时被接受；D 照常记录，但不作为策略 H 的接受条件（`loop_report.json` 的 `min_gain` 记为 0）；D 上升记一条失败案例（D-070）。默认 1 轮，最多 2 轮。

### 策略 R：按论断整段重写

规范在 `docs/build/STEP_09C_rewrite_arm.md` 的 C、D、G 部分，这里只记实现（步骤 09C；`nodes/reauthor.py`、`human_refs.py`，轮次由 `style_loop.run_revision_chain` 调度；D-100–D-102）：

- 一轮：选工作项（第 1 轮全部段落；之后是仍有加权发现的段落和上一轮没有候选被接受的段落）→ 每节一次 `reauthor_cards` 把 v0 的段落抽成论断卡，代码复核（卡数等于句数、引用标记一致、数字都在卡上；12/08 起另有：句中的受保护术语和缩写必须在卡上，status 为 our_plan 的卡 certainty 不能是 states），重问一次，仍不过记 `cards_mismatch`、该段保持原文 → 每段一次 `reauthor_write`，恰好 3 个候选，写作模型看不到旧句子 → 确定性检查（格式；`check_quality` 严格模式对照 v0 的段落；`verify_citations` 逐句复查；`guard:exemplar_overlap`：与给它看的范例有 6 个连续词相同即拒）→ 节内逐段把候选放回算该节的加权问题数，升高的淘汰（`no_gain`），其余按加权问题数排序（12/08 修订，原来按节密度；写作提示词里的词数区间取原段的 0.95–1.20，守卫仍是 0.75–1.30） → 每节一次批量 `reauthor_audit` 审排第一的候选，不过的段落再审排第二的，每段至多 2 个 → 按段落接受，成版。
- 一切以 v0 为锚：论断卡、守卫、引用复查、审计都对照 v0 的段落，段落编号逐版不变。
- 版本的接受：至少一段被接受且全文的加权问题数不高于上一版（12/08 修订，S-005、D-108；原来比较全文 D，改写更紧凑、问题数没增加的版本会因词数变少而整版作废）。加权问题数升高的版本以 `accepted=false` 存档、链以 `plateau` 停；D 的增益不到 `min_gain`（3%）时链也以 `plateau` 停，但这一版保留为终稿。因此 R 的终稿的 D 可能略高于 v0（词数变少），报告里 D 和加权问题数都给。
- 人类范例：只读 `eval/human_refs/calib/`，只用许可已填写的行，三类各至少 2 段、至少 3 篇，不够就报错；按运行、节、段落、轮次的哈希确定性选 2 段；`uv run papertrail refs check` 校验，`refs attribution` 生成 `ATTRIBUTION.md`。
- 存档：O 链的全部文件，另有 `cards/r<k>/<section>.json`、`candidates/r<k>/<段落编号>.json`、`audit/reauthor_r<k>.json`；`loop_report.json` 每轮多 `candidates_generated`、`candidates_passed_checks`、`rewrite_ratio`（改写比例只用于报告）。
- 命令：`revise --strategy R`（1–5 轮，缺省 2）；`run --strategy R`（`min(2, 模式的轮数上限)`）。
- 首次真实运行（2026-12-08，DEV-01 full）：链能跑完，D 下降，但改写比例约 25%，没有达到步骤 09C 验收的 60%，原因和待定的调整见 DEVLOG 步骤 09C 与 BLOCKERS B-018。

## 10. GPTZero

- **只在检查点打分**：v0 与最终版；每个版本的扫描单元 = 全文 1 个 + 六节各 1 个 = 7 个，一篇论文前后共 14 个。循环内默认不调用。
- **分数与文本绑定**：`ScoreRecord.text_sha256` 必须等于被扫描文本的哈希；文本一变，旧分数自动失效，不许沿用。
- **三种模式**：`api`（有密钥：`POST https://api.gptzero.me/v2/predict/text`，请求头 `x-api-key`，请求体含 `document`；原始 JSON 全量保存）；`manual`（无密钥：`scan export` 导出每个单元的 txt → 人把文本粘到 GPTZero 网页 → `scan import` 录入数值并登记截图路径）；`mock`（仅测试）。
- **预先约定的主指标**：全文的 `class_probabilities.ai`；同时报告 `human`、`mixed`、`predicted_class`。各节分数旁边标词数（官方 FAQ：文本越长越准，短节的分数不稳）。
- **返回字段以首次真实返回为准**：已从官方文档确认的字段有 `documents[].predicted_class`、`class_probabilities{human,ai,mixed}`、`confidence_category`、`document_classification`、`highlight_sentence_for_ai`、`version`；其余一律先存原始 JSON 再决定怎么解析，解析不了要报错而不是填默认值。
- **扫描预算分级**：`scan plan` 先打印单元数和总词数。额度够 → 全部留出集论文 14 单元；额度紧 → 演示论文 14 单元 + 其余论文只扫 v0 与最终版全文；另留 3–5 段人类参考文本做校准扫描（检验检测器在同题材人类文本上的误报）。
- **合规**：GPTZero 服务条款禁止用脚本/机器人访问网站、禁止自动化或虚假注册账号。人工扫描只能真人手动操作真实账号。
- **账号一次扫不下全文时的口径**（2026-12-07，出处是 `eval/EXPERIMENTS.md` 末尾）：全文单元改成扫六节，主指标改为"六节 `ai` 概率按词数加权的平均"，这一改动要写进预注册文件；并且至少对演示任务用能扫全文的账号补一次真正的全文扫描，报告两种口径相差多少。

实现（步骤 10；`tools/detector.py`、`scans.py`、`scan_command.py`；理由见 DECISIONS 中步骤 10 的条目）：

- **扫描纯文本规则 `scan_text@v1`**（人工粘贴与 API 用同一份文本，写进评估报告）：来源是存档版本的各节；只扫正文段落，不含标题行、论文题目和参考文献；每段删去引用标记连同它前面的空白（"interest [@S01]." → "interest."），去掉行内 Markdown 记号（`**x**`、`*x*`、`_x_`、`` `x` ``、`[x](链接)` → `x`），空白压成一个空格；一节 = 各段以一个空行相连；`full` = 六节按论文顺序以一个空行相连，所以全文词数等于六节之和。词数用 `text.word_count`（与 linter 相同，GPTZero 自己的计数可能不同），哈希用 `text.text_sha256`。认不出的引用标记报错，不扫。
- **单元与文件名**：`unit_id = <run_id>/<version_id>/<scope>`；文件名 `<version_id>__<scope>`：`runs/<id>/scans/units/<文件名>.txt`、`scores/gptzero/<文件名>.json`、原始返回 `scores/gptzero/raw/<文件名>-<UTC 时间>.json`、截图 `eval/gptzero/<run_id>/<文件名>.png`（或 `.jpg`）。另有 `scans/plan.json`（最近一次计划）、`scans/exported.json`（每个导出单元导出时的哈希）、`scans/todo.md` 与 `todo.csv`（待办清单；CSV 可填好后 `--from-csv` 导入）、`scans/report.md`（最近一次报告）。
- **`final` 的解析**（每次都打印结果）：给了 `--chain` → 该链 `loop_report.json` 的 `final_version_id`；否则有 `report.json`（finalize 写）→ 其 `final_version_id`（文件存在但没有这个字段就报错）；否则 `PAPERTRAIL_STYLE_STRATEGY`（缺省 O）对应的链；否则唯一的一条链；否则报错，要求 `--chain` 或显式版本号。两个名字是同一版本时（例如 `final` 就是 v0）只扫一次。
- **相同文本**：与前面某个单元文本完全相同（哈希相同）的单元不必另扫，计划里标出、不计入"要扫的词数"，报告里显示那次扫描的分数并注明 "same text as …"。
- **人工录入**：百分数（98、98%）或 0–1 小数；三者之和须在录入精度的舍入范围内等于 1（整数百分数允许 99–101），存 0–1 小数并记 `values.precision`；扫描日期不能在未来、不能早于导出；截图必须按单元命名保存且是 PNG/JPEG；导出时记下的哈希、文本文件的当前哈希、由版本重算的当前哈希三者一致才接受，否则提示 "text changed, export again"；同一文本已有不同分数时要 `--replace`，旧记录移到 `scores/gptzero/replaced/`，不删除。
- **API**：只解析上面确认过的字段（`version` 先看 `documents[0]`，再看顶层），原始返回先存再解析；无密钥时退出并说明人工路线；单条命令默认最多发 5,000 词（`--max-words`）；已有有效分数或与已发送单元文本相同的单元不再发送。第一次真实返回在 2026-12-08（运行 `20261204-064358-deep-reinforcement-673d` 的 `v0/introduction`，模型版本 `2026-11-04-base`，`neatVersion` 5.0b）：上面确认过的字段都在，解析无误（`version` 在 `documents[0]` 和顶层都有）。返回里另有而目前不解析、只留在原始 JSON 里的：`documents[0].sentences[]`（逐句的 `generated_prob`、`class_probabilities{human,ai,paraphrased}`、`highlight_sentence_for_ai`）、`paragraphs[]`（逐段的 `completely_generated_prob`）、`subclass.ai`（`pure_ai` 与 `ai_paraphrased` 的概率）、`confidence_score`、`result_message`、`writing_stats`。
- **mock**：只在测试里构造；读取分数时一律经过 `reportable_scores`，遇到即抛错。
- **校准扫描**（人类参考段落，2026-12-08 实现）：`scan calibration [--ids H101,...] [--max-words N]` 只读 `eval/human_refs/study/` 里可用且许可已填写的段落，走官方 API，一段一次请求；发送的文本按 `human_ref_text@v1` 去掉方括号数字引用标号；原始返回存 `eval/gptzero/calibration/raw/`，解析后的记录和 `summary.md` 在同一目录；同一文本已有分数的段落不再发送。这些分数不属于任何运行，不进前后对比表。

## 11. 命令行（`uv run papertrail ...`）

```
doctor [--online] [--probe-llm]          环境、依赖版本、密钥是否存在（不打印值）、联网、模型能力
budget                                   已花费、剩余、按节点分布
search "<query>" --source s2|arxiv [--limit N]   工具自测：结果表、耗时、是否来自磁盘缓存
scout --brief <file> --scout agent|scripted              只跑检索与证据抽取
ideate --run-id <id> [--auto | --choice N]               在已有检索结果的运行上生成想法、查新、选择；都不给时在终端提问，
                                                         标准输入不是终端或已结束时不等待，提示用 --auto 或 --choice（D-052）
draft --run-id <id>                                      在已选定想法的运行上写到 v0
run --brief <file> --mode quick|full [--strategy O|H] [--auto] [--run-id <id>] [--max-rounds N]    完整流水线
                                                         步骤 11（D-078、D-079、D-081）：--run-id 继续一个同 brief、同 mode 的已有运行；
                                                         没有 --auto 时只在标准输入是交互终端时提问，否则由 --auto 规则选；
                                                         --max-rounds 缺省：O 取模式上限，H 取 1；结束时打印逐步耗时与成本表、合计、
                                                         最终稿路径、停止原因与模式目标对照；退出码 0 完成、1 某步失败、2 输入不可用或
                                                         没有给出选择、130 Ctrl+C
resume --run-id <id>                                     用 pipeline.json 里的设置继续；已完成的阶段全部复用
lint --file <path.md>
calibrate-style                          用人类参考段落和开发集 v0 校准风格规则
revise --run-id <id> --strategy G|H|O|R --rounds N [--chain <名字>] [--keep-going]
                                                         从该运行的 v0 跑一条修改链，存于 chains/<名字>/（缺省名字为策略字母）；
                                                         步骤 09 实现了 O 与 G（D-061），步骤 09B 实现了 H（1–2 轮，缺省 1 轮；
                                                         打印每节结果和同一 v0 上 O 与 H 的对比表）；步骤 09C 加入 R（1–5 轮，
                                                         缺省 2 轮）和只给实验用的 --keep-going（§9）；S3 不做，S4 并入 R
scan plan|export|report --run-id <id> [--versions v0,final] [--tier full|lite] [--chain <名字>]
                                                         单元表与词数 / 导出待粘贴的文本与待办清单 / 修改前后对比表（步骤 10，§10）
scan import --run-id <id> --unit <单元> --ai A --human H --mixed M --predicted-class ai|human|mixed
            --scanned-on YYYY-MM-DD [--screenshot <路径>] [--detector-version <版本>] [--replace]
scan import --run-id <id> --from-csv runs/<id>/scans/todo.csv [--replace]
                                                         录入人工扫描的数值；从不在终端提问
scan api --run-id <id> (--units <单元,...> | --versions v0,final [--tier] [--chain]) [--max-words N] [--replace]
                                                         有 GPTZERO_API_KEY 时走官方 API；没有则提示人工路线
baseline --brief <file> [--no-citation-check]   B0：同一模型、只给 brief、一次调用；切出六节、提取参考文献并做存在性初筛
eval run --split dev|heldout [--only <task_id>] [--arms B0,v0,G,O,H,R]
                                                         --arms 缺省：开发集跑全部臂，留出集按预注册文件（步骤 13）
eval audit-sample --split <s> [--only <task>] [--arm <臂>] [--edit-arms <臂,...>] | eval audit-import --split <s> | eval report --split dev|heldout
                                                         抽样用固定种子；--arm 缺省取预注册的 selected_arm，否则 v0（步骤 13，D-104）
eval plateau --tasks <task,...> --chains <链名,...> [--split dev]
                                                         平台期实验 E1 的逐轮表与图，写到 eval/results/plateau/
study build [--dry-run] [--split <s>] [--arm <臂>] [--readers N] | study score
failures add                             往 eval/failures.jsonl 追加一条
refs check | refs attribution [--dir <目录>]   校验 eval/human_refs 的清单与文件、报告策略 R 的范例池是否够；生成 ATTRIBUTION.md（步骤 09C）
demo-run-dir                             （可选）用假数据生成一个演示用运行目录
```

退出码非 0 表示失败；任何失败都要打印"哪一步、为什么、怎么续跑"。

## 12. 界面（Streamlit，英文界面）

| 页面 | 必须有 |
|---|---|
| Research | brief 表单（含示例一键填入）；实时进度（每个节点开始/结束、检索了什么词、放宽了什么条件）；来源表；候选想法卡片与查新结论；选想法 |
| Draft & Revise | 六节正文；点击任一带引用的句子看到它依据的证据原文与来源链接；版本切换；修改前后并排对比（标出被接受/被拒绝的改动及原因）；每轮分数折线与六类症状分项；人工编辑一段并过守卫；选择下半场流程（O 或 H）；策略 H 的新增句子高亮并显示出处，可展开 agent 的工具调用轨迹 |
| Evaluation | GPTZero 前后对比（全文 + 各节，标词数与来源模式）；待扫描单元与手动录入表单；基线对比表 |
| Runs & Export | 历史运行列表；导出 Markdown；成本与耗时；**回放模式**（无密钥也能逐步重放一份已存档运行） |

硬要求：长任务期间页面不能像卡死；刷新页面后能凭 `run_id` 恢复显示；所有错误给出人能看懂的原因和下一步；如果部署到公网，必须有访问口令。

可用性改造（2026-12-07）：页名、用词、五步进度条、各页的布局、扫描向导和可用性测试的要求见 `docs/build/STEP_12B_ui_ux.md`。它只改界面，不改变任何生成结果；上表的"必须有"仍然成立，页名以 `STEP_12B` 的 A 部分为准（Research 改叫 Start，Runs & Export 改叫 History & export）。修改方式的选项在步骤 09C 之后是 O、H、R 三个。

## 13. 配置与环境变量

`.env`（不进 Git）：`OPENAI_API_KEY`（必需）、`S2_API_KEY`（可选）、`GPTZERO_API_KEY`（可选）、`PAPERTRAIL_RUN_BUDGET_USD`（默认 0.60）、`PAPERTRAIL_TOTAL_BUDGET_USD`（默认 10.00）、`PAPERTRAIL_CONTACT`（可选，用于 User-Agent）、`APP_PASSCODE`（可选）。

模型与流程相关的变量：`PAPERTRAIL_WRITER_MODEL`、`PAPERTRAIL_AGENT_MODEL`、`PAPERTRAIL_JUDGE_MODEL`（格式 `提供方:模型名`）；所选提供方自己的密钥变量（例如 `OPENAI_API_KEY` 或 `ANTHROPIC_API_KEY`）；`PAPERTRAIL_STYLE_STRATEGY`（`O`、`H` 或 `R`，默认 `O`；冻结时按定版规则改默认值）；`PAPERTRAIL_AI_STATEMENT`（`0` 或 `1`，默认 `0`）。MVP 阶段用的是开发者个人的 API 密钥与余额，两个预算上限的数值由开发者自己设定。

模式参数：

| | quick | full |
|---|---|---|
| 来源数上限 | 5 | 12 |
| 来源数下限（D-048） | 4 | 6 |
| scout agent 的工具调用预算（D-046） | 6 | 8 |
| 阅读层级 | 摘要 | 摘要（全文为 P2） |
| 修改轮数上限 | 1 | 2 |
| 目标耗时 / 成本 | ≤4 分钟 / ≤$0.35 | ≤10 分钟 / ≤$0.60 |

耗时和成本是**目标**，要在步骤 11 实测并把实测值写进 DEVLOG；达不到就调整参数或如实修改目标。

## 14. 测试与质量门槛

- `uv run pytest -q`：不联网、不需要密钥、1 分钟内跑完。联网测试打 `@pytest.mark.live` 标记，默认跳过。
- `uv run ruff check .` 与 `uv run ruff format --check .` 无报错。
- 每个步骤的验收命令见对应步骤文件；确定性逻辑（文本工具、linter、守卫、校验器、采样、统计）出过的每个 bug 都要补一条回归测试。
- GitHub Actions：`ubuntu-latest` 与 `windows-latest` 上 `uv sync --locked` → ruff → pytest。

## 15. 安全与合规

- 密钥只在 `.env`；日志、存档、报错信息里不得出现密钥；公开仓库前扫描完整 Git 历史。
- 人类参考文本只收录许可允许再分发的（如 CC BY），逐段记录出处与许可；不确定许可的文本只在本地使用、不进仓库。
- AI 使用说明是配置项，默认关闭（D-015，MVP 阶段的决定）。向课程提交或对外分享稿件之前，由团队决定是否打开；评估报告和系统文档本身会写明文本由系统生成。
- 所有 HTTP 客户端遵守对方的限速与条款。

## 16. 优先级与砍需求顺序

- **第二部分（2026-12-07 启用，入口是 `docs/build/PART2_PLAN.md`）**，按它的阶段表执行。P0：策略 R、冻结前的小修复、`revise --keep-going`（步骤 09C）；评估工具链、基线、G 臂、人类研究工具（步骤 13）；开发集实验 E1、E2、E3、E6 与定版、预注册、冻结（`eval/EXPERIMENTS.md`、步骤 14）；留出集评估（步骤 15）；界面的可用性改造 A–E 部分（步骤 12B）；交付物与彩排（步骤 16、17）。P1：步骤 12B 的 F 部分、E2 的 W 臂、E6 的第 2 项、E9 基座模型小试（12/11 之后，限时）。不做：S3（理由见 §9）；S4 已并入 R。时间不够时的砍法以 `PART2_PLAN.md` 第 8 节为准，下面三条是 12/03 的原始分级，与它不一致的地方以它为准。
- **P0（MVP，已完成）**：§8 全流程、策略 O、策略 H、`lint_style`（先用初值，论文方向确定后再校准）、`check_quality`（严格与增量两种模式）、GPTZero 手动导入、CLI、界面四页的必须项、存档与回放、DEVLOG。
- **P1（MVP 之后，与小组商量评估安排后启用）**：评估工具链、G 臂、基线、风格规则校准、人类研究工具、平台期实验、GPTZero API 模式、`human_edit`。
- **P2（有余力才做）**：全文 PDF 阅读（用 `pypdf`）、`SqliteSaver`、公网部署。（2026-12-07：S3 不做，S4 并入 R；自建检测器对比成为 `eval/EXPERIMENTS.md` 的 E6。）
- 进度落后时按 P2 → P1 中的 `human_edit` → G 臂的轮数 → full 模式的顺序砍，**不砍**：证据核对、守卫、存档、诚实的评估记录。
