# 课程硬性要求（COURSE_FACTS）

> 全部内容于 2026-12-03 对照课程原文核对：`Capstone_Project_Spec_v2.pdf`、`Capstone_Project_Tracks_v2.pdf`、`announcements.txt`、`uv_Notes.pdf`、`Git_Notes.pdf`、`Installation Guide.pdf`。
> 英文引号里的是原文。课程之后发布的新公告优先于本文件，发现变化要改这里并记 DECISIONS。

## 1. 时间（新加坡时间）

| 时间 | 事项 |
|---|---|
| 12/3（周四）23:59 | 个人：Quiz Practice 截止 |
| 12/4（周五）18:30 | Session 4；公告提到 "the Session 4 check-in"，形式未说明 |
| 12/5（周六）14:00 | Session 5 + Quiz（占总成绩 30%，考 Session 1–3） |
| 12/9（周三）23:59 | 个人：Kaggle 作业截止 |
| **12/10（周四）17:00** | 上传 `Presentation_GroupNN.pptx` 或 `.pdf`，以及 `Presentation_GroupNN.mp4`（备用演示视频，最长 4 分钟） |
| **12/11（周五）18:30** | Session 6，LT25，现场展示，每队 15 分钟 |
| **12/13（周日）23:59** | 最终提交 `GroupNN.zip`；课程体验问卷同日截止（Capstone 加 1 分，反馈具体可行加 3 分） |

Capstone 占总成绩 40%。

## 2. 文件名规则

"NN is always two digits... Capitalisation must match exactly. Non-conforming filenames lose marks." 例：`Presentation_Group01.pptx`、`Group01.zip`。

`GroupNN.zip` 内**恰好**这些文件：

| 文件 | 要求 |
|---|---|
| `Readme.pdf` | 安装说明、依赖、如何在本地运行 |
| `Slide.pdf` 或 `Slide.pptx` | 最终幻灯片，"the same deck presented on 11 Dec" |
| `Video.mp4` | 演示视频，最长 5 分钟，"a pure demo of the system in use, no slides" |
| `Documentation.pdf` | 详细文档，最多 15 页 |
| `Evaluation.pdf` | 评估报告 |
| `Teams.pdf` | "Individual responsibilities, contribution percentages, specific tasks completed, collaboration dynamics." |

## 3. 可复现性与密钥

- "the repository must be public and include a uv.lock. Graders run your app with uv sync and uv run from a clean checkout. No API keys in Git."
- "your system must run locally from the README. If you use a cloud service, give one line on why it couldn't run locally."
- 每队一个 OpenAI 密钥："Each team has a total budget of USD 16 for the whole project, so please test with small inputs and cheaper models first." "A leaked key gets invalidated, and your team would lose access." 密钥放 `.env`，`.env` 写进 `.gitignore`。
- 课程统一 Python 3.12 + `uv`；uv 笔记说带 `src/` 的打包布局 "is the better layout for real libraries and for the capstone"；"Prefer uv run for coursework and the capstone."

## 4. 现场展示（12/11）

| 环节 | 时间 |
|---|---|
| Objective、"follow one request"、architecture | 3 分钟 |
| Live demo（必要时放备用视频） | 4 分钟 |
| Results against the baseline, failures, lessons | 2 分钟 |
| Q&A | 5 分钟 |
| 换队 | 1 分钟 |

- "Timings are hard stops."
- 第一页必须有：组号、成员及学号、公开的 GitHub 链接、demo 链接。"Check that the links actually open."
- "Follow one request (required slide)"：用一个真实请求从头走到尾，每一步用大白话说它做什么，产品名用小字放下面。
- 架构图 "at most about 7 boxes, each labelled by its job"。
- 现场演示："the user journey first, then the core task end to end on realistic input, including one hard case."
- Q&A："expect to be asked to run a request of the instructor's choosing on your live system"。
- "Teams that present only successes score poorly."
- 现场卡住约 60 秒就切备用视频，"There is no penalty for switching." 慢任务可以上台前先跑好展示结果。
- "Every member must speak during the presentation or Q&A." 演示由一到两人操作。缺席需要正式 MC，缺席者要录视频。

## 5. Documentation.pdf 的 9 节（最多 15 页）

1. Team information：组号、成员与贡献、公开 GitHub 链接、demo 链接
2. Problem statement：用户、任务、现有方案为何不够
3. System architecture：设计、组件、数据流
4. Tool specification：一张表，列为 name、input、output、purpose、what it does not do、failure mode
5. Technical stack：用了什么技术、为什么
6. Features and capabilities, with implementation insights
7. Challenges and limitations：失败模式、边界情况、缓解措施
8. References：参考的论文、文章、仓库，以及各自的贡献
9. Conclusion：成果、教训、未来工作

## 6. Evaluation.pdf 的必备内容

1. "What you measured and why that metric"
2. "How the evaluation set was built, and why it is not rigged in your favour"
3. "Results against the baseline (plain ChatGPT/Claude with the same prompt), with a per-category breakdown"
4. "At least 10 failure cases analysed individually: what went wrong and why"
5. "What you would measure with more time"

"Do not tune on your evaluation set and then report the score. If you used it for development, say so and report a held-out result as well. Honesty here is graded; inflated numbers cost more marks than low ones."

Track 5 的最低评估要求："GPTZero score before and after revision, with proof, plus a human study with at least 3 readers"。

## 7. Track 5 原文要点

- 一句话："the system writes a research paper draft grounded in real published papers, then rewrites it until it no longer sounds like AI, and you show it with a GPTZero score."
- **Half 1**："the idea must be real. Ground it in actual published work. Search your target venue (e.g. NeurIPS, ICML, ACL, CVPR) on Semantic Scholar or arXiv, understand what already exists, and generate an idea that builds on or diverges from it in a way you can defend. You do not need to run the full experiment." 初稿必须包含 Abstract、Introduction、Related Work、Methodology、Experiments、Conclusion。
- **Half 2**：六个症状及原文例子：

| Symptom | Example |
|---|---|
| Empty scaffolding | "In today's rapidly evolving landscape of artificial intelligence…" |
| Hedge stacking | "This may potentially suggest that it could possibly be the case that…" |
| The rule of three, forever | "robust, scalable, and efficient" — every single sentence |
| Promotional adjectives | "a groundbreaking, transformative paradigm shift" |
| Symmetrical paragraphs | Every paragraph exactly four sentences |
| Contentless transitions | "Furthermore, it is important to note that…" |

- **必须交付**：
  1. "A write → score → revise loop... Show the score improving across iterations."
  2. "GPTZero score (required): report the overall AI probability and the per-section breakdown, before and after revision. Keep screenshots or the GPTZero API output as proof in Evaluation.pdf."
  3. "A human study: at least 3 readers see mixed real and generated paragraphs and guess which is which. Report the accuracy honestly."
  4. "Before/after examples: the same content, dry version and revised version, side by side."
  5. 可选：自己的检测器（文体特征、分类器或 LLM 评审），与 GPTZero 对比。
- "No gaming the score: a drop caused by worse text (broken grammar, random typos, nonsense words) does not count. Check readability as well."
- "Telling the model 'write like a human' usually helps a little and then plateaus. Measure it, show the plateau, and go further."
- 参考资料：AI-Scientist、AI-Scientist-v2、Wikipedia's Signs of AI writing、GPTZero。

## 8. 评分

| 类别 | 权重 | 看什么 |
|---|---|---|
| Problem solving | 35% | 核心能力是否真的为用户解决了问题 |
| Engineering quality | 20% | 代码整洁、工具设计、可靠性、能从干净检出运行 |
| Evaluation quality | 15% | 证据的严谨与诚实、失败分析的深度 |
| User interface design | 15% | "UX-first; usability matters more than aesthetics" |
| Documentation | 8% | README、代码注释、系统文档的清晰度 |
| Presentation | 7% | 演示质量、叙事、问答 |

"Peer review near submission. Individual marks may be adjusted so that contribution is fairly reflected."

课程给的建议："Build the simplest version that does the core job end to end, then improve it"；"Write your evaluation set before you write the system"；"Document as you build; use version control with meaningful commits"；不要 "Over-engineer before the basics work"；不要 "Let the LLM do arithmetic that a tool should do"。

## 9. 课程没有说清、需要向老师确认的事

1. 用 Claude Code 等工具辅助开发是否有限制；开发调试是否必须只用课程发的密钥。
2. "demo link" 指可在线访问的部署，还是演示视频链接也可以。
3. Experiments 一节写"计划的实验"而没有实际结果是否符合预期（原文说 "You do not need to run the full experiment"）。
4. 基线 "plain ChatGPT/Claude with the same prompt" 用同一模型的 API 单次调用来实现是否可接受。
5. GPTZero 用网页版人工扫描加截图作为证据是否可接受（原文允许 "screenshots or the GPTZero API output"），课程是否提供 GPTZero 额度。
6. 对论文长度是否有期望。
7. 一人完成主要开发时，Teams.pdf 如实填写贡献比例会如何影响同伴互评。
