# Detector probes (build step 09D)

The question: is there any way of producing a paragraph that moves GPTZero while the paragraph still says
what the draft says? The step and its rules are in `docs/build/STEP_09D_detector_probe.md`; expectations and
results, level by level, are in `eval/results/LAB_NOTEBOOK.md`. Everything here is paragraph-level and was
made on the dev set only.

## The three probe paragraphs

Fixed on 2026-12-08, before any detector score of them was seen, and not exchanged afterwards (the one
allowed reason, a v0 paragraph that scans below 0.9 on its own, would be recorded in the `history` of
`paragraphs.json`). All three are v0 paragraphs of the dev-set system runs of experiment E3, between 120 and
200 words of scan text. They were chosen to differ in what a rewrite has to keep:

| id | task | run | paragraph | words | what it carries |
|---|---|---|---|---|---|
| P-A | DEV-01 | `20261207-162355-dev-01-8e63` | `related_work-p2` | 158 | two citations of one source and a number (65.23%) |
| P-B | DEV-01 | `20261207-162355-dev-01-8e63` | `introduction-p2` | 149 | an argument, no citation and no number |
| P-C | DEV-02 | `20261207-162649-dev-02-8aad` | `methodology-p2` | 124 | planned work ("will be constructed"), three sources cited |

P-B was first meant to come from DEV-04, but no Introduction paragraph of DEV-04 or DEV-03 has 120 words
(they have 55 to 110), so it is a second paragraph of DEV-01, taken for the contrast with P-A.

`paragraphs.json` holds the texts with their citation markers, the run's protected terms and the claim cards
of strategy R (chain `R-w`, anchored on v0), so that the checks do not depend on `runs/`, which is not in Git.
`sources/P-*.txt` are the same texts as plain files.

## What is measured

- GPTZero through the official API, one scan per text, scan text rule `scan_text@v1` (citation markers
  removed). Raw answers: `eval/gptzero/probe/raw/`. A text is never scanned twice (the tool refuses a text
  whose hash is already registered), and the tool refuses to pass 10,000 probe words in total (8,000
  during stage A; raised by the user on 2026-12-08).
- Two open detectors on this machine (`desklib/ai-text-detector-academic-v1.01` and
  `desklib/ai-text-detector-v1.01`, MIT, pinned revisions in `src/papertrail/config.py`). They need the
  optional dependency group: `uv sync --group detector`. The weights (about 1.7 GB each) are downloaded into
  the Hugging Face cache, which must be named by an environment variable (`HF_HOME`, or `HF_HUB_CACHE` /
  `HUGGINGFACE_HUB_CACHE` for the hub folder itself) and must lie outside the repository, for example
  `$env:HF_HOME = 'D:\hf-cache'` in PowerShell or a line `HF_HOME=...` in `.env`. The path is read from the
  environment only; the tool refuses to download when none of the variables is set. Level R1 found that
  neither detector qualifies on our paragraphs (`local_detector_auc.md`), so their scores are reported but
  rank nothing. Over the 31 probes their scores do not follow GPTZero's either: Spearman rank
  correlation 0.27 and 0.09 (`uv run python scripts/probe_rank_correlation.py`).
- For every probe text: the revision loop's own deterministic checks against the source paragraph (strict
  quality guard, per-sentence citation checks, the six-word copy check against the human example
  paragraphs), the content audit where a level runs it, our style density D and the Flesch-Kincaid grade.

A probe counts as "moved" only when GPTZero's `ai` is at most 0.50 or its predicted class is not `ai`, and
every check passed, and the audit passed, and its readability condition holds (for the probes of stage A:
a Flesch-Kincaid grade within 2 of the source paragraph either way; for probes registered later, see
"Levels added after results were seen");
a person then reads it for broken sentences. A method moved when that holds on at least two of the three
paragraphs. A drop bought with worse or different content does not count, and no check was loosened to get
one.

## Levels added after results were seen

B4, RC (rewrites made by hand in a chat assistant's own interface, method `chat_rewrite`) and R7 (the
same request through the API, method `api_rewrite`) are not in the step file's original plan. Each
was added after earlier results had been seen; they are defined in section 10 of the step file and
their results are exploratory. From 2026-12-08 the readability condition for newly registered probes
is one-sided (a grade at most 2 above the source; lower is not worse). A probe registered from then on
records the rule in its `readability_rule` field; the 28 probes registered before the change have no
such field and keep the two-sided rule. The loop's own readability guard (a grade shift of at most 3,
either way) is one of the deterministic checks and is unchanged. For R7 the verdict is reported per
prompt and model (`uv run papertrail probe best`); the pooled `api_rewrite` row of the table is not it.

## The base model

`ollama:llama3:text` (Llama 3 8B, the base build, 4-bit) on this machine, raw mode (no chat template),
temperature 1.0, top_p 0.95, with Ollama's top-k cut and repeat penalty switched off. It is given the opening
of a document, not an instruction: the paper's title, an anonymous author line, two human-written reference
paragraphs from `eval/human_refs/calib` as the text so far, the target section's heading and the first words
of the paragraph. Seeds are derived from the level, the paragraph and the attempt number. With the model
loaded, the same request gives the same text; the first request after a cold load was seen to differ, so a
rerun is reproduced from the gateway's disk cache and from `generation/`, where every sample is kept.

## What came out (2026-12-08; details in the lab notebook)

- The three v0 paragraphs scan as AI 1.000. Nine free continuations by the base model (B1) all scan as
  human (AI at most 0.016) and keep none of the content.
- With the author's notes in front of it (B2, B3) the base model keeps much of the content, but no text
  passed both the checks and the content audit, and GPTZero's verdict came back towards AI the closer a
  text followed its notes: all three paragraphs of the rerun that picks the closest candidate scan as
  AI 1.000.
- A further level added after those results, outside the step file's decision table (B4: the first words
  of every sentence given by code, a judge model checking each candidate sentence against its note), keeps
  the content better (one paragraph passed the audit) and scans as AI 1.000 on all three paragraphs.
- An instruction model at temperature 1.3 (R3) scans as AI 1.000 on all three.
- A rewrite of P-A made in the ChatGPT chat interface from a one-line prompt (probe `R5-PA-01`, method
  `chat_rewrite`) is classed as mixed (AI 0.004, mixed 0.996) and passed the audit, but it replaced
  three protected terms, so it does not count either. This probe was first registered as a rewrite by
  a person; that was wrong and was corrected on 2026-12-08 (`docs/DECISIONS.md` D-112). Its id keeps
  the old level name because the raw detector answers are filed under it. A rewrite by a person (R5)
  has not been made.
- The same request through the API (R7, reduced by the user to one last attempt, "R7-lite":
  `gpt-6-sol` at high reasoning effort, the user's sentence plus one line that names the terms, numbers
  and citation markers to keep, one sample per paragraph) scans as AI 1.000 on all three paragraphs
  (subclass pure_ai). All three kept every term, number and marker; P-A passed the checks and the
  audit, P-B failed the readability guard and the audit, P-C failed the audit. It differs from the
  chat-interface sample in three ways at once (API, the keep line, one sample each), so it neither
  confirms nor refutes that sample. The four further chat samples and the 18-cell table of the R7 plan
  were dropped by the user (`docs/DECISIONS.md` D-115).
- No method moved by the definition above. The two texts that passed both the checks and the audit
  (`B4-PA-01`, `R7-PA-01`) scan as AI 1.000; no text that GPTZero did not class as AI passed both.
  The step ended here on the user's rule: no further level, no new strategy, and the default
  strategy stays where the selection rule of `eval/PREREGISTRATION.md` points (O).

## Files

- `paragraphs.json`, `sources/`: the fixed paragraphs.
- `probes/<id>.json` and `.txt`: one probe each (id = level, paragraph, running number).
- `generation/<level>/<paragraph>.json`: every sample a generating level produced, usable or not
  (`B1` plain continuation, `B2` a paragraph from the author's notes, `B3` sentence by sentence with the
  first passing candidate of eight, `B3-16-coverage` the rerun with sixteen candidates and the candidate
  that covers most of its note, `B4` the added level with given openings and a judge check per sentence,
  `R3` the instruction model at temperature 1.3, `R7` the API reproduction of the chat-interface
  rewrite, one file per paragraph, prompt and model).
- `chat/`: texts pasted in from a chat assistant's own interface (`P-A.chat-1.txt` is the source of
  probe `R5-PA-01`; the prompt is in the probe's note, the model in its `generator` field). Done by hand in the interface, not
  through an API; the interface may add a system prompt of its own.
- `notes/`: the author's notes of the three paragraphs and of the human example paragraphs shown with
  them (prompt `probe_notes`). They are made from the sentences, not taken from strategy R's claim cards,
  because most of those repeat the sentence itself.
- `local_detector_auc.md` / `.json`: level R1.
- `probe.csv`, `probe.md`: the table, rebuilt by `uv run papertrail probe table`.
