# 从这里开始（MVP 版）

这个文件夹是 PaperTrail 的构建套件，也就是项目仓库的初始内容。按 `docs/build/STEP_00_prepare.md` 的 C 节把压缩包 `PaperTrail_BuildKit.zip` 解到 `D:\Dev`，得到 `D:\Dev\papertrail`。

## 现在的目标

先做 MVP：步骤 00 到 12，加上 09B。做完后有一个能从题目跑到终稿的系统，下半场两条流程都能用，有界面，有 GPTZero 的人工打分记录。评估和课程交付（步骤 13–17）等你和小组商量之后再做。

## 怎么走

1. 自己做完 `docs/build/STEP_00_prepare.md`（约 1 小时）。
2. 在 `D:\Dev\papertrail` 启动 Claude Code，输入 `/step 01`。
3. 每完成一步：做该步骤的"人工验收"，然后输入 `/clear`，再输入下一步，顺序是 01、02、03、04、05、06、07、08、09、09B、10、11、12。
4. 每一步先读步骤文件开头的"为什么要做这一步"，再让 Claude Code 动手。

## 已经定下的事

| 事项 | 决定 |
|---|---|
| 开发方式 | 你一个人用 Claude Code 做 |
| 架构 | LangGraph 固定流程；文献检索和策略 H 的重写各是一个 agent |
| 下半场 | 两条流程都做：策略 O（定向修改循环）、策略 H（humanizer 重写 agent） |
| Experiments 一节 | 写计划，不写结果 |
| GPTZero | 网页人工扫描加截图 |
| 密钥与预算 | 用你个人的 API；课程的全队密钥先不动 |
| 模型 | 你自己选，步骤 03 之前定；通过环境变量配置 |
| 仓库 | 你自己的 GitHub 账号 |
| AI 使用说明 | 配置项，默认关闭 |
| 评估框架 | 保留 Q1–Q3 三个问题；五组对照 B0、v0、G、O、H |

还没定、等你和小组商量的事：论文方向、评估题目、最终交付用的密钥和模型、Teams.pdf、展示分工。开发时用 `eval/tasks/dev/` 里的 4 个任务当工作样例。

## 什么是验证过的，什么不是

- **验证过**：课程要求逐条对照了 PDF 和公告原文；`reference/` 里三个模块的 29 个 golden 用例在 Linux 的 Python 3.13 上跑通（上一版的 23 个另在 Python 3.10 上跑通），包括策略 H 要用的增量守卫；arXiv 接口参数、Claude Code 的安装与用法、humanizer 项目页面的说明均来自官方页面（2026-12-03）。
- **没有验证**：这套系统还没有在任何机器上运行过。策略 H 没有运行过，上游 `SKILL.md` 的全文我没有读过。所有成本、耗时、阈值都是估算或初值。LangChain / LangGraph 的具体写法以你机器上安装的版本和课程示例代码为准。完整清单在 `docs/BUILD_GUIDE.md` 第 6 节。

## 卡住了怎么办

先看该步骤文件末尾的"常见问题与最优处理"。还不行，把这五样东西发给我：哪个步骤；完整的命令和报错；`uv run papertrail doctor` 的输出；Claude Code 试过什么；DEVLOG 里相关的那一条。不要贴 `.env` 的内容。

## 文件一览

```
START_HERE.md              本文件
CLAUDE.md                  Claude Code 每次会话自动加载的规矩
.claude/settings.json      禁止 Claude Code 读取 .env；git push 前询问
.claude/skills/step/       自定义命令 /step NN
.env.example  .gitignore
docs/BUILD_GUIDE.md        总览、路线、工作方法、排错、这一版改了什么
docs/build/STEP_00…12、09B MVP 的十四个步骤
docs/build/STEP_13…17      评估与交付（暂缓）
docs/SPEC.md               技术规范
docs/PROMPTS_V1.md         系统内部提示词初版
docs/COURSE_FACTS.md       课程硬性要求
docs/DEVLOG.md  DECISIONS.md  BLOCKERS.md  TEAM_BRIEF.md
eval/PROTOCOL.md           评估方案（第二部分用）
eval/tasks/                4 个开发任务、留出任务模板
reference/                 已跑通的参考实现与 golden 用例
```
