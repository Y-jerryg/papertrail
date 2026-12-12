# PaperTrail

PaperTrail turns a research area into a six-section research proposal (Abstract, Introduction, Related Work,
Methodology, Experiments, Conclusion) that rests on real papers. It retrieves papers from Semantic Scholar and
arXiv, keeps only the evidence quotes that code finds word for word in their abstracts, proposes ideas and checks
each one for novelty, writes the draft, and checks every citation and number against the sources. It then
revises the wording to remove AI-style patterns; a revision is kept only if the numbers, citations and meaning
survive it.

Everything runs on your own machine, as a web app (Streamlit) and as a command-line tool. Each paper is saved
with its sources, quotes, versions and edit decisions, so it can be opened, replayed and exported later.
PaperTrail writes a study plan; it does not run the experiments it proposes.

Built for the NTU SC6117 Capstone, Track 5 ("Research Paper Writing — That Doesn't Read Like a Robot").

## Requirements

| What | Needed for | Notes |
| --- | --- | --- |
| Windows, macOS or Linux | everything | GitHub Actions tests every push on Ubuntu and Windows |
| [uv](https://docs.astral.sh/uv/) | installing and running | uv installs Python 3.12 by itself |
| Internet access | writing a new paper | the model API, Semantic Scholar and arXiv |
| OpenAI API key (`OPENAI_API_KEY`) | writing a new paper | not needed to open or replay the four example papers |
| Semantic Scholar API key (`S2_API_KEY`) | optional | without it Semantic Scholar often answers HTTP 429, and PaperTrail searches arXiv instead |
| GPTZero API key (`GPTZERO_API_KEY`) | optional | API scans from the command line (`papertrail scan api`); without it, you scan in GPTZero yourself and type the numbers into the app |

Cost: each of the four example papers cost $0.10 to $0.13 in model fees and 164 to 182 seconds of model time
when it was first written at full depth. The budget caps in `.env` stop a paper before it spends more than you
allow.

## Install from a clean checkout

```bash
git clone https://github.com/Y-jerryg/papertrail.git
cd papertrail
uv sync
```

Create your settings file from the template, then put your own key into it:

```bash
# Windows PowerShell
Copy-Item .env.example .env
# macOS or Linux
cp .env.example .env
```

Check the setup:

```bash
uv run papertrail doctor            # Python, packages, folders and which keys are set
uv run papertrail doctor --online   # also checks that OpenAI, Semantic Scholar and arXiv answer
```

`doctor` never prints a key; it only says whether each key is set. `.env` is git-ignored: never commit it.

## Configure keys and models (.env)

| Variable | Default | What it does |
| --- | --- | --- |
| `OPENAI_API_KEY` | empty | key for the model API; required to write papers |
| `PAPERTRAIL_WRITER_MODEL` | `openai:gpt-5.4-mini` | writes the drafts and the revisions |
| `PAPERTRAIL_AGENT_MODEL` | `openai:gpt-5.4-mini` | runs the tool-calling agents (paper search, humanizer agent) |
| `PAPERTRAIL_JUDGE_MODEL` | `openai:gpt-5.4-nano` | judges citation support and meaning in the audits |
| `PAPERTRAIL_STYLE_STRATEGY` | `O` | default revision method: `O` targeted edits, `H` humanizer agent, `R` full rewrite |
| `PAPERTRAIL_RUN_BUDGET_USD` | `0.60` | spending cap per paper |
| `PAPERTRAIL_TOTAL_BUDGET_USD` | `10.00` | spending cap over all papers |
| `S2_API_KEY` | empty | Semantic Scholar key (optional) |
| `GPTZERO_API_KEY` | empty | GPTZero key (optional) |
| `PAPERTRAIL_CONTACT` | empty | contact shown in the User-Agent of literature requests, e.g. your email |
| `PAPERTRAIL_AI_STATEMENT` | `0` | `1` appends an AI-use statement to exported drafts |
| `APP_PASSCODE` | empty | passcode the web app asks for; set it before other machines can reach the app |

Models are written as `provider:model`. Every model you name needs a price entry in `config/prices.yaml`,
because the budget caps are computed from it; `doctor` reports a missing entry.

## Run the app and make a first paper

```bash
uv run streamlit run app.py      # then open http://localhost:8501 (another port: add --server.port 8502)
```

Without a key, open a finished paper first. The banner at the top offers **Replay an example paper**, or go to
**History & export** and press **Replay** on a paper's row. The four example papers (DEV-01 to DEV-04) come with
the repository; DEV-01, "Forecast accuracy versus tradable Bitcoin edge", is the paper we demonstrated. A replay
calls no model and costs nothing.

With a key, write a new paper:

1. **Start**: type a research area or press an example button, add your own idea if you have one, choose the
   depth (quick: 4 to 5 sources and 1 revision round; full: 6 to 12 sources and 2 rounds) and who picks the
   idea, then press **Start drafting**.
2. When the paper waits for you, read the idea cards and press **Use this idea** on one, or let PaperTrail pick.
3. **Draft & Revise**: open **Show evidence** on any cited sentence to see its source and quote, see what each
   revision round changed and why each edit was kept or rejected, and use **Edit it yourself** for the last
   pass. That page shows where the checker found AI-style writing, and your edit goes through the same checks
   as the automatic ones.
4. **Evaluation**: GPTZero's scores for the first draft and the revision. On this page you scan a text yourself:
   paste it into GPTZero, type in the three numbers and add the screenshot. Scores through the GPTZero API come
   from the command line (`papertrail scan api`, below).
5. **History & export**: download `final.md`, or `final_numbered.md` with numbered references.

If a step fails, the page names the step and the reason and offers **Resume this paper**: finished steps are
reused, so nothing is paid twice. Stopping the app stops the paper; resume it later.

The command line runs the same pipeline:

```bash
uv run papertrail run --brief eval/tasks/dev/DEV-01.yaml --mode full --auto
uv run papertrail resume --run-id <run_id>
uv run papertrail budget
uv run papertrail scan api --run-id <run_id>     # GPTZero scores through the API (needs GPTZERO_API_KEY)
```

Each paper is saved in `runs/<run_id>/`: `final.md` (citation markers and reference list), `final_numbered.md`
(numbered citations), `references.json` (built by code from the retrieved metadata), `report.json` (stop reason,
time and cost of each step) and `events.jsonl` (the record that replay reads).

## Run the tests

```bash
uv run pytest -q          # offline test suite: no network, no keys, no API cost
uv run ruff check .       # lint
```

`uv run pytest -m live` runs the few tests that need network access or real keys. GitHub Actions runs the lint
and the offline tests on Ubuntu and Windows for every push (`.github/workflows/ci.yml`).

## Repository layout

| Path | What it holds |
| --- | --- |
| `app.py` | entry point of the web app |
| `src/papertrail/` | the package: pipeline graph (`graph.py`), stages (`nodes/`), tools (`tools/`), agents (`agents/`), prompts (`prompts/`), web app (`ui/`), command line (`cli.py`) |
| `tests/` | offline tests and their fixtures |
| `examples/runs/` | the four example papers, replayable without a key |
| `eval/tasks/dev/` | the four example briefs (DEV-01 to DEV-04) behind the Start page's example buttons |
| `eval/human_refs/` | paragraphs from published papers (CC BY), used as writing examples by the full rewrite and for GPTZero reference scans |
| `config/prices.yaml` | model prices used by the budget caps |
| `docs/architecture.mmd` | the pipeline diagram, generated from the graph |
| `.streamlit/`, `static/fonts/` | the web app's theme and its fonts (SIL Open Font License) |
| `runs/`, `cache/`, `ledger/` | your papers, cached answers and the cost ledger; created at run time and git-ignored |

## Costs, caching and troubleshooting

- **Spending caps.** Every model call goes through one gateway that checks the per-paper and total caps before
  it calls, and writes each call's cost to the ledger. `uv run papertrail budget` shows what was spent.
- **Cache.** Model answers and literature results are cached on disk in `cache/`. Running the same brief again
  reuses them and costs nothing; such a paper shows "from the cache", with the cost and time of its first
  writing.
- **Semantic Scholar answers HTTP 429.** It rate-limits requests without a key. Set `S2_API_KEY`, or let
  PaperTrail continue with arXiv, which it does by itself.
- **A step failed.** The page and the command line name the step and the reason; press **Resume this paper** or
  run `uv run papertrail resume --run-id <run_id>`.
- **Port 8501 is busy.** Start the app with `--server.port 8502`.
- **The app should be reachable from other machines.** Set `APP_PASSCODE` in `.env` first.

## Acknowledgements

The humanizer agent uses the writing guidance of [humanizer](https://github.com/blader/humanizer) by Siqi Chen
(MIT licence), kept unmodified in `src/papertrail/prompts/third_party/humanizer/`, pinned to upstream commit
`a32f24407364c74c812b43c15926d638bee1e072`; the code checks its SHA-256 before every use.

The web interface uses IBM Plex Sans, IBM Plex Mono (IBM Corp.) and Literata (The Literata Project Authors), all
under the SIL Open Font License 1.1; the files and licence texts are in `static/fonts/`.
