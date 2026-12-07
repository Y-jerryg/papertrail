# 步骤 01：项目骨架、自检命令、持续集成

| 优先级 | 预计用时 | API 花费 | 前置 |
|---|---|---|---|
| P0 | 45–60 分钟 | 0 | 步骤 00 |

## 为什么要做这一步

课程评分方式是"评分者从干净检出执行 `uv sync` 和 `uv run`"。所以第一件事不是写功能，而是保证"任何人拿到仓库都能装起来、跑起来、知道哪里不对"。这一步同时给 Claude Code 准备好它最需要的东西：一组能返回通过或失败的命令。官方最佳实践的说法是，Claude 只有在能自己运行检查时才能自己闭环，否则你就成了它的测试套件。

三个产物各自的作用：

- **打包布局 + 锁文件**：`src/papertrail/` 里的代码被安装进虚拟环境，测试和界面都能 `import papertrail`；`uv.lock` 记录每个依赖的确切版本，别人装出来的环境和你一样。
- **`doctor` 命令**：一条命令回答"这台机器能不能跑"。演示当天、评分者机器上、队友机器上，出问题先跑它。
- **CI**：每次推送自动在 Linux 和 Windows 上装依赖、跑测试。它能抓住"只在我机器上能跑"的问题，尤其是编码和路径。

## 先读

`docs/SPEC.md` §3、§11、§13、§14；`CLAUDE.md`。

## 做什么

1. 在**现有目录**里初始化 uv 打包项目（目录非空，不要覆盖已有的 kit 文件）：包名 `papertrail`，`requires-python = ">=3.12,<3.13"`，`.python-version` 写 `3.12`。
2. 依赖。下面这些与课程示例环境共用的库**固定到课程锁文件里的版本**，这样课程示例代码就是可靠的用法参考：
   `langchain==1.3.18`、`langchain-core==1.6.1`、`langchain-openai==1.6.0`、`langgraph==1.2.11`、`pydantic==2.13.5`、`python-dotenv==1.2.3`、`streamlit==1.66.1`。
   其余由 uv 解析最新兼容版本：`httpx`、`pyyaml`、`pypdf`、`textstat`；开发依赖 `pytest`、`ruff`。
   所选模型如果不是 OpenAI 的，再 `uv add` 对应的 LangChain 集成包（例如 `langchain-anthropic`），版本由 uv 解析并记入 DEVLOG。这一项可以留到步骤 03 选定模型时再做。
   如果固定版本解析失败，改用兼容范围并在 DECISIONS 记录原因，不要悄悄换版本。
3. `pyproject.toml`：`[project.scripts] papertrail = "papertrail.cli:main"`；ruff 行宽 110；pytest 注册 `live` 标记且默认不运行带该标记的测试。
4. `src/papertrail/config.py`：路径常量（由仓库根目录推导）、模型名、价格表（含核对日期）、预算默认值。读 `.env` 用 `python-dotenv`，从仓库根目录定位而不是当前工作目录。
5. `src/papertrail/cli.py`：用标准库 `argparse`。本步骤只实现 `doctor`，其余子命令先注册为"尚未实现"并以非零码退出。CLI 启动时把标准输出重新配置为 UTF-8。
6. `doctor` 的检查项（每项输出 PASS / WARN / FAIL 和一句说明；有 FAIL 则退出码为 1）：
   - Python 版本是 3.12.x（FAIL）
   - 关键包的已安装版本与固定值一致（FAIL）
   - 仓库路径不在 OneDrive 等同步目录下（WARN）
   - `runs/`、`cache/`、`ledger/` 可写（FAIL）
   - `.env` 是否存在、`OPENAI_API_KEY` 是否设置（**缺失是 WARN 不是 FAIL**：没有密钥时回放模式仍可用；只显示"已设置/未设置"，不显示任何字符）
   - 可选密钥 `S2_API_KEY`、`GPTZERO_API_KEY` 是否设置（仅提示）
   - `--online`：OpenAI、Semantic Scholar、arXiv 是否可达（各发一个最轻的请求，显示 HTTP 状态码）；有 GPTZero 密钥时再测它
7. `tests/test_smoke.py`：包能导入；`doctor` 在没有 `.env` 的临时目录里以退出码 0 结束并给出 WARN。
8. `README.md`（英文）骨架：项目是什么、Quickstart（`uv sync` → 复制 `.env` → `uv run papertrail doctor` → `uv run streamlit run app.py`）、无密钥回放、目录地图。内容随后续步骤补全。
9. `.github/workflows/ci.yml`：`ubuntu-latest` 与 `windows-latest` 矩阵，`uv sync --locked` → `uv run ruff check .` → `uv run pytest -q`。安装 uv 的 Action 及其版本号以 uv 官方文档当前推荐为准，不要凭记忆写。

## 给 Claude Code 的提示词

```
/step 01
```

没有 `/step` 命令时用：`执行构建步骤 01：按 .claude/skills/step/SKILL.md 描述的流程，读 docs/build/STEP_01_skeleton.md 并实施。`

## 验收

```powershell
uv sync
uv run papertrail doctor
uv run papertrail doctor --online
uv run pytest -q
uv run ruff check .
uv run python reference/test_reference.py
```

期望：`doctor` 无 FAIL；`--online` 三个服务都有状态码；pytest 全过；ruff 无报错；参考实现 golden 用例全过（我在 Linux + Python 3.13 上跑过，这是第一次在你的 Windows + Python 3.12 上跑）。

干净检出测试：

```powershell
git clone . "$env:TEMP\papertrail_clean"
cd "$env:TEMP\papertrail_clean"
uv sync --locked
uv run papertrail doctor
cd D:\Dev\papertrail
```

期望：能装、能跑，`doctor` 对缺少 `.env` 只给 WARN。

## 人工验收

- 打开 `pyproject.toml`，确认七个固定版本都在。
- 推送后到 GitHub 的 Actions 页面看两个系统的任务是否都是绿色。

## 常见问题与最优处理

| 现象 | 根因 | 处理 |
|---|---|---|
| uv 选了 3.13 | 没有 `.python-version` 或 `requires-python` 太宽 | 两处都写死 3.12；`uv python install 3.12` |
| 固定版本解析冲突 | 某个未固定的包要求更新的核心库 | 先看冲突信息里是哪个包；优先调整那个包的版本，而不是动课程固定的七个 |
| `doctor --online` 显示 Semantic Scholar 429 | 无密钥共享池限流 | 这是预期内的情况，显示为 WARN 并说明原因 |
| Windows 上测试因编码失败 | 某处读写文件没写 `encoding="utf-8"` | 补上，并加一条包含非 ASCII 字符的读写测试 |
| CI 在 Windows 上失败、本地通过 | 路径分隔符或换行符 | 用 `pathlib`；文本比较前统一换行 |
| `reference/test_reference.py` 在 Windows 上失败 | 我没在 Windows 上验证过 | 这是真问题：按"出问题时"流程找根因并修复，把现象和修法写进 DEVLOG |

## 要记录什么

DEVLOG：实际安装的各库版本、`doctor` 的完整输出、CI 链接、任何与本文件不一致的地方。
