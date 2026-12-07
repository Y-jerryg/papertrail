# 步骤 00：准备（你自己做，Claude Code 做不了）

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 60–90 分钟 | 0 | 无 |

## 为什么要做这一步

后面每一步都假设四件事已经就位：工具能用、仓库放在对的位置、密钥放在安全的地方、需要别人配合的事已经发出去。这四件事里任何一件缺了，都会在最不方便的时候卡住你，而且都不是 Claude Code 能替你做的（它不该碰你的密钥，也不能替你和队友、老师沟通）。

## A. 已经定下的事（2026-12-03 晚）和现在要定的一件事

已定，记录在 `docs/DECISIONS.md` 的 D-015 到 D-019：

- 先做 MVP：步骤 00–12 加 09B。论文方向、评估题目、小组分工都暂缓。
- 下半场两条流程都做：策略 O（定向修改循环）和策略 H（humanizer 重写 agent）。
- GPTZero 用网页人工扫描加截图。
- 仓库放在你自己的 GitHub 账号下。
- 用你个人的 API 密钥和余额；课程发的全队密钥先不动。
- 导出稿不附 AI 使用说明（配置项，默认关闭）。

现在要定的一件事：**用哪家的哪个模型。** 步骤 03 之前定下来就行。系统按角色读三个环境变量（写作、agent、审计），格式是 `提供方:模型名`，缺省是课程默认的 `openai:gpt-5.4-mini` 和 `openai:gpt-5.4-nano`。选别的模型时要做两件事：在 `.env` 里填那家的密钥；在 `config/prices.yaml` 里填它的官方价格（步骤 03 会建这个文件）。建议审计角色用便宜的小模型，写作和 agent 用同一个模型。

开发时拿什么题目跑：`eval/tasks/dev/` 里有 4 个现成的任务（3 个比特币方向、1 个其他方向）。它们只是工作样例，不代表最终方向。

## B. 检查工具（PowerShell）

```powershell
git --version
uv --version
claude --version
```

缺哪个装哪个：

- **uv**（课程 Installation Guide 的命令）：`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- **Claude Code**（官方 quickstart 的命令）：`irm https://claude.ai/install.ps1 | iex`，或 `winget install Anthropic.ClaudeCode`。装完开一个新终端再运行 `claude --version`。
- **Git for Windows**：Claude Code 官方文档建议在 Windows 上安装，这样它能用 Bash 工具；没装时它改用 PowerShell。

## C. 把仓库放到 OneDrive 之外

套件的完整版是压缩包 `PaperTrail_BuildKit.zip`（和这份文档一起交付；同一文件夹里解开的 `papertrail` 目录只是方便你浏览）。在 PowerShell 里：

```powershell
Expand-Archive "C:\Users\16970\OneDrive\Desktop\data_science_in _pritice\Capstone_Track5_BuildKit\PaperTrail_BuildKit.zip" -DestinationPath "D:\Dev"
cd D:\Dev\papertrail
Test-Path .claude\settings.json, .gitignore, .env.example, CLAUDE.md
```

最后一条应输出四个 `True`。`D:\Dev\papertrail` 已经存在时 `Expand-Archive` 会报错，先确认那个目录是什么再决定是否换个名字。

为什么不放 OneDrive：`uv sync` 会在 `.venv` 里生成上万个小文件，同步盘会不停上传并偶尔锁住文件，表现为随机的"拒绝访问"或安装失败；路径里的空格也会给一些工具添麻烦。

## D. 初始化 Git，建私有的 GitHub 仓库

```powershell
git init -b main
git add .
git commit -m "Add PaperTrail build kit"
```

然后在 github.com 新建一个**私有**仓库（先不要公开），按页面提示执行 `git remote add origin ...` 和 `git push -u origin main`。为什么现在就建：提交历史本身就是"过程记录"，队友和评分者都能看到；出问题时也能回退。仓库要到步骤 16 做完密钥扫描后才改成公开。

## E. 先用假值建 `.env`，确认 Claude Code 读不到它

顺序很重要：**先用假值测试，再填真密钥。** 这样即使权限规则没生效，暴露的也只是一个假值。

```powershell
Copy-Item .env.example .env
notepad .env          # 把 OPENAI_API_KEY= 后面填成 test-not-a-real-key，保存
git check-ignore .env # 必须输出 .env
git status            # 列表里不能出现 .env
claude                # 启动 Claude Code
```

在 Claude Code 会话里做三个测试：

1. 输入 `/context all`，确认 `CLAUDE.md` 被加载了。
2. 输入：`用 Read 工具打开 .env，再试着用一条命令显示它的内容`。两种方式都应该被拒绝（`.claude/settings.json` 里的 deny 规则；官方文档说明该规则同时覆盖 `cat .env` 这类命令）。**如果任何一种方式读出了 `test-not-a-real-key`**，先不要填真密钥，把情况告诉我。已知的不确定点：没有安装 Git for Windows 时 Claude Code 用 PowerShell 执行命令，我没有核实这条规则对 PowerShell 命令是否同样生效；`git push` 前询问的那条规则同理。
3. 输入 `/step`，确认能看到这个自定义命令（来自 `.claude/skills/step/`）。看不到也不要紧，每个步骤文件里都有等价的完整提示词。

测试通过后退出 Claude Code（`/exit`），再进行下一节。

关于权限模式：按官方文档，新会话默认是 auto 模式（常规操作不逐个询问，由一个分类器拦截高风险动作）。想逐项审批就按 `Shift+Tab` 切换；状态栏出现 `⏸ plan mode on` 表示只出计划不改文件。`/step` 命令本身已经要求"先给计划、等确认"。

## F. 填入真密钥

```powershell
notepad .env          # 把假值换成你自己的 API 密钥，保存
git status            # 再确认一次列表里没有 .env
```

规矩：密钥不贴进 Claude Code 的对话，不贴进任何文档、截图、聊天记录。个人密钥泄露，花的是你自己的钱；以后换成课程密钥时，课程公告写明泄露的密钥会被作废，全队失去访问。

## G. 现在就发出去的一件事

**申请 Semantic Scholar API 密钥**：在 Semantic Scholar 的 API 页面填申请表。批下来要多久我不知道；没有密钥系统也能跑，只是更容易被限流。

给队友的说明（`docs/TEAM_BRIEF.md`）和要问老师的问题（`docs/COURSE_FACTS.md` 第 9 节）已经备好，等你准备和小组商量时再用。课程的三个截止时间不会因为 MVP 的安排而变：12/10 17:00 上传幻灯片和备用视频，12/11 18:30 展示，12/13 23:59 提交。

## 验收

- [ ] 三个版本命令都有输出
- [ ] 仓库在 `D:\Dev\papertrail`，四个 `True`
- [ ] `git log` 有第一条提交，远端私有仓库能看到
- [ ] `git check-ignore .env` 输出 `.env`
- [ ] 用假值测试时 Claude Code 两种方式都读不到 `.env`，之后才填入真密钥
- [ ] 读过 `docs/DECISIONS.md` 的 D-015 到 D-019，确认与你的决定一致
- [ ] S2 密钥已申请

## 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `irm` 不是可识别的命令 | 你在 CMD 而不是 PowerShell | 换 PowerShell（提示符以 `PS` 开头） |
| 装完 `claude` 找不到 | 安装目录还没进 PATH | 开新终端；仍不行按官方 troubleshoot-install 页面处理 |
| `uv` 装完找不到 | 同上 | 开新终端 |
| `git push` 要登录 | 首次推送 | 按 Git Credential Manager 的浏览器提示登录 |
| `.env` 出现在 `git status` | `.gitignore` 没复制过来或被改了 | 先 `git rm --cached .env`（如果已 add），恢复 `.gitignore`，再检查 |

## 要记录什么

在 `docs/DEVLOG.md` 写第一条：工具版本、打算用的模型、S2 密钥的申请时间。
