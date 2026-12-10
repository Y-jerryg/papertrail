# Evaluation report: dev split

Generated 2026-12-10 01:43 UTC by `papertrail eval report --split dev` from `runs.json` and the run archives. DEVELOPMENT set: these tasks were used to build and tune the system. Not a held-out result.

Tasks: 4. Arms: B0, v0, G, O, H, R (B0 baseline: same model, brief only, one call; v0: the system's checked first draft; G generic rewrite, control; O targeted edits; H humanizer agent; R claim-based rewrite; definitions in eval/PROTOCOL.md section 3). All arms of a task start from the same v0.

How to read it: every task is listed on its own; summaries give a mean and a range and no significance test (few tasks). An empty cell means the number does not exist yet, and the text below the table says why. Nothing is filled in or estimated.

## 1. What ran

| Task | B0 | v0 | G | O | H | R |
|---|---|---|---|---|---|---|
| DEV-01 | done | done | done | done | done | done |
| DEV-02 | done | done | done | done | done | done |
| DEV-03 | done | done | done | done | done | done |
| DEV-04 | done | done | done | done | done | done |

## 2. Structure and length (M1)

| Task | Arm | Version | Six sections | Missing | Words | abstract | introduction | related_work | methodology | experiments | conclusion |
|---|---|---|---|---|---|---|---|---|---|---|---|
| DEV-01 | B0 | B0 | yes |  | 2064 | 209 | 380 | 399 | 520 | 377 | 179 |
| DEV-01 | v0 | v0 | yes |  | 2031 | 176 | 423 | 401 | 478 | 402 | 151 |
| DEV-01 | G | G-v2-v1 | yes |  | 2029 | 176 | 420 | 401 | 482 | 402 | 148 |
| DEV-01 | O | O-v2-v2 | yes |  | 1916 | 170 | 389 | 381 | 461 | 385 | 130 |
| DEV-01 | H | H-v2-v1 | yes |  | 2002 | 176 | 423 | 401 | 478 | 373 | 151 |
| DEV-01 | R | R-v2-v2 | yes |  | 1913 | 172 | 398 | 366 | 457 | 387 | 133 |
| DEV-02 | B0 | B0 | yes |  | 2149 | 190 | 348 | 493 | 450 | 491 | 177 |
| DEV-02 | v0 | v0 | yes |  | 2062 | 174 | 457 | 438 | 497 | 361 | 135 |
| DEV-02 | G | v0 | yes |  | 2062 | 174 | 457 | 438 | 497 | 361 | 135 |
| DEV-02 | O | O-v2-v2 | yes |  | 2050 | 174 | 453 | 438 | 485 | 361 | 139 |
| DEV-02 | H | H-v2-v1 | yes |  | 2060 | 174 | 457 | 438 | 494 | 362 | 135 |
| DEV-02 | R | R-v2-v1 | yes |  | 2050 | 173 | 440 | 438 | 503 | 362 | 134 |
| DEV-03 | B0 | B0 | yes |  | 2090 | 228 | 457 | 347 | 850 | 89 | 119 |
| DEV-03 | v0 | v0 | yes |  | 1995 | 180 | 355 | 421 | 483 | 404 | 152 |
| DEV-03 | G | v0 | yes |  | 1995 | 180 | 355 | 421 | 483 | 404 | 152 |
| DEV-03 | O | O-v2-v2 | yes |  | 1923 | 180 | 355 | 353 | 483 | 404 | 148 |
| DEV-03 | H | H-v2-v1 | yes |  | 1965 | 180 | 355 | 401 | 483 | 404 | 142 |
| DEV-03 | R | R-v2-v2 | yes |  | 1921 | 180 | 328 | 415 | 480 | 365 | 153 |
| DEV-04 | B0 | B0 | yes |  | 2010 | 210 | 418 | 404 | 469 | 367 | 142 |
| DEV-04 | v0 | v0 | yes |  | 2023 | 174 | 380 | 434 | 487 | 389 | 159 |
| DEV-04 | G | v0 | yes |  | 2023 | 174 | 380 | 434 | 487 | 389 | 159 |
| DEV-04 | O | O-v2-v1 | yes |  | 1930 | 171 | 380 | 363 | 484 | 389 | 143 |
| DEV-04 | H | H-v2-v1 | yes |  | 2018 | 174 | 380 | 434 | 483 | 388 | 159 |
| DEV-04 | R | R-v2-v2 | yes |  | 1926 | 177 | 377 | 416 | 435 | 374 | 147 |

B0 word counts are those of the reply as written (its own citation markers included, its reference list excluded).

## 3. Citations (M2)

System drafts: share of citation keys that resolve to a source the run retrieved.

| Task | Arm | Version | Citation keys | Resolve to a retrieved source |
|---|---|---|---|---|
| DEV-01 | v0 | v0 | 8 | 100.0% |
| DEV-01 | G | G-v2-v1 | 8 | 100.0% |
| DEV-01 | O | O-v2-v2 | 8 | 100.0% |
| DEV-01 | H | H-v2-v1 | 8 | 100.0% |
| DEV-01 | R | R-v2-v2 | 8 | 100.0% |
| DEV-02 | v0 | v0 | 40 | 100.0% |
| DEV-02 | G | v0 | 40 | 100.0% |
| DEV-02 | O | O-v2-v2 | 40 | 100.0% |
| DEV-02 | H | H-v2-v1 | 40 | 100.0% |
| DEV-02 | R | R-v2-v1 | 40 | 100.0% |
| DEV-03 | v0 | v0 | 10 | 100.0% |
| DEV-03 | G | v0 | 10 | 100.0% |
| DEV-03 | O | O-v2-v2 | 10 | 100.0% |
| DEV-03 | H | H-v2-v1 | 10 | 100.0% |
| DEV-03 | R | R-v2-v2 | 10 | 100.0% |
| DEV-04 | v0 | v0 | 24 | 100.0% |
| DEV-04 | G | v0 | 24 | 100.0% |
| DEV-04 | O | O-v2-v1 | 24 | 100.0% |
| DEV-04 | H | H-v2-v1 | 24 | 100.0% |
| DEV-04 | R | R-v2-v2 | 24 | 100.0% |

Baseline: its reference list against Semantic Scholar and arXiv. The automatic screen is a first pass; the reviewed column is what a person confirmed. An entry the screen could not check is not counted as missing.

| Task | References | Found | Suspected | Not found | Unparsed | Unchecked | Found / screened (automatic) | Reviewed by a person | Exists / reviewed |
|---|---|---|---|---|---|---|---|---|---|
| DEV-01 | 8 | 5 | 3 | 0 | 0 | 0 | 62.5% |  |  |
| DEV-02 | 11 | 4 | 5 | 2 | 0 | 0 | 36.4% |  |  |
| DEV-03 | 16 | 6 | 2 | 2 | 2 | 4 | 60.0% |  |  |
| DEV-04 | 11 | 6 | 1 | 3 | 0 | 1 | 60.0% |  |  |

- DEV-01: not reviewed by a person yet (fill human_verdict in eval/results/dev/baseline_citations/DEV-01.csv)
- DEV-02: not reviewed by a person yet (fill human_verdict in eval/results/dev/baseline_citations/DEV-02.csv)
- DEV-03: not reviewed by a person yet (fill human_verdict in eval/results/dev/baseline_citations/DEV-03.csv)
- DEV-04: not reviewed by a person yet (fill human_verdict in eval/results/dev/baseline_citations/DEV-04.csv)

Automatic support audit of the cited sentences of v0 (a model's judgement; its agreement with a person is M3a, section 8):

| Task | Cited sentences | Supported | Partial | Unsupported | Contradicted |
|---|---|---|---|---|---|
| DEV-01 | 8 | 8 | 0 | 0 | 0 |
| DEV-02 | 31 | 21 | 10 | 0 | 0 |
| DEV-03 | 10 | 10 | 0 | 0 | 0 |
| DEV-04 | 16 | 11 | 5 | 0 | 0 |

## 4. Style diagnostics (M4) and readability (M6)

D: weighted flagged patterns per 1,000 words, lower is better. This is our own diagnostic, with the linter's built-in (uncalibrated) thresholds and style rule set v2. It is not an AI-detector score. Every D in this report uses that one rule set, before and after.

Rule set v2: the original rules (triad_weak at weight 0) plus nine rules taken literally from Wikipedia's "Signs of AI writing" and four extra rules that are not Wikipedia's; the rule negative_parallelism also counts "instead of", a supplement to Wikipedia's literal list.

| Task | B0 | v0 | G | O | H | R |
|---|---|---|---|---|---|---|
| DEV-01 | 6.36 | 13.29 | 12.57 | 3.13 | 12.49 | 6.01 |
| DEV-02 | 5.38 | 8.00 | 8.00 | 5.12 | 8.50 | 7.80 |
| DEV-03 | 7.73 | 9.02 | 9.02 | 5.20 | 8.40 | 3.38 |
| DEV-04 | 5.58 | 10.87 | 10.87 | 6.74 | 9.66 | 5.71 |

Change against v0 (same task, same v0):

| Arm | Tasks with both | D: arm - v0, per task | Mean | Range | Direction |
|---|---|---|---|---|---|
| G | 4 | DEV-01 -0.73, DEV-02 +0.00, DEV-03 +0.00, DEV-04 +0.00 | -0.18 | -0.73 to +0.00 | 1 down, 0 up, 3 same |
| O | 4 | DEV-01 -10.16, DEV-02 -2.88, DEV-03 -3.82, DEV-04 -4.14 | -5.25 | -10.16 to -2.88 | 4 down, 0 up, 0 same |
| H | 4 | DEV-01 -0.81, DEV-02 +0.49, DEV-03 -0.63, DEV-04 -1.21 | -0.54 | -1.21 to +0.49 | 3 down, 1 up, 0 same |
| R | 4 | DEV-01 -7.28, DEV-02 -0.20, DEV-03 -5.64, DEV-04 -5.16 | -4.57 | -7.28 to -0.20 | 4 down, 0 up, 0 same |

Changed sentences: share of the final version's sentences that are not a sentence of v0 (whitespace aside; 0.0% when no round was accepted):

| Task | G | O | H | R |
|---|---|---|---|---|
| DEV-01 | 49.3% | 48.1% | 2.7% | 75.7% |
| DEV-02 | 0.0% | 14.8% | 8.6% | 41.6% |
| DEV-03 | 0.0% | 8.3% | 12.0% | 54.9% |
| DEV-04 | 0.0% | 24.7% | 8.0% | 77.0% |

By symptom category (mean weighted patterns per 1,000 words over the tasks with a result):

| Arm | Tasks | scaffolding | hedge_stack | triad | promo | symmetry | transition | lexical | construction | significance | superficial_ing | vague_connection | ai_vocab | copula_avoidance | negative_parallelism | corrective_framing | vague_attribution | stiff_synonym | about_the_document | staged_opener | repeated_opening | borrowed_authority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B0 | 4 | 0.12 | 0.37 | 0.12 | 0.83 | 2.42 | 0.24 | 0.06 | 0.24 | 0.00 | 0.00 | 0.12 | 0.54 | 0.12 | 0.78 | 0.00 | 0.00 | 0.00 | 0.06 | 0.18 | 0.00 | 0.00 |
| v0 | 4 | 0.00 | 0.00 | 0.00 | 0.31 | 6.17 | 0.00 | 0.00 | 0.25 | 0.12 | 0.00 | 0.00 | 0.49 | 0.00 | 1.97 | 0.12 | 0.00 | 0.00 | 0.43 | 0.37 | 0.00 | 0.06 |
| G | 4 | 0.00 | 0.00 | 0.00 | 0.31 | 6.17 | 0.00 | 0.00 | 0.25 | 0.19 | 0.06 | 0.00 | 0.37 | 0.00 | 1.97 | 0.06 | 0.00 | 0.00 | 0.31 | 0.37 | 0.00 | 0.06 |
| O | 4 | 0.00 | 0.00 | 0.00 | 0.13 | 3.44 | 0.00 | 0.00 | 0.06 | 0.06 | 0.00 | 0.00 | 0.26 | 0.00 | 0.90 | 0.00 | 0.00 | 0.00 | 0.13 | 0.06 | 0.00 | 0.00 |
| H | 4 | 0.00 | 0.00 | 0.00 | 0.25 | 6.34 | 0.00 | 0.00 | 0.12 | 0.00 | 0.00 | 0.00 | 0.44 | 0.00 | 1.62 | 0.12 | 0.00 | 0.00 | 0.43 | 0.37 | 0.00 | 0.06 |
| R | 4 | 0.00 | 0.00 | 0.00 | 0.26 | 3.56 | 0.00 | 0.00 | 0.07 | 0.00 | 0.00 | 0.00 | 0.32 | 0.00 | 1.33 | 0.07 | 0.00 | 0.00 | 0.06 | 0.06 | 0.00 | 0.00 |

Flesch-Kincaid grade (M6; no human reference band yet: the calibration on human paragraphs is not done):

| Task | B0 | v0 | G | O | H | R |
|---|---|---|---|---|---|---|
| DEV-01 | 16.15 | 17.36 | 17.47 | 16.13 | 17.26 | 17.51 |
| DEV-02 | 16.13 | 18.17 | 18.17 | 17.79 | 17.88 | 18.36 |
| DEV-03 | 15.69 | 17.05 | 17.05 | 16.98 | 16.71 | 17.12 |
| DEV-04 | 15.53 | 18.36 | 18.36 | 17.97 | 18.08 | 17.84 |

## 5. GPTZero (M5)

Primary metric: the AI probability of the whole paper (`class_probabilities.ai`), v0 against a final version of the same task. A detector score is one signal, not a verdict.

| Task | B0 | v0 | G | O | H | R |
|---|---|---|---|---|---|---|
| DEV-01 | 100.0% (api, 2045 w) | 100.0% (api, 2031 w) |  | 100.0% (api, 1916 w) | 100.0% (api, 2002 w) | 100.0% (api, 1913 w) |
| DEV-02 |  |  |  |  |  |  |
| DEV-03 |  |  |  |  |  |  |
| DEV-04 | 100.0% (api, 1972 w) | 100.0% (api, 2023 w) | 100.0% (api, 2023 w) | 100.0% (api, 1930 w) | 100.0% (api, 2018 w) | 100.0% (api, 1926 w) |

Empty cells: 13 x pending: not scanned yet.

Change against v0 (percentage points of the AI probability):

| Arm | Tasks with both | AI probability: arm - v0, per task | Mean | Range | Direction |
|---|---|---|---|---|---|
| G | 1 | DEV-04 +0.0 | +0.0 | +0.0 to +0.0 | 0 down, 0 up, 1 same |
| O | 2 | DEV-01 +0.0, DEV-04 +0.0 | +0.0 | +0.0 to +0.0 | 0 down, 0 up, 2 same |
| H | 2 | DEV-01 +0.0, DEV-04 +0.0 | +0.0 | +0.0 to +0.0 | 0 down, 0 up, 2 same |
| R | 2 | DEV-01 +0.0, DEV-04 +0.0 | +0.0 | +0.0 to +0.0 | 0 down, 0 up, 2 same |

Section scores (short texts give unstable scores: read the word count):

| Task | Arm | Section | Words | AI probability |
|---|---|---|---|---|
| DEV-01 | v0 | abstract | 176 | 100.0% |
| DEV-01 | v0 | introduction | 423 | 100.0% |
| DEV-01 | v0 | related_work | 401 | 100.0% |
| DEV-01 | v0 | methodology | 478 | 100.0% |
| DEV-01 | v0 | experiments | 402 | 100.0% |
| DEV-01 | v0 | conclusion | 151 | 100.0% |
| DEV-01 | G | abstract | 176 | 100.0% |
| DEV-01 | G | related_work | 401 | 100.0% |
| DEV-01 | O | abstract | 170 | 100.0% |
| DEV-01 | O | introduction | 389 | 100.0% |
| DEV-01 | O | related_work | 381 | 100.0% |
| DEV-01 | O | methodology | 461 | 100.0% |
| DEV-01 | O | experiments | 385 | 100.0% |
| DEV-01 | O | conclusion | 130 | 100.0% |
| DEV-01 | H | abstract | 176 | 100.0% |
| DEV-01 | H | introduction | 423 | 100.0% |
| DEV-01 | H | related_work | 401 | 100.0% |
| DEV-01 | H | methodology | 478 | 100.0% |
| DEV-01 | H | conclusion | 151 | 100.0% |

## 6. Content preservation, automatic part (M7a)

Candidates of each revision chain: accepted, or rejected by a deterministic guard or check, by the revision audit, or by the no-gain rule. A candidate with several reasons is counted once, under the audit if the audit rejected it.

| Task | Arm | Rounds | Stop | Final | Candidates | Accepted | Rejected: guard | Rejected: audit | Rejected: no gain | Rewrite ratio per round | Reason codes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| DEV-01 | G | 2/2 | plateau | G-v2-v1 | 12 | 7 | 5 | 0 | 0 |  | citation_check 2, guard:terms 3 |
| DEV-01 | O | 2/2 | max_rounds | O-v2-v2 | 10 | 7 | 1 | 0 | 2 |  | format 1, no_gain 2 |
| DEV-01 | H | 1/1 | max_rounds | H-v2-v1 | 5 | 1 | 0 | 4 | 0 |  | audit:claims_preserved 4 |
| DEV-01 | R | 2/2 | max_rounds | R-v2-v2 | 32 | 24 | 2 | 3 | 3 | 61.6%, 75.7% | audit:claims 2, audit:new_content 1, citation_check 1, guard:citations 2, guard:length 1, guard:readability 2, guard:terms 1, no_gain 5 |
| DEV-02 | G | 1/2 | plateau | v0 | 6 | 4 | 2 | 0 | 0 |  | guard:terms 2 |
| DEV-02 | O | 2/2 | max_rounds | O-v2-v2 | 12 | 4 | 5 | 1 | 2 |  | audit:meaning 1, format 2, guard:readability 2, guard:terms 2, no_gain 2, previously_rejected 1 |
| DEV-02 | H | 1/1 | max_rounds | H-v2-v1 | 5 | 2 | 1 | 2 | 0 |  | audit:citation_attachment_ok 1, audit:claims_preserved 1, audit:no_uncited_new_facts 1, guard:citations 1, guard:length 1, support_audit 1 |
| DEV-02 | R | 1/2 | plateau | R-v2-v1 | 16 | 15 | 1 | 0 | 0 | 41.6% | cards_mismatch 1 |
| DEV-03 | G | 1/2 | plateau | v0 | 6 | 2 | 3 | 1 | 0 |  | audit:meaning 1, citation_check 1, guard:terms 2 |
| DEV-03 | O | 2/2 | max_rounds | O-v2-v2 | 15 | 3 | 6 | 0 | 6 |  | format 4, guard:readability 4, guard:terms 2, no_gain 6, unflagged_changed 2 |
| DEV-03 | H | 1/1 | max_rounds | H-v2-v1 | 5 | 3 | 0 | 2 | 0 |  | audit:claims_preserved 2 |
| DEV-03 | R | 2/2 | max_rounds | R-v2-v2 | 31 | 22 | 2 | 4 | 3 | 45.1%, 54.9% | audit:certainty 3, audit:claims 1, cards_mismatch 2, citation_check 2, guard:citations 1, guard:readability 2, guard:terms 1, no_gain 4, unchanged 1 |
| DEV-04 | G | 1/2 | plateau | v0 | 6 | 5 | 1 | 0 | 0 |  | guard:terms 1 |
| DEV-04 | O | 2/2 | no_accepted_changes | O-v2-v1 | 11 | 4 | 2 | 2 | 3 |  | audit:meaning 2, format 1, no_gain 3, previously_rejected 1 |
| DEV-04 | H | 1/1 | max_rounds | H-v2-v1 | 5 | 2 | 0 | 3 | 0 |  | audit:claims_preserved 3, audit:no_uncited_new_facts 1 |
| DEV-04 | R | 2/2 | max_rounds | R-v2-v2 | 36 | 33 | 0 | 2 | 1 | 59.7%, 77.0% | audit:certainty 2, citation_check 1, no_gain 2 |

## 7. Cost and time (M8)

Arm: the arm's own model calls as first run (ledger), and its stage or round time. Whole run: v0 plus that arm, against the full-mode target of $0.60 and 10 min. A part that was reused from an earlier invocation keeps the numbers of its first run; a part answered from the model cache shows the cost recorded then (possibly $0).

| Task | Arm | Arm cost | Arm time (s) | Whole run cost | Whole run time (min) | Within target |
|---|---|---|---|---|---|---|
| DEV-01 | B0 | $0.0000 | 0 | $0.0000 | 0.0 |  |
| DEV-01 | v0 | $0.0000 | 2 | $0.0000 | 0.0 |  |
| DEV-01 | G | $0.0000 | 2 | $0.0000 | 0.1 | yes |
| DEV-01 | O | $0.0078 | 16 | $0.0078 | 0.3 | yes |
| DEV-01 | H | $0.0159 | 10 | $0.0159 | 0.2 | yes |
| DEV-01 | R | $0.0134 | 24 | $0.0134 | 0.4 | yes |
| DEV-02 | B0 | $0.0158 | 26 | $0.0158 | 0.4 |  |
| DEV-02 | v0 | $0.0762 | 161 | $0.0762 | 2.7 |  |
| DEV-02 | G | $0.0000 | 1 | $0.0762 | 2.7 | yes |
| DEV-02 | O | $0.0147 | 22 | $0.0909 | 3.1 | yes |
| DEV-02 | H | $0.0190 | 14 | $0.0952 | 2.9 | yes |
| DEV-02 | R | $0.0000 | 3 | $0.0762 | 2.7 | yes |
| DEV-03 | B0 | $0.0166 | 30 | $0.0166 | 0.5 |  |
| DEV-03 | v0 | $0.0708 | 131 | $0.0708 | 2.2 |  |
| DEV-03 | G | $0.0000 | 1 | $0.0708 | 2.2 | yes |
| DEV-03 | O | $0.0000 | 1 | $0.0708 | 2.2 | yes |
| DEV-03 | H | $0.0000 | 1 | $0.0708 | 2.2 | yes |
| DEV-03 | R | $0.0005 | 8 | $0.0713 | 2.3 | yes |
| DEV-04 | B0 | $0.0144 | 24 | $0.0144 | 0.4 |  |
| DEV-04 | v0 | $0.0797 | 223 | $0.0797 | 3.7 |  |
| DEV-04 | G | $0.0000 | 1 | $0.0797 | 3.7 | yes |
| DEV-04 | O | $0.0033 | 9 | $0.0830 | 3.9 | yes |
| DEV-04 | H | $0.0000 | 1 | $0.0797 | 3.7 | yes |
| DEV-04 | R | $0.0000 | 6 | $0.0797 | 3.8 | yes |

## 8. Human spot checks (M3, M3a, M7b)

Not available: the samples are drawn but not imported. `papertrail eval audit-sample --split dev` writes the sheets to D:\Dev\papertrail\eval\results\dev\audit; a person fills in `human_verdict`; `papertrail eval audit-import --split dev` brings the verdicts into this report.

## 9. Breakdowns (per category)

By task type (mean, range and number of tasks; no significance test with this few tasks):

| Group | Arm | Tasks done | D | D change vs v0 | Citation keys resolved (%) | GPTZero AI (%) |
|---|---|---|---|---|---|---|
| area_only | B0 | 3/3 | 6.55 (5.58 to 7.73; n=3) |  |  | 100.0 (100.0 to 100.0; n=2) |
| area_only | v0 | 3/3 | 11.06 (9.02 to 13.29; n=3) |  | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| area_only | G | 3/3 | 10.82 (9.02 to 12.57; n=3) | -0.24 (-0.73 to 0.00; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| area_only | O | 3/3 | 5.02 (3.13 to 6.74; n=3) | -6.04 (-10.16 to -3.82; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| area_only | H | 3/3 | 10.18 (8.40 to 12.49; n=3) | -0.88 (-1.21 to -0.63; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| area_only | R | 3/3 | 5.04 (3.38 to 6.01; n=3) | -6.03 (-7.28 to -5.16; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| idea_given | B0 | 1/1 | 5.38 (5.38 to 5.38; n=1) |  |  |  |
| idea_given | v0 | 1/1 | 8.00 (8.00 to 8.00; n=1) |  | 100.0 (100.0 to 100.0; n=1) |  |
| idea_given | G | 1/1 | 8.00 (8.00 to 8.00; n=1) | 0.00 (0.00 to 0.00; n=1) | 100.0 (100.0 to 100.0; n=1) |  |
| idea_given | O | 1/1 | 5.12 (5.12 to 5.12; n=1) | -2.88 (-2.88 to -2.88; n=1) | 100.0 (100.0 to 100.0; n=1) |  |
| idea_given | H | 1/1 | 8.50 (8.50 to 8.50; n=1) | 0.49 (0.49 to 0.49; n=1) | 100.0 (100.0 to 100.0; n=1) |  |
| idea_given | R | 1/1 | 7.80 (7.80 to 7.80; n=1) | -0.20 (-0.20 to -0.20; n=1) | 100.0 (100.0 to 100.0; n=1) |  |

By domain (mean, range and number of tasks; no significance test with this few tasks):

| Group | Arm | Tasks done | D | D change vs v0 | Citation keys resolved (%) | GPTZero AI (%) |
|---|---|---|---|---|---|---|
| bitcoin | B0 | 3/3 | 6.49 (5.38 to 7.73; n=3) |  |  | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | v0 | 3/3 | 10.11 (8.00 to 13.29; n=3) |  | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | G | 3/3 | 9.86 (8.00 to 12.57; n=3) | -0.24 (-0.73 to 0.00; n=3) | 100.0 (100.0 to 100.0; n=3) |  |
| bitcoin | O | 3/3 | 4.48 (3.13 to 5.20; n=3) | -5.62 (-10.16 to -2.88; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | H | 3/3 | 9.79 (8.40 to 12.49; n=3) | -0.31 (-0.81 to 0.49; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | R | 3/3 | 5.73 (3.38 to 7.80; n=3) | -4.37 (-7.28 to -0.20; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| other | B0 | 1/1 | 5.58 (5.58 to 5.58; n=1) |  |  | 100.0 (100.0 to 100.0; n=1) |
| other | v0 | 1/1 | 10.87 (10.87 to 10.87; n=1) |  | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |
| other | G | 1/1 | 10.87 (10.87 to 10.87; n=1) | 0.00 (0.00 to 0.00; n=1) | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |
| other | O | 1/1 | 6.74 (6.74 to 6.74; n=1) | -4.14 (-4.14 to -4.14; n=1) | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |
| other | H | 1/1 | 9.66 (9.66 to 9.66; n=1) | -1.21 (-1.21 to -1.21; n=1) | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |
| other | R | 1/1 | 5.71 (5.71 to 5.71; n=1) | -5.16 (-5.16 to -5.16; n=1) | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |

By section (mean D of the section over the tasks with a result):

| Arm | Tasks | abstract | introduction | related_work | methodology | experiments | conclusion |
|---|---|---|---|---|---|---|---|
| B0 | 4 | 11.86 | 6.20 | 8.45 | 2.28 | 2.37 | 14.08 |
| v0 | 4 | 11.42 | 12.02 | 11.85 | 7.17 | 7.72 | 17.17 |
| G | 4 | 11.42 | 11.75 | 11.85 | 7.41 | 7.72 | 14.81 |
| O | 4 | 4.29 | 8.62 | 2.33 | 1.81 | 6.50 | 10.78 |
| H | 4 | 11.42 | 12.02 | 10.82 | 7.44 | 6.20 | 15.59 |
| R | 4 | 7.13 | 6.89 | 7.14 | 6.05 | 2.76 | 4.33 |

By symptom category: section 4.

## 10. Our diagnostic against human text and against GPTZero (E6)

Discrimination: can paragraph-level D tell the split's v0 paragraphs from human reference paragraphs (calib and study)? AUC is the chance that a v0 paragraph has a higher D than a human one (0.5: none).

| v0 paragraphs | Human paragraphs | AUC | Mean D of v0 paragraphs | Mean D of human paragraphs |
|---|---|---|---|---|
| 68 | 12 | 0.589 | 5.95 | 3.59 |

Agreement with GPTZero over every scanned unit (whole papers and sections, all arms):

| Scanned units | Spread of AI probability (points) | Spearman rho (D, AI probability) | Reading |
|---|---|---|---|
| 30 | 0.0 |  | cannot be judged: the AI probabilities span only 0.0 percentage points, so a rank correlation carries no information |

Units scanned both in v0 and in a final version: D and the AI probability moved the same way in 0, opposite ways in 0; at least one of the two did not move in 20.

## 11. Reader study (M9)

Not available: no scored reader study (`papertrail study build`, then `papertrail study score` once the readers returned their sheets).

## 12. Failures

`eval/failures.jsonl` holds 909 case(s); 888 belong to this split's runs or tasks.

| Type | Cases | Of this split | Detected by | Status | Highest severity |
|---|---|---|---|---|---|
| no_gain | 286 | 285 | guard 277, runtime 9 | open 285, fixed 1 | 2 |
| revision_rejected_hard | 257 | 255 | guard 257 | open 256, accepted_limitation 1 | 1 |
| revision_rejected_audit | 157 | 149 | audit 157 | open 146, fixed 9, accepted_limitation 2 | 2 |
| claim_unsupported | 51 | 47 | audit 49, build_agent 2 | open 51 | 2 |
| readability_out_of_band | 42 | 42 | guard 42 | open 42 | 1 |
| score_regression | 30 | 29 | runtime 30 | open 29, fixed 1 | 1 |
| other | 26 | 26 | guard 12, build_agent 9, runtime 4, human 1 | fixed 13, open 12, accepted_limitation 1 | 3 |
| guard_false_negative | 16 | 15 | build_agent 15, audit 1 | open 14, fixed 1, accepted_limitation 1 | 2 |
| evidence_not_verbatim | 12 | 11 | guard 12 | open 12 | 1 |
| number_mismatch | 8 | 8 | guard 8 | fixed 5, open 3 | 1 |
| guard_false_positive | 5 | 5 | build_agent 5 | open 4, fixed 1 | 3 |
| retrieval_irrelevant | 4 | 3 | build_agent 4 | fixed 3, open 1 | 2 |
| agent_fallback | 3 | 3 | build_agent 2, runtime 1 | fixed 2, open 1 | 2 |
| status_upgrade | 3 | 3 | build_agent 3 | open 3 | 2 |
| detector_no_change | 3 | 2 | runtime 3 | accepted_limitation 2, open 1 | 2 |
| infra | 2 | 1 | runtime 1, build_agent 1 | open 2 | 2 |
| retrieval_empty | 2 | 2 | build_agent 1, runtime 1 | fixed 1, open 1 | 2 |
| novelty_miss | 1 | 1 | build_agent 1 | fixed 1 | 3 |
| idea_generic | 1 | 1 | build_agent 1 | open 1 | 1 |

Candidate cases for the case-by-case analysis: `failure_candidates.md` (10 case(s)).

## 13. Files

- `metrics.json`: every row with every number; `metrics.csv`: the main columns.
- `charts/density_by_arm.svg`: D by task and arm.
- `charts/gptzero_by_arm.svg`: GPTZero AI probability by task and arm.
- `charts/categories_by_arm.svg`: symptom categories by arm.

Notes on single rows:

- DEV-02 / G: no round was accepted: the final version is v0
- DEV-03 / G: no round was accepted: the final version is v0
- DEV-04 / G: no round was accepted: the final version is v0
