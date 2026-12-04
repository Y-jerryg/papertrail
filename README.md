# PaperTrail

PaperTrail is a research-paper drafting agent built for the NTU SC6117 Capstone (Track 5).

- **First half, the idea must be real:** it searches Semantic Scholar and arXiv for real papers, extracts
  evidence quotes that code checks against the retrieved abstracts, proposes and novelty-checks an idea,
  and writes a six-section draft (Abstract, Introduction, Related Work, Methodology, Experiments,
  Conclusion) whose citations all point to retrieved papers.
- **Second half, it should not read like an LLM:** a write → score → revise loop lowers the density of
  six style symptoms while guards make sure numbers, citations and claims survive every revision.
  Two strategies are available: **O** (targeted revision loop) and **H** (humanizer rewrite agent).
  GPTZero scores before and after revision are recorded with the exact text they belong to.

> Status: under construction (MVP, build steps 01–12 + 09B). Sections marked *(planned)* do not work yet.

## Quickstart

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you).

```powershell
uv sync
Copy-Item .env.example .env      # then put your own OPENAI_API_KEY into .env
uv run papertrail doctor          # checks Python, packages, folders and which keys are set
uv run papertrail run --brief eval/tasks/dev/DEV-01.yaml --mode quick --auto
uv run streamlit run app.py       # web UI (step 12)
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

## Running without an API key (replay) *(planned)*

Archived runs in `examples/runs/` can be replayed step by step in the UI without network access or keys.

## Repository map

| Path | What it holds |
|---|---|
| `src/papertrail/` | the package: config, schemas, run store, LLM gateway, tools, nodes, graph, CLI, UI |
| `tests/` | offline tests (no network, no keys, no API cost); `pytest -m live` runs the networked ones |
| `reference/` | verified reference implementations and golden tests that the package ports |
| `docs/` | spec, build steps, development log, decisions, blockers |
| `eval/` | development and held-out tasks, evaluation protocol, failure log |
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
