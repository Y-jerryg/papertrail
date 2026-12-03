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
