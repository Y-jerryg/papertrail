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
uv run streamlit run app.py       # web UI (planned, step 12)
```

`doctor` never prints key values; it only says whether each key is set.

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
