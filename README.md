# PaperTrail

PaperTrail is a research-paper drafting agent built for the NTU SC6117 Capstone (Track 5).

- **First half, the idea must be real:** it searches Semantic Scholar and arXiv for real papers, extracts
  evidence quotes that code checks against the retrieved abstracts, proposes and novelty-checks an idea,
  and writes a six-section draft (Abstract, Introduction, Related Work, Methodology, Experiments,
  Conclusion) whose citations all point to retrieved papers.
- **Second half, it should not read like an LLM:** a write → score → revise loop lowers the density of
  AI-style patterns while guards make sure numbers, citations and claims survive every revision. The
  default style rules (rule set v2) are the course's six symptoms plus nine rules taken literally from
  Wikipedia's "Signs of AI writing" list and four extra rules; "instead of" is added to Wikipedia's
  "not X but Y" list because the writer used it to dodge "rather than". Rule set v1 (the six symptoms
  only) stays available with `--lint-rules v1`.
  Two strategies are available: **O** (targeted revision loop) and **H** (humanizer rewrite agent).
  GPTZero scores before and after revision are recorded with the exact text they belong to.

> Status: MVP built (build steps 01–13, 09B–09D); the held-out evaluation and the deliverables
> (steps 14–17) are not done yet. Sections marked *(planned)* do not work yet.
>
> Dev-set results (4 tasks, style rule set v2, [`eval/results/dev/report.md`](eval/results/dev/report.md)):
> the style density D (lower is better) falls from 10.30 on the first drafts to 5.05 with strategy O and
> 5.73 with R (means); H gives 9.76 and the generic rewrite G 10.12. GPTZero rates every scanned text
> 100% AI: the first drafts, the O, H and R final versions and the plain baseline of two tasks (10 full
> texts) and the 12 sections of one task's first draft and O version.
>
> **Team members:** start with [`docs/README.md`](docs/README.md) (in Chinese). It points to the three documents you need.

## Quickstart

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you).

```powershell
uv sync
Copy-Item .env.example .env      # then put your own OPENAI_API_KEY into .env
uv run papertrail doctor          # checks Python, packages, folders and which keys are set
uv run papertrail run --brief eval/tasks/dev/DEV-01.yaml --mode quick --auto
uv run streamlit run app.py       # web UI (see "Web UI" below)
```

`doctor` never prints key values; it only says whether each key is set.

## Running the pipeline

One command runs the whole pipeline (a LangGraph state graph, `src/papertrail/graph.py`; the diagram is
`docs/architecture.mmd`): intake → scout → read → ideate → pick_idea → plan → draft → verify → revision loop
(strategy O or H) → finalize.

```powershell
# quick mode: 4-5 sources, 1 revision round; full mode: 6-12 sources, 2 rounds (strategy O)
uv run papertrail run --brief eval/tasks/dev/DEV-01.yaml --mode quick --auto
uv run papertrail run --brief eval/tasks/dev/DEV-02.yaml --mode full --auto --strategy H
uv run papertrail resume --run-id <run_id>    # continue a stopped or failed run; finished steps are reused
uv run papertrail budget                      # what was spent so far
```

| Option | Meaning |
|---|---|
| `--brief <file>` | a task file (`eval/tasks/dev/*.yaml`, format in `eval/tasks/BRIEF_TEMPLATE.yaml`) |
| `--mode quick\|full` | quick: 4–5 sources, 1 revision round, target ≤ 4 min and ≤ $0.35; full: 6–12 sources, 2 rounds, target ≤ 10 min and ≤ $0.60 |
| `--strategy O\|H` | revision loop: O = targeted edits of the linter's findings, H = humanizer rewrite agent (default: `PAPERTRAIL_STYLE_STRATEGY`, else O) |
| `--auto` | the --auto rule picks the idea (highest novelty score, never one judged "likely already done"). Without it the terminal asks, but only when it is interactive; otherwise the rule decides, so the command never hangs |
| `--run-id <id>` | continue an existing run made from the same brief and mode instead of starting a new one |
| `--max-rounds N` | at most N revision rounds (O: 1–5, H: 1–2) |

While it runs, the command prints one line when a step starts and one when it ends (time, cost, model calls,
cache hits, or "reused"). At the end it prints the per-step table, the totals, where the final draft is, why
the revision loop stopped, and the measured time and cost against the mode's targets. Exit codes: 0 done,
1 a step failed (the message names the step, the reason and the exact `resume` command), 2 unusable input or
no choice given, 130 stopped with Ctrl+C.

Everything a run produces stays in `runs/<run_id>/`: `events.jsonl` (one English sentence per event, the
basis of the UI and of replay), `calls.jsonl` (every model call with its cost), `manifest.json` (stage table),
`pipeline.json` (settings and attempts), the stage files (`sources.json`, `evidence.json`, `ideas.json`,
`idea.json`, `plan.json`, `draft.md`, `versions/v0.md`, `chains/<O|H>/…`) and the final outputs:

- `final.md`: the paper with the archive's citation markers `[@S01]` and the reference list;
- `final_numbered.md`: the same paper with numbered citations `[1]` in order of first appearance;
- `references.json`: the references, built by code from the retrieved metadata (no model involved);
- `report.json`: final version, chain, strategy, stop reason, per-step time and cost, totals, targets.

The stages can also be run one by one: `papertrail scout`, `ideate`, `draft`, `revise`, `scan` (see
`uv run papertrail --help`).

## Web UI

```powershell
uv run streamlit run app.py      # then open http://localhost:8501 (another port: add --server.port 8502)
```

The sidebar shows the name, then the paper that every page shows, then the four pages; the paper's ID is
also in the page address, so a refresh keeps it. With a paper selected, every page starts with the same
five-step strip (Brief, Papers & idea, First draft, Revision, Evaluation & export: each step done, in
progress, waiting for you, not started or failed), drawn as stations on a line, and one highlighted
sentence that says what comes next. Four pages:

- **Start**: without a paper, a picture of the five steps, **Open an example paper** (a finished example in
  one click) and the form (three example buttons fill it): research area, an optional idea of
  your own, the depth (quick or full, with what past papers of that depth took), how the draft is revised
  (targeted edits, humanizer agent or full rewrite) and whether PaperTrail or you pick the idea; then
  **Start drafting**. With a paper selected: its stages with their times while it is written, the idea cards
  with a **Use this idea** button when the paper waits for you, and the papers it rests on.
- **Draft & Revise**: a summary card, then four tabs. *Read & check sources*: the six sections of any version,
  citations as numbered links, and a **Show evidence** button per cited sentence (source, quote, whether the
  source supports it). *What changed*: the AI-style score per round and why each revision stopped, then
  versions side by side or inline with the kept and rejected edits and why. *AI-style score*: the six kinds
  of AI-style writing before and after. *Edit it yourself*: a hand edit of one paragraph through the same
  checks.
- **Evaluation**: GPTZero's AI probability of the whole paper before and after, the sections as bars with
  their word counts, and the scan wizard (one text at a time: copy the text, paste it into GPTZero by hand,
  type the three numbers, drop the screenshot); the baseline and reader-study results when they exist.
- **History & export**: every paper with its date, status, revision method, cost and time, with **Open**,
  **Replay** and **Download** on each row; downloads (`final.md`, `final_numbered.md`, any version) and the
  cost by step for the selected paper.

A paper started in the browser is the same pipeline as `papertrail run` (same archive, same costs; one paper
at a time per app). It keeps being written when you switch pages or refresh; the Start page follows it again.
Stopping the app (Ctrl+C in its terminal) stops the paper too; resume it later.
When a step fails, the page says which step, why and what to do next, and offers **Resume this paper**: the
paper goes on from where it stopped and every finished step is reused from the archive, so nothing is paid
twice (the same as `papertrail resume`).

### Without an API key: replay

Without `OPENAI_API_KEY` the app says so at the top, switches the buttons that write a paper off and offers
**Replay an example paper**; everything archived still works. `examples/runs/` holds four complete runs that
come with the repository: the four papers of the evaluation (DEV-01 to DEV-04), full mode, targeted edits
(strategy O) under style rule set v2. `20261210-061030-dev-01-a934` is the Bitcoin paper of the demo,
"Forecast accuracy versus tradable Bitcoin edge". Each was rebuilt from the caches without a model call, and
its first and final drafts are byte for byte those of the evaluation (`REBUILD_NOTE.md` in a run folder
says how). They are read-only in the app. On
**History & export**, press **Replay** on a paper's row (or pick one under **Replay a paper** and press
**Replay this paper**): its steps come back in their original order, at their original pace (long pauses
shortened) or faster, read from the run folder alone. A replay calls no model and costs nothing.

### Look

Colours, fonts and the hidden developer toolbar are set in `.streamlit/config.toml`; the stylesheet is
`src/papertrail/ui/theme.py` (presentation only). The fonts are served by the app itself from
`static/fonts/`, so the interface looks the same on every machine and needs no network for them.

### Passcode

Set `APP_PASSCODE` in `.env` and the app asks for it before showing anything (needed whenever the app can be
reached from other machines). The passcode is never displayed.

## Repository map

| Path | What it holds |
|---|---|
| `src/papertrail/` | the package: config, schemas, run store, LLM gateway, tools, nodes, graph, CLI, UI |
| `tests/` | offline tests (no network, no keys, no API cost); `pytest -m live` runs the networked ones |
| `reference/` | verified reference implementations and golden tests that the package ports |
| `docs/` | spec, build steps, development log, decisions, blockers |
| `eval/` | development and held-out tasks, evaluation protocol, failure log |
| `examples/runs/` | four complete example runs, DEV-01 to DEV-04 (read-only in the UI, replayable without a key) |
| `.streamlit/`, `static/fonts/` | the web interface's theme and its fonts (see `static/fonts/README.md`) |
| `runs/`, `cache/`, `ledger/` | run archives, HTTP/LLM caches and the cost ledger (all git-ignored) |

## Development

```powershell
uv run pytest -q          # offline test suite
uv run ruff check .       # lint
uv run ruff format .      # format
```

## Acknowledgements

Strategy H uses the writing guidance of [humanizer](https://github.com/blader/humanizer) by Siqi Chen
(blader), MIT licence. Its `SKILL.md` and `LICENSE` are kept unmodified in
`src/papertrail/prompts/third_party/humanizer/`, pinned to upstream commit
`a32f24407364c74c812b43c15926d638bee1e072` (main on 2026-11-19) and downloaded on 2026-12-04; the code checks
their SHA-256 before every use (`docs/DECISIONS.md` D-065).

The web interface uses IBM Plex Sans, IBM Plex Mono (IBM Corp.) and Literata (The Literata Project Authors),
all under the SIL Open Font License 1.1; the files and licence texts are in `static/fonts/`.
