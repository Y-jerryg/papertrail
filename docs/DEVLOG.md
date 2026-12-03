# 开发日志（DEVLOG）

> 按时间顺序，每个步骤至少一条。写给没参与开发的队友看：读完应该知道做了什么、怎么做的、出过什么问题、怎么纠正的。
> 规矩：如实写。没跑过的不写"通过"；问题写具体现象和根因，不写"遇到一些小问题"。

## 条目模板（复制后填写）

```
## [日期 时间] 步骤 NN：标题

**做了什么**（3–6 条，说结果不说过程）
-

**怎么做的**（关键做法和涉及的文件）
-

**遇到的问题与纠正**
| 现象 | 根因 | 归类 | 怎么修的 | 回归测试 |
|---|---|---|---|---|
|  |  | 我们的 bug / 库的用法 / 外部服务 / 环境 / 规范有误 |  |  |

**证据**
- 验收命令与关键输出：
- 提交号：
- 相关运行：runs/<run_id>

**人工验收的结论**
-

**花费**：本步骤 OpenAI 花费 $ ，累计 $

**与规范不一致之处 / 以后再说**
-

**教训**（一两句，下次怎么避免）
-
```

---

## [2026-12-03 下午] 步骤 −1：构建文档与参考实现（由文档作者完成，尚未在本机运行）

**做了什么**
- 读完课程的 Capstone 说明、Track 说明、公告、uv 与 Git 笔记、Session 2 示例代码，整理出 `docs/COURSE_FACTS.md`。
- 写出技术规范、18 个步骤文件、评估协议、提示词初版、4 个开发任务。
- 写了三个不依赖第三方库的参考模块（文本工具、风格诊断器、质量守卫）和 23 个 golden 用例。

**怎么做的**
- 课程事实逐条对照 PDF 原文。
- 外部接口的事实来自官方文档：arXiv API 手册、Claude Code 文档、OpenAI 定价页、GPTZero 文档；Semantic Scholar 的接口参数来自其规范的一份公开副本。
- 参考模块在文档作者的环境里实际运行。

**遇到的问题与纠正**
| 现象 | 根因 | 归类 | 怎么修的 | 回归测试 |
|---|---|---|---|---|
| `word_count("... 3.5% ...")` 把 `3.5` 数成两个词 | 分词正则不认识小数 | 我们的 bug | 正则里先匹配带小数点或千分位的数字 | `test_paragraphs_drop_headings_and_cite_keys_are_extracted` |
| "offer robust, scalable, and efficient solutions" 没被判为强三项并列 | 第一项多吞了前面的动词，最后一项多吞了后面的名词 | 我们的 bug | 改为判断紧邻逗号的三个词 | `test_triads` 新增两个用例 |
| 无法从构建环境向 Semantic Scholar 和 arXiv 发真实请求 | 该环境没有外网 | 环境 | 未解决：步骤 04 的第一件事就是真实探测并录夹具 | 无 |
| Semantic Scholar 官方文档页面抓取不到正文 | 页面内容由脚本渲染 | 外部服务 | 改读其 OpenAPI 规范的公开副本；标注为"待真实请求确认" | 无 |

**证据**
- `python reference/test_reference.py` → 23/23 通过（Linux，Python 3.13.18 与 3.10.12 各跑一次）。
- 对一段典型的 LLM 文风文本和一段人类论文风格文本试运行：前者每千词加权问题密度为 246.84，后者为 0；这只是两个手写样例，不能说明规则在真实数据上的区分能力。

**没有验证的事**（详见 `docs/BUILD_GUIDE.md` 第 6 节的表）
- 任何 LangChain / LangGraph / OpenAI / GPTZero / Semantic Scholar 的真实调用。
- Windows 与 Python 3.12 上的运行。
- 所有成本、耗时、阈值。

**花费**：0

**教训**
- 规则类代码一定要用真实句子试，凭想象写的正则会吞字。

---

## [2026-12-03 晚] 文档改版：MVP 版（由文档作者完成）

**做了什么**
- 按开发者当晚的决定重做构建文档：先做 MVP（步骤 00–12 加 09B）；下半场保留两条流程；模型自选；用个人 API；论文方向、评估题目、小组事项暂缓。
- 新增步骤 09B（humanizer 重写 agent）；质量守卫的参考实现增加"增量模式"。
- 决定记录新增 D-015 到 D-019，并更新了旧条目的状态。

**遇到的问题与纠正**
| 现象 | 根因 | 归类 | 怎么修的 | 回归测试 |
|---|---|---|---|---|
| 上一版把 humanizer 判为"只能当对照，因为它新增的细节没有出处" | 这个结论隐含的前提是重写者拿不到来源。开发者指出：把检索到的论文交给它，新增的细节就可以有出处 | 规范有误 | 把 humanizer 改为下半场的第二条正式流程（策略 H）：给重写 agent 证据工具，事后用代码和审计核对出处 | 无 |
| 原守卫要求修改前后的数字和引用完全相同，会把有出处的新增也拒掉 | 守卫只为"只改写不新增"的策略 O 设计 | 我们的 bug | 增加增量模式：原有的不能少；新增的引用键必须属于本次运行，新增的数字必须出现在同句所引来源的原文里；新增的带引用句子交给支持度审计 | 新增 6 个 golden 用例 |

**证据**
- `python reference/test_reference.py` → 29/29 通过（Linux，Python 3.13.18）。

**没有验证的事**
- 策略 H 本身没有运行过：上游 `SKILL.md` 的全文我没有读过（只核实了项目页面的说明），包装说明是初稿。
- H 能否降低 GPTZero 分数、成本是多少，都是未知数。

**教训**
- 评价一个方案之前，先把它依赖的前提写出来。上一版的结论错在把"没有来源"当成了 humanizer 的固有性质，其实那只是我们给不给它来源的问题。

---

<!-- 从这里往下由构建过程追加。第一条应是"步骤 00：准备"。 -->

## [2026-12-04 00:40] 步骤 01：项目骨架、自检命令、持续集成（夜间无人值守构建）

> 步骤 00 由开发者本人完成，DEVLOG 里没有它的条目。本机环境事实（由命令核实）：git 2.51.1.windows.1、uv 0.11.3、Claude Code 2.1.335、uv 管理的 CPython 3.12.13、Windows 11、PowerShell 5.1。仓库没有 Git 远端。

**做了什么**
- 在现有目录里建成 uv 打包项目（`src/papertrail/`），`requires-python = ">=3.12,<3.13"`、`.python-version = 3.12`，生成 `uv.lock`。
- 课程固定的七个版本全部按原值解析成功，无需改动：langchain 1.3.18、langchain-core 1.6.1、langchain-openai 1.6.0、langgraph 1.2.11、pydantic 2.13.5、python-dotenv 1.2.3、streamlit 1.66.1。uv 解析的其余版本：openai 3.63.0、httpx 0.29.0、langgraph-checkpoint 4.3.2、pyyaml 6.0.4、pypdf 7.2.0、textstat 0.7.13；开发依赖 pytest 9.2.0、ruff 0.17.6。
- `config.py`（路径由仓库根推导、`PAPERTRAIL_HOME` 可覆盖、三个模型角色、价格表、预算缺省值、User-Agent）、`config/prices.yaml`（按 SPEC §6 填入两个模型的价格）。
- `cli.py`（argparse，启动时把 stdout/stderr 设为 UTF-8；SPEC §11 的其余子命令先注册为占位，运行时以退出码 2 说明"由哪一步实现"）与 `doctor.py`（PASS/WARN/FAIL/INFO 四级，有 FAIL 退出码 1）。
- 测试：`tests/conftest.py` 让每个测试使用临时的 `PAPERTRAIL_HOME`、删除密钥环境变量、阻断非本机的网络连接与 DNS（`live` 标记除外）；`tests/test_smoke.py` 8 条。
- `README.md` 骨架、`.github/workflows/ci.yml`（ubuntu-latest 与 windows-latest；`uv python install` → `uv sync --locked` → ruff → pytest；checkout 与 setup-uv 按 uv 官方 GitHub 集成指南 2026-12-04 的写法固定到提交 SHA：checkout v7.0.1、setup-uv v9.0.0）。
- 按夜间指示把 `PaperTrail_构建文档_全文阅读版.md` 移出 Git 跟踪（f1d05ea）。

**怎么做的**
- `uv init --package --name papertrail --python 3.12 --vcs none --no-readme --no-workspace`，再手写 `pyproject.toml`：脚本入口 `papertrail = "papertrail.cli:main"`、ruff 行宽 110、pytest 的 `testpaths = ["tests"]` 与默认 `-m 'not live'`。
- `doctor` 检查：Python 3.12.x（FAIL）、七个固定版本（FAIL）、仓库是否在 OneDrive/Dropbox 等同步目录（WARN）、`runs/ cache/ ledger/` 可写（FAIL）、三个角色的模型名（INFO，模型名不是密钥）、`.env` 与所选提供方的密钥（缺失为 WARN，只显示"set/not set"）、`S2_API_KEY` 与 `GPTZERO_API_KEY`（INFO）。`--online`：OpenAI `GET /v1/models`（免费）、Semantic Scholar 检索 1 条、arXiv 检索 1 条；有 GPTZero 密钥时只对 API 主机发一个 GET（不提交文本、不扫描；当前无密钥，未执行）。

**遇到的问题与纠正**
| 现象 | 根因 | 归类 | 怎么修的 | 回归测试 |
|---|---|---|---|---|
| `papertrail run --brief x.yaml` 报 argparse 用法错误，而不是"尚未实现" | `argparse.REMAINDER` 不会吞掉以 `--` 开头的参数 | 库的用法 | 改用 `parse_known_args`，只有占位命令忽略未知参数，已实现的命令仍报错 | `test_planned_command_exits_non_zero` |
| `ruff check .` 对 `reference/` 报 25 个问题 | 冻结的参考实现不符合本项目的 lint 规则（长正则行、import 排序） | 工程取舍 | 在 ruff 配置里排除 `reference/`，不改参考文件（D-020） | 无 |
| `uv init` 把 Git 配置里的作者邮箱写进了 `pyproject.toml` | uv 的默认行为 | 环境 | 删除 `authors` 字段：仓库以后要公开，不放个人邮箱 | 无 |
| Git Bash 里 `python` 指向 Microsoft Store 的占位程序 | 本机没有全局 Python，uv 管理的解释器只在 `uv run` 里可用 | 环境 | 一律用 `uv run python …` | 无 |
| 第一次 `uv run pytest -q` 用时 75 秒，之后 0.18–0.29 秒 | 新建 `.venv` 后首次导入要编译字节码（可能还有杀毒软件扫描新文件）；`--durations` 显示单个测试都在 0.06 秒以内 | 环境 | 不需要修，如实记录 | 无 |

**证据**
- `uv sync` → `Resolved 86 packages`，退出码 0。
- `uv run papertrail doctor` → `14 pass, 0 warn, 0 fail, 6 info`，退出码 0；三个角色为 `openai:gpt-5.4-mini`、`openai:gpt-5.4-mini`、`openai:gpt-5.4-nano`（来自 `.env`）；`OPENAI_API_KEY set`，`S2_API_KEY`、`GPTZERO_API_KEY` 未设置。
- `uv run papertrail doctor --online` → `[PASS] online OpenAI HTTP 200`、`[WARN] online Semantic Scholar HTTP 429 (rate-limited shared pool; expected without a key)`、`[PASS] online arXiv HTTP 200`；`16 pass, 1 warn, 0 fail, 7 info`，退出码 0。
- `uv run pytest -q` → `8 passed`；`uv run ruff check .` → `All checks passed!`；`uv run ruff format --check .` → 全部已格式化。
- `uv run python reference/test_reference.py` → `29/29 passed`（第一次在 Windows + Python 3.12.13 上运行，全部通过，无需修改）。
- 干净检出（在仓库内被忽略的 `build/clean_checkout/`，见 D-022 第 11 条）：`git clone` → `uv sync --locked` 成功 → `doctor` 为 `12 pass, 2 warn, 0 fail`（`.env` 与 `OPENAI_API_KEY` 两个 WARN），退出码 0；同一克隆里 `ruff check .` 通过、`pytest -q` 8 passed。测完已删除该目录。
- 提交：f1d05ea（移出全文阅读版）、dd15be4（骨架、doctor、CI）。

**人工验收的结论**
- 未做（夜间无人值守）：打开 `pyproject.toml` 确认七个固定版本；推送后看 GitHub Actions 两个系统是否为绿色（当前没有远端，CI 从未运行）。

**花费**：本步骤 OpenAI 花费 $0（`doctor --online` 只调用免费的模型列表接口），累计 $0。

**与规范不一致之处 / 以后再说**
- 干净检出测试的位置改在仓库内（D-022）。
- `doctor` 多了一个 INFO 级别（用于可选密钥、模型名、其他包版本），步骤文件只列了 PASS/WARN/FAIL。
- 以后再说：Git 的 `core.autocrlf=true` 会在 Windows 检出时把 LF 换成 CRLF；目前测试不受影响。如果以后夹具需要逐字节一致，再考虑加 `.gitattributes`。

**教训**
- 占位命令也要用真实参数试一次，argparse 对"未知参数"的处理和直觉不同。

---

## [2026-12-04 00:55] 步骤 02：数据契约与运行存档（夜间无人值守构建）

**做了什么**
- `src/papertrail/text.py`：从 `reference/text_utils.py` 移植，函数名、常量名不变。参考的 4 个 golden 用例原样搬进 `tests/test_text.py` 并通过，又补了 9 条边界用例。修了参考实现的两个问题：全角引号和括号处不断句；CRLF 换行影响哈希。新增证据核对函数 `is_verbatim_quote`（D-025）。
- `src/papertrail/schemas.py`：
  - SPEC §4 的 20 个存档模型和全部校验规则；
  - 给 LLM 用的 18 个 Draft 模型，其中 9 个是顶层输出，对应 9 个结构化输出提示词，形状符合 OpenAI 严格结构化输出；
  - Draft → 存档模型的转换函数；
  - 跨对象规则（D-024）；
  - 任务文件加载器 `load_task` / `load_tasks`。
- `src/papertrail/store.py`：`RunStore`，包括生成 run_id 和建目录、原子写入（含 Windows 重试）、读回校验、线程安全的 JSONL 追加、`manifest.json`、阶段状态与跨进程复用检查、`versions/` 下只写一次、通用的 `path(*parts)`。
- `config.py` 新增 `TASKS_DIR`、`configured_models()`、`snapshot()`（manifest 用的非机密配置快照）。`cli.py` 删掉 `demo-run-dir` 占位命令，原因见"以后再说"。
- 测试从 8 条增加到 185 条：text 13、schemas 98、store 66。SPEC §4、§5 已同步（D-023、D-024、D-026）。

**怎么做的**
- 文本工具：先原样复制，跑通 golden 用例，再加新用例。修好新用例暴露的两个问题后，用一个临时差分脚本比较移植版和参考版的 9 个公开函数：在 20,000 个随机的 ASCII/弯引号字符串上 0 处不同。也就是说，除了有意的改动，行为没有变。
- 存档模型（Pydantic 2.13.5 的 v2 写法：`model_validator`、`field_validator`、`Annotated` 校验器）：
  - 禁止未知字段（`extra="forbid"`），赋值时也校验；`Block`、`Section`、`BlockDecision`、`DraftVersion` 不可变（`frozen=True`）。
  - 时间一律要求带时区，统一转成 UTC。
  - 必填文本不许为空或为占位词；可选文本里的占位词变成 `None`。
- Draft 模型：
  - 全部字段必填，可空的写成 `X | None`，不设默认值；
  - 没有自由形式的 dict 和 tuple，也不用长度、正则、数值范围这类 schema 关键字，范围检查写在 validator 里。
  - 测试逐个遍历它们的 `model_json_schema()`。出现以下任一情况就失败：默认值、禁用关键字、自由 dict、`additionalProperties` 不为 false、有属性不在 `required` 里。
  - 为了确认这个检查本身有效，也拿存档模型试了一遍，它确实报出了问题。
- 跨对象规则（D-024）：规则写成函数。Pydantic validator 从校验上下文 `ContractContext` 里取 brief 和证据集来调用它们；代码里直接构造的对象用 `check_claims` / `check_plan` / `check_ideas` 检查；报告取分数之前用 `reportable_scores` 把关。
- 存档（D-026）：
  - 临时文件建在目标的同一目录，写完 `fsync`，再 `os.replace`；遇到 `PermissionError` 重试 3 次，仍失败就报错。
  - 一个进程级的锁同时保护 JSONL 追加和 manifest 的"读-改-写"。
  - `stage_status` 里每个阶段存一个 `StageRecord`：输入哈希加上各输出文件的 SHA-256。`check_reuse` 只读磁盘，所以换一个进程也能判断。测试里真的起了一个子进程来验证。
- 任务加载器：把 YAML 拆成 `Brief` 和 `TaskMeta`。以下情况都报错：未知键；文件名与 `task_id` 不一致；所在目录与 `split` 不一致；`idea_given` 却没有 `given_idea`。`eval/tasks/BRIEF_TEMPLATE.yaml` 是模板，会被拒绝。测试只加载 `eval/tasks/dev/` 的 4 个文件，没有读 `heldout/`（该目录目前是空的）。

**最终模型清单与 SPEC 的出入**（SPEC §4 已同步，详见 D-023）
- 存档模型 20 个：SPEC 原有 17 个，新增 3 个（`StageRecord`、`TaskCategory`、`TaskMeta`）。
- 字段变化：
  - 新增 `NoveltyCheck.score`；
  - 新增 `AuditRecord.reason`、`checks`，`verdict` 的取值按审计类型限定；
  - `RunManifest.stage_status` 的值从字符串改为 `StageRecord`；`mode`、`status`、`models` 改用枚举；
  - `CallRecord.run_id` 和三个 token 计数可以为 `None`。
- 编号格式和若干形状规则写成了校验（D-023 第 6、7 条）。
- Draft 模型 18 个：SPEC 原来只说"另一套更小的模型"，没有列出来；现在 §4 有一张表，列出每个 Draft、对应的提示词和转换函数。

**从参考实现移植时改了什么**（D-025）
- `normalize_text` 先把 CRLF、CR 换成 LF。
- 句子边界加入全角引号与括号（U+FF02、U+FF07、U+FF08、U+FF09、U+FF3B、U+FF3D）；`et al.` 等缩写的续接判断加入全角的 （［，；：。
- 新增 `is_verbatim_quote`。
- 其余逻辑、函数名、常量名不变，`reference/` 没有改动。

**新增了哪些用例**
- text（9 条新增）：数字开头的句子、句末是引用标记、`et al.` 后接括号年份（含全角括号）、弯引号、全角引号、空串与纯空白、哈希对空白不敏感而对内容敏感（含 CRLF 与 U+00A0）、CRLF 分段、`is_verbatim_quote`。
- schemas（98 条，含参数化）：
  - 每个模型的 JSON 往返；
  - 占位词与 `None`、年份、带时区时间、未知字段、编号格式；
  - 步骤要求的三条防编造规则；
  - 想法的证据、mock 分数、版本哈希与不可变；
  - 段落块、审计记录、每个转换函数；
  - Draft schema 的严格性检查，以及"Draft 不含 id、哈希、时间戳、成本"；
  - 任务加载器。
- store（66 条，含参数化）：
  - run_id 与 slug，manifest 不含密钥；
  - 路径不能逃出运行目录，每个模型经存档往返；
  - 中文与特殊字符的 UTF-8 往返，LF 换行且不残留临时文件，BOM；
  - 写前校验与读回校验，`overwrite=False`，版本只写一次，修改链放在子目录；
  - 模拟 Windows 文件锁时的重试与放弃；
  - 多线程追加事件和账本，JSONL 坏行报错而不跳过，多线程并发更新阶段状态；
  - 输入哈希；可复用与不可复用的各种情况，包括真的子进程。

**遇到的问题与纠正**
| 现象 | 根因 | 归类 | 怎么修的 | 回归测试 |
|---|---|---|---|---|
| `He wrote ＂prices drift.＂ Then he stopped.` 被当成一句 | 参考实现的句子边界只认 ASCII 引号、括号和弯引号，不认全角的 | 我们的 bug（参考实现） | 边界的闭合与开引号集合加入全角引号和括号。`et al.` 后的续接判断同时加入 （［，；：，否则 `Smith et al. （2019）` 会被误断（D-025） | `test_full_width_quotes_are_treated_like_ascii_quotes`、`test_et_al_followed_by_a_parenthesised_year_does_not_end_the_sentence` |
| 同一段文字用 CRLF 和 LF 换行，`text_sha256` 不同 | `normalize_text` 只做 NFC 和 U+00A0 → 空格，不处理换行符 | 我们的 bug（参考实现） | 先把 CRLF、CR 换成 LF（D-025） | `test_hash_is_insensitive_to_whitespace_but_sensitive_to_content`、`test_crlf_paragraphs_split_like_lf_paragraphs` |
| 写进 `text.py` 和 `tests/test_text.py` 的 U+00A0 转义写法变成了看不见的真实 U+00A0 字符（3 处），`_PH` 的转义变成了真实的 U+E000 字符。测试照样通过，所以不显眼；是在列出文件里的非 ASCII 字符时才发现的 | 构建工具传参时把字符串里的"反斜杠 u + 4 位十六进制"转义解码成了字符，bash 单引号 heredoc 里也一样 | 环境 | 第一次用 `uv run python -c` 内联修改，被 shell 转义弄乱；改用脚本文件，以 `chr(92)` 拼出反斜杠，把 4 处改回转义写法。再列出所有新文件里的非 ASCII 字符确认：已没有 U+00A0 和 U+E000，剩下的都是有意写的弯引号、全角符号和测试里的中文 | 无（工具层问题，不影响代码行为） |
| `test_draft_version_hash_is_bound_to_its_text` 失败：替换引言一节后，摘要一节也不见了 | 测试用 `original[1:]` 构造新的节列表，把第 0 项（摘要）丢了 | 我们的 bug（测试） | 改为按下标替换引言那一项 | 该测试本身 |
| 测试辅助代码的三个错误：`_write_task` 用关键字参数改 YAML，写不出 `given_idea: null`；Draft 样例按下标取，样例顺序一变就取错；一处多余的 assert | 测试写法不对 | 我们的 bug（测试） | `_write_task` 改为显式的（原文, 新文）替换对；按类型取样例；删掉多余的 assert | 相关测试本身 |
| `ruff check .` 报 46 个问题，大多是 E501 行超长 | 新文件有行超过 110 字符 | 我们的 bug（格式） | `ruff format .` 解决了大部分；剩下 2 个超长 f-string（`store.py`）手工拆成先算变量、再拼接 | 无（ruff 本身就是检查） |
| 想验证带 `config.load_env()` 的人工验收命令，同时列出系统临时目录里的 pytest 文件夹，这条 PowerShell 命令被权限检查拒绝 | 推测是因为它会读取 `.env`（红线 1），又访问仓库外的目录 | 环境（权限） | 没有绕过。人工验收只给已验证的、不读 `.env` 的命令，并注明它的影响 | 无 |

**证据**
- 验收命令与关键输出：
  - `uv run pytest -q` → `185 passed in 6.48s`（smoke 8 + text 13 + schemas 98 + store 66）。
  - `uv run ruff check .` → `All checks passed!`
  - `uv run ruff format --check .` → `30 files already formatted`
  - `uv run python reference/test_reference.py` → `29/29 passed`；`git status` 显示 `reference/` 没有改动。
- 差分检查（临时脚本，在已忽略的 `build/scratch/` 里，已删除）：
  - 输出 `ascii/curly mismatches: 0`。
  - 有意改动的样例：CRLF 文本的哈希与参考版不同；全角引号样例，移植版断成两句，参考版是一句；`Smith et al. （2019） used data. Next.` 两版都断成两句，都没有在 `et al.` 处断开。
- 步骤要求的测试与对应的测试名：
  - 每个模型往返：`test_every_model_has_a_round_trip_sample`（样例覆盖每个模型类，新增模型没有样例就失败）、`test_every_model_round_trips_through_json`、`test_every_model_round_trips_through_the_archive`（后两个各 38 个参数）；
  - `literature_fact` 无证据：`test_literature_fact_without_evidence_fails`；
  - `observed_system_result` 无 `user_results`：`test_observed_system_result_needs_user_results_in_the_brief`；
  - 引用 `verbatim_ok=False` 的证据：`test_claim_citing_unverified_evidence_fails`；
  - 哈希：`test_hash_ignores_whitespace_noise_only`（golden）、`test_hash_is_insensitive_to_whitespace_but_sensitive_to_content`、`test_draft_version_hash_is_bound_to_its_text`；
  - UTF-8：`test_chinese_and_special_characters_survive_write_and_read`；
  - 可复用：`test_same_stage_and_same_input_hash_is_reusable`、`test_reuse_check_works_in_a_separate_process`。
- 人工验收命令的试运行：在 PowerShell 里把 `PAPERTRAIL_HOME` 指到 `build\scratch\pshome` 运行下面的命令，建出 `runs/20261203-164216-dev-01-8a08`，内有可读的 `manifest.json`、`brief.json`、`events.jsonl`。试运行目录已删除。
- 提交号：e8ac5fd（代码、SPEC、DECISIONS）；本条 DEVLOG 单独提交。
- 编排者复核（2026-12-04 01:35）：重跑 `uv run pytest -q` → `185 passed`；`uv run ruff check .` → `All checks passed!`；`uv run ruff format --check .` → `30 files already formatted`；`reference/test_reference.py` → `29/29 passed`。逐行对比了 `text.py` 与参考实现，差异只有 D-025 记录的三处。
- 编排者追加的改动：`pyproject.toml` 的 pytest 参数加 `--basetemp=build/pytest-tmp`，让测试临时目录留在仓库内被忽略的 `build/` 下（D-022 第 11 条；子代理指出原来落在系统临时目录）。改后重跑仍为 `185 passed`。注意：同一时间只能跑一个 pytest，因为每次运行开始时会清空该目录。
- 相关运行：无。只在临时目录里建过测试用的运行，都已删除或由 pytest 管理。

**人工验收的结论**
- 未做（夜间无人值守）。待做的一项：打开一个测试或演示生成的运行目录，随便点开两个 JSON，不看代码能不能看懂每个字段是什么？看不懂的字段名记下来，让 Claude Code 改名或加注释。
- 建议用这条命令在仓库的 `runs/` 下（已被 Git 忽略）建一个运行目录，它会打印目录路径：
  `uv run python -c "from papertrail.config import TASKS_DIR; from papertrail.schemas import load_task; from papertrail.store import RunStore; b, _ = load_task(TASKS_DIR / 'dev' / 'DEV-01.yaml'); r = RunStore.create(b); r.log_event('intake', 'start', 'Manual check of the archive layout'); print(r.root)"`
- 这条命令有三点要知道：
  - 不读 `.env`，所以 manifest 里的模型和预算是缺省值，除非环境变量里已经设了；
  - 目录里只有 `manifest.json`、`brief.json`、`events.jsonl`，因为后面的阶段还没有实现；
  - 带 `config.load_env()` 的版本没有验证过。
- 更完整的样例：pytest 的临时目录里，`test_every_model_round_trips_through_the_archive` 会给 38 个模型各写一个 `roundtrip/<模型名>.json`。（编排者补充：现在测试临时目录在仓库内的 `build/pytest-tmp/` 下。）

**花费**：本步骤 OpenAI 花费 $0（没有任何 API 调用；`uv run pytest` 由 conftest 阻断外网），累计 $0。

**与规范不一致之处 / 以后再说**
- 与规范不一致（都已同步 SPEC 并写入 DECISIONS）：
  - D-023：字段与约束的补充；
  - D-024：跨对象规则的实现方式；
  - D-025：`text.py` 的三处行为变化；
  - D-026：存档的实现选择。
  - 步骤文件里"可以做"的 `demo-run-dir` 没有做，见下一条。
- 以后再说：
  - `demo-run-dir`：步骤文件要它"用假数据建演示目录"。把假数据放进 `src/` 违反"假数据和 mock 只出现在 `tests/`"（红线 3），所以没做，CLI 里也删了占位命令。以后要做，可以回放真实运行的存档，或者把样例放在 `tests/` 里并明确标为测试数据。
  - 全角句末标点（．！？。）仍然不算句子结束（D-025）。
  - manifest 只记 Git 提交号，不记工作区有没有未提交的改动；需要时可以在 `store.git_commit` 旁边加一个 `git status --porcelain` 检查。
  - "Experiments 一节的 Claim 只能是 `planned_experiment` 或 `hypothesis`"是 SPEC §8 `plan` 节点的规则，不在 §4 的模型校验里，留给步骤 07 的 `plan` 节点（STEP_07 第 1 条已写明）。
  - pytest 的 `tmp_path` 在系统临时目录里（步骤 01 的 conftest 就是这样），和 D-022 第 11 条"不在仓库外增删文件"有出入。要严格遵守，可以在 pytest 配置里加 `--basetemp=build/pytest`；这一步没有改。

**教训**
- 不要往工具输入里直接写"反斜杠 u"转义，它会被解码成真实字符：看不见，测试也照样过。写完含特殊字符的文件，用脚本列一遍非 ASCII 字符。
- 切分文本这类规则代码，要拿真实会出现的边界输入（全角标点、Windows 换行）去试。golden 用例全过，不代表没有问题。
- 用 Pydantic 的校验上下文做跨对象规则时要记住：代码里已经构造好的实例不会按上下文重新校验，所以还需要显式的 `check_*` 函数。
