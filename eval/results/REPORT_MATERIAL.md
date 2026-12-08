# Material for Evaluation.pdf

Text and tables written to be adapted into `Evaluation.pdf`. Every number here is copied from a file in
the repository; the file is named next to it. Nothing here comes from the held-out set. Where a result is
unfavourable to the system it is stated as such, because the course grades honesty ("inflated numbers cost
more marks than low ones").

Sections of the report that are not drafted here and where their numbers are: the dev-set comparison of
the arms and the baseline (`eval/results/dev/report.md`), the plateau experiment (`eval/results/plateau/`),
GPTZero raw answers (`runs/<run>/scores/gptzero/raw/`, `eval/gptzero/`), the failure log
(`eval/failures.jsonl`) and, for every experiment, the expectation written beforehand and how it compared
(`eval/results/LAB_NOTEBOOK.md`, in Chinese).

## Probe experiments (build step 09D, 2026-12-08)

### Why we ran them

On the development set, GPTZero gave 100% AI to every full text we scanned: for tasks DEV-01 and DEV-04, the
first draft v0, a generic "make it sound human" rewrite after 2 and after 5 forced rounds, and the versions
written by the three revision strategies O, H and R (13 texts), plus the plain-model baseline B0 of both
tasks (2 texts). Official API, detector version 2026-11-04-base; lab notebook E1, E3 and the B0 scan. The
other two dev tasks were not scanned. Six human-written reference paragraphs scanned in the same night
scored 0.0% to 1.2%. The revision strategies lowered our own style score on average (not on every task). No
round of the generic rewrite met our 3% gain rule, so its final draft is the first draft on every task. None
of them changed the document-level detector score.

The probes ask a narrower question at lower cost: **is there any way of producing a paragraph that GPTZero
does not class as AI while the paragraph still says what the draft says?** If no such way exists at the
level of a paragraph, building it into the pipeline cannot help.

### Status of this evidence

- Exploratory. It was run on the development set after the dev-set results were known and before any
  freeze. It is not part of the planned held-out evaluation (whose preregistration is still a draft).
- Small: three paragraphs, 31 probe texts, one sample per cell for most methods, one detector version.
- Paragraph-level (probe texts of 80 to 204 words). Short texts give less stable detector scores; the three
  unrevised paragraphs were scanned first as a control and all three scored AI 1.000, so a low score of a
  rewrite cannot be put down to length alone.
- Several parts were designed after earlier results had been seen: three levels (B4, the chat-interface
  rewrite, the API rewrite), the selection rule of the B3 rerun, and one condition of the verdict (see
  "Corrections and changes made along the way"). They are marked below.

### Setup

Three paragraphs of dev-set first drafts were fixed before any of them was scanned as a paragraph
(`eval/results/probe/paragraphs.json`). P-A and P-B come from the DEV-01 draft, whose full text had already
been scanned (AI 100%, every sentence at 0.995 or above); the DEV-02 draft of P-C had never been scanned.
P-B was meant to come from DEV-04 and was taken from DEV-01 because no Introduction paragraph of DEV-04 or
DEV-03 has 120 words.

| id | task, paragraph | words | what a rewrite has to keep |
|---|---|---|---|
| P-A | DEV-01, Related Work, paragraph 2 | 158 | two citations of one source and the number 65.23% |
| P-B | DEV-01, Introduction, paragraph 2 | 149 | an argument; no citation, no number |
| P-C | DEV-02, Methodology, paragraph 2 | 124 | planned work, three sources cited |

Each probe text was scanned once through the official GPTZero API (citation markers removed, rule
`scan_text@v1`); the tool refuses to scan the same text twice. Each text other than the controls went
through the revision loop's own deterministic checks against its source paragraph (numbers, citation keys,
protected terms, length, readability, per-sentence citation checks). In the levels that generate text from
B2 on (B2, B3, B4, R3, R7) a further check rejects references the model made up; the nine B1 texts and the
pasted-in chat rewrite did not go through it. The content audit by a second model (five checks: claims present,
certainty preserved, nothing added, citations attached to the right statement, fluent) was run on the texts
that passed the checks, and also on two that did not (`R5-PA-01`, `R7-PB-01`).

A probe **moved** only if all of these hold: GPTZero's AI probability is at most 0.50 or its predicted
class is not `ai`; every deterministic check passed; the audit passed; the Flesch-Kincaid grade is not
out of range against the source; and a person who reads it finds no broken sentence (no probe got as far
as this last step). A method moved if that holds on at least two of the three paragraphs. A lower score
bought with different or worse content does not count, and no check was loosened to obtain one.

For each level an expectation was written into the lab notebook and committed before the level ran, with
one exception in substance: the expectation for the chat-interface rewrite was written while that text was
believed to be a person's rewrite, and after the text itself had been read (see the corrections below).

### Results

Source: `eval/results/probe/probe.md` (one row per probe) and `probe.csv`.

| level | how the text was made | texts scanned | GPTZero AI probability (P-A / P-B / P-C) | passed the checks | passed the audit (of those audited) | moved |
|---|---|---|---|---|---|---|
| R0 | the unrevised v0 paragraphs (control) | 3 | 1.000 / 1.000 / 1.000 | n/a | n/a | control |
| B1 | a local base model (Llama 3 8B, not instruction-tuned) continues a document opening; content not controlled | 9 (3 per paragraph) | all nine between 0.000 and 0.016, classed human | 0 of 9 | not run | no |
| B2 | the base model writes the paragraph from short notes | 3 (of 36 usable samples, 1 passed the checks) | 1.000 / 0.544 / 0.003 | 1 of 3 | 0 of 1 | no |
| B3 | the base model writes sentence by sentence from the notes; first passing candidate of 8 | 3 | 0.107 / 1.000 / 0.002 | 3 of 3 | 0 of 3 | no |
| B3 rerun | the same with 16 candidates, taking the one closest to its note | 3 | 1.000 / 1.000 / 1.000 | 2 of 3 | 0 of 2 | no |
| B4 (added) | as B3, sentence openings given by code (the draft's own first words) and a judge model checking each sentence | 3 | 1.000 / 1.000 / 1.000 | 2 of 3 | 1 of 2 | no |
| R3 | an instruction model (gpt-4o-mini) at temperature 1.3 | 3 | 1.000 / 1.000 / 1.000 | 2 of 3 | 0 of 2 | no |
| RC (added) | one rewrite of P-A made by hand in the ChatGPT chat interface with a one-line request | 1 | 0.004 (mixed 0.996) / none / none | 0 of 1 | 1 of 1 | no |
| R7-lite (added) | the same request through the API (gpt-6-sol, high reasoning effort) plus one line naming the terms, numbers and citation markers to keep | 3 | 1.000 / 1.000 / 1.000 | 2 of 3 | 1 of 3 | no |

**No method moved.** 31 texts, 4,428 words sent to GPTZero.

Notes to the table:

- The "notes" of B2 to B4 were written by an instruction model from each sentence of the draft (prompt
  `probe_notes`), not by a person, and some of them lost information.
- In B3 and B4 a sentence for which no base-model candidate passed was written by the system's instruction
  model instead ("fallback"). One sentence of P-A is a fallback in B3 and in its rerun; in B4, 4 of 15
  sentences are. `B4-PA-01`, the only B-level text that passed the audit, has 3 fallback sentences out of 5.

Separately (level R1), two open detectors run locally (`desklib/ai-text-detector-academic-v1.01` and
`desklib/ai-text-detector-v1.01`) were tested as possible cheap stand-ins for GPTZero on 68 v0 paragraphs
against 12 human reference paragraphs (from 3 papers, 8 of them from one). Neither reached the threshold of
AUC 0.85 set beforehand: 0.707 (95% interval 0.504 to 0.865) and 0.393 (0.247 to 0.538). The academic model
scored all 12 human paragraphs above 0.5. They were not used to select or rank anything
(`eval/results/probe/local_detector_auc.md`). Over the 31 probes their scores also do not follow GPTZero's:
Spearman rank correlation 0.27 and 0.09 (`scripts/probe_rank_correlation.py`; GPTZero's scores are nearly
two-valued here, 17 at 0.9 or above and 13 at 0.5 or below). A caveat on the detectors themselves: the model
card's example code did not run on the installed library version, so the models were assembled by hand and
checked only on the model card's example text (scores 1.000 and 0.997).

### What the results say, and how far

1. **Uncontrolled base-model text is classed as human; none of it says what our paragraph says.** All nine
   B1 continuations scored at most 0.016. All nine fail the checks (the paragraph's numbers, citations or
   terms are missing); they are about other things, and several carry references the model made up.
2. **In these runs, the closer the text was held to the paragraph's content, the more often it was classed
   as AI.** With the same base model, notes and sentence checks, taking the first passing candidate of 8 gave
   two of three paragraphs classed human (both failed the audit), and taking, among 16, the candidate closest
   to its note gave 1.000 on all three. Adding a judge check per sentence (B4) again gave 1.000 on all three;
   B4 cannot separate the effect of the content checks from that of opening every sentence with the draft's
   own words. This is a direction seen on three paragraphs with one version of the notes, and the rerun's
   selection rule was chosen after the pattern had been noticed. It is not an established effect.
3. **Every text that passed both the checks and the audit scored 1.000** (`B4-PA-01`, mostly fallback
   sentences, and `R7-PA-01`), **and no text that GPTZero did not class as AI passed both** (the nine of B1,
   `B2-PC-01`, `B3-PA-01`, `B3-PC-01`, the chat-interface rewrite `R5-PA-01`).
4. **A higher sampling temperature did not change the verdict in the one configuration tried.** gpt-4o-mini
   (not the model that wrote the drafts) at temperature 1.3 scored 1.000 on all three paragraphs; none of
   its texts passed both the checks and the audit. Three texts do not rule temperature out in general.
5. **One chat-interface rewrite is an unexplained exception.** A rewrite of P-A by GPT-6 in the ChatGPT
   interface was classed as mixed at document level (AI 0.004; subclass "polished", which GPTZero describes
   as human text improved by AI, although it is model text rewritten by a model), while GPTZero's
   sentence-level AI probability stayed at 1.000 for every one of its sentences. It passed the content audit.
   It replaced three protected terms ("decision probability", "directional accuracy", "next-day direction"),
   was 2.2 grades simpler than the source and covers one paragraph only, so it does not count. The API
   attempt (R7-lite) kept every term, number and marker and scored 1.000 on all three paragraphs, but it
   differs from the chat sample in three ways at once (API instead of the interface, the added line, one
   sample each). It therefore neither confirms nor refutes that sample. The controls that would separate
   these causes (four more chat samples, an 18-cell table of prompts and models) were planned and then
   dropped by the team member who built the system, who made R7-lite the last attempt.

Read together with the full-text results: within what we tried, we found no way to lower GPTZero's score
while keeping the content checks intact. We do not claim that none exists.

### What was not tested

- A rewrite by a person. It was planned (level R5) and never made; the text first recorded under that
  name was the chat-interface output (see below).
- A second detector version, longer units than a paragraph, more than one sample per cell for most
  methods, a second version of the notes, a small paraphrasing model (level R4, skipped) and commercial
  rewriting tools (level R6, not done).
- Further chat-interface samples and the planned 18-cell table of prompts and models for the API.

### Corrections and changes made along the way

- **A mislabelled probe.** `R5-PA-01` was registered as a rewrite by a person. It is the unedited output of
  a chat assistant, pasted in by a team member; the label was corrected the same day and the correction is
  kept in the probe's record (`docs/DECISIONS.md` D-112). Its text, checks, audit and scan were not touched.
  The model and the request are the team member's statement; no transcript is stored. The expectation
  written for it before its scan assumed a person's rewrite and says nothing about a chat rewrite.
- **A condition changed after a result was seen.** The readability condition was two-sided (within 2
  Flesch-Kincaid grades of the source). After `R5-PA-01` (2.2 grades simpler) it was made one-sided for
  probes registered afterwards (at most 2 grades harder; simpler is not worse), `docs/DECISIONS.md` D-113.
  The recorded verdict of `R5-PA-01` was not changed, and the change altered no verdict: no later probe
  met the detector condition.
- **A selection rule chosen after results were seen.** The plan only said to rerun B3 with 16 candidates.
  Taking the candidate that covers most of its note, instead of the first passing one, was decided after
  the B2 and B3 results, and the expectation written for the rerun already said the score might rise.
- **Levels added after results were seen**: B4, the chat-interface rewrite and the API rewrite. The last one
  was cut down by the team member who built the system to a single attempt with a success criterion fixed
  beforehand (at least two of three paragraphs moved); it failed, and by the rule fixed beforehand nothing
  further was added.

### Cost

GPTZero: 4,428 words for the 31 probes. OpenAI: USD 0.085 for the whole step (ledger 3.483535 to 3.568381),
of which USD 0.018 for R7-lite. The local base model cost nothing.

### Consequence for the system

None for the choice of strategy. The detector clause of the selection rule (exactly one eligible arm that
lowers the full-text AI probability by 20 points or more on both scanned dev tasks) is not triggered by any
arm, and the probes gave no reason to add an arm. The rule points to strategy O on our own style score. That
selection is provisional: the human spot check of accepted edits has not been done, the result depends on
accepting one fix to how audit answers are read (before it, O's mean was above R's), and the preregistration
is a draft with no freeze tag (`eval/PREREGISTRATION.md`, last section).

### Where the evidence is

`eval/results/probe/` (README, the fixed paragraphs, one JSON and text file per probe, every generated
sample under `generation/`, the table), `eval/gptzero/probe/raw/` (GPTZero's raw answers),
`eval/results/LAB_NOTEBOOK.md` from the heading "步骤 09D" (expectations before each level, results,
comparison), `docs/DECISIONS.md` D-110 to D-115, `docs/build/STEP_09D_detector_probe.md` (the plan and its
decision table).
