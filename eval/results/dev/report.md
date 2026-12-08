# Evaluation report: dev split

Generated 2026-12-08 00:25 UTC by `papertrail eval report --split dev` from `runs.json` and the run archives. DEVELOPMENT set: these tasks were used to build and tune the system. Not a held-out result.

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
| DEV-01 | G | v0 | yes |  | 2031 | 176 | 423 | 401 | 478 | 402 | 151 |
| DEV-01 | O | O-fix-v2 | yes |  | 2033 | 176 | 423 | 406 | 478 | 399 | 151 |
| DEV-01 | H | H-v1 | yes |  | 2014 | 176 | 418 | 401 | 478 | 390 | 151 |
| DEV-01 | R | R-w-v1 | yes |  | 1924 | 180 | 400 | 349 | 459 | 391 | 145 |
| DEV-02 | B0 | B0 | yes |  | 2149 | 190 | 348 | 493 | 450 | 491 | 177 |
| DEV-02 | v0 | v0 | yes |  | 2062 | 174 | 457 | 438 | 497 | 361 | 135 |
| DEV-02 | G | v0 | yes |  | 2062 | 174 | 457 | 438 | 497 | 361 | 135 |
| DEV-02 | O | O-fix-v2 | yes |  | 2078 | 174 | 457 | 471 | 497 | 344 | 135 |
| DEV-02 | H | H-v1 | yes |  | 2050 | 174 | 456 | 438 | 486 | 361 | 135 |
| DEV-02 | R | R-w-v1 | yes |  | 2050 | 173 | 440 | 438 | 503 | 362 | 134 |
| DEV-03 | B0 | B0 | yes |  | 2090 | 228 | 457 | 347 | 850 | 89 | 119 |
| DEV-03 | v0 | v0 | yes |  | 1995 | 180 | 355 | 421 | 483 | 404 | 152 |
| DEV-03 | G | v0 | yes |  | 1995 | 180 | 355 | 421 | 483 | 404 | 152 |
| DEV-03 | O | v0 | yes |  | 1995 | 180 | 355 | 421 | 483 | 404 | 152 |
| DEV-03 | H | H-v1 | yes |  | 1988 | 180 | 355 | 421 | 476 | 404 | 152 |
| DEV-03 | R | R-w-v2 | yes |  | 1924 | 180 | 335 | 412 | 480 | 365 | 152 |
| DEV-04 | B0 | B0 | yes |  | 2010 | 210 | 418 | 404 | 469 | 367 | 142 |
| DEV-04 | v0 | v0 | yes |  | 2023 | 174 | 380 | 434 | 487 | 389 | 159 |
| DEV-04 | G | v0 | yes |  | 2023 | 174 | 380 | 434 | 487 | 389 | 159 |
| DEV-04 | O | O-fix-v1 | yes |  | 2029 | 171 | 389 | 434 | 487 | 389 | 159 |
| DEV-04 | H | H-v1 | yes |  | 2011 | 174 | 380 | 434 | 478 | 386 | 159 |
| DEV-04 | R | R-w-v2 | yes |  | 1930 | 177 | 384 | 425 | 433 | 371 | 140 |

B0 word counts are those of the reply as written (its own citation markers included, its reference list excluded).

## 3. Citations (M2)

System drafts: share of citation keys that resolve to a source the run retrieved.

| Task | Arm | Version | Citation keys | Resolve to a retrieved source |
|---|---|---|---|---|
| DEV-01 | v0 | v0 | 8 | 100.0% |
| DEV-01 | G | v0 | 8 | 100.0% |
| DEV-01 | O | O-fix-v2 | 8 | 100.0% |
| DEV-01 | H | H-v1 | 8 | 100.0% |
| DEV-01 | R | R-w-v1 | 8 | 100.0% |
| DEV-02 | v0 | v0 | 40 | 100.0% |
| DEV-02 | G | v0 | 40 | 100.0% |
| DEV-02 | O | O-fix-v2 | 40 | 100.0% |
| DEV-02 | H | H-v1 | 40 | 100.0% |
| DEV-02 | R | R-w-v1 | 40 | 100.0% |
| DEV-03 | v0 | v0 | 10 | 100.0% |
| DEV-03 | G | v0 | 10 | 100.0% |
| DEV-03 | O | v0 | 10 | 100.0% |
| DEV-03 | H | H-v1 | 10 | 100.0% |
| DEV-03 | R | R-w-v2 | 10 | 100.0% |
| DEV-04 | v0 | v0 | 24 | 100.0% |
| DEV-04 | G | v0 | 24 | 100.0% |
| DEV-04 | O | O-fix-v1 | 24 | 100.0% |
| DEV-04 | H | H-v1 | 24 | 100.0% |
| DEV-04 | R | R-w-v2 | 24 | 100.0% |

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

D: weighted flagged patterns per 1,000 words, lower is better. This is our own diagnostic, with the linter's built-in (uncalibrated) thresholds. It is not an AI-detector score.

| Task | B0 | v0 | G | O | H | R |
|---|---|---|---|---|---|---|
| DEV-01 | 9.05 | 10.59 | 10.59 | 5.90 | 9.43 | 10.91 |
| DEV-02 | 5.14 | 6.06 | 6.06 | 4.33 | 5.85 | 6.10 |
| DEV-03 | 10.62 | 7.02 | 7.02 | 7.02 | 7.55 | 2.08 |
| DEV-04 | 4.56 | 8.40 | 8.40 | 4.68 | 8.45 | 5.44 |

Change against v0 (same task, same v0):

| Arm | Tasks with both | D: arm - v0, per task | Mean | Range | Direction |
|---|---|---|---|---|---|
| G | 4 | DEV-01 +0.00, DEV-02 +0.00, DEV-03 +0.00, DEV-04 +0.00 | +0.00 | +0.00 to +0.00 | 0 down, 0 up, 4 same |
| O | 4 | DEV-01 -4.68, DEV-02 -1.73, DEV-03 +0.00, DEV-04 -3.72 | -2.53 | -4.68 to +0.00 | 3 down, 0 up, 1 same |
| H | 4 | DEV-01 -1.15, DEV-02 -0.21, DEV-03 +0.53, DEV-04 +0.05 | -0.20 | -1.15 to +0.53 | 2 down, 2 up, 0 same |
| R | 4 | DEV-01 +0.33, DEV-02 +0.04, DEV-03 -4.94, DEV-04 -2.96 | -1.88 | -4.94 to +0.33 | 2 down, 2 up, 0 same |

By symptom category (mean weighted patterns per 1,000 words over the tasks with a result):

| Arm | Tasks | scaffolding | hedge_stack | triad | promo | symmetry | transition | lexical | construction |
|---|---|---|---|---|---|---|---|---|---|
| B0 | 4 | 0.12 | 0.37 | 3.00 | 0.83 | 2.42 | 0.24 | 0.06 | 0.24 |
| v0 | 4 | 0.00 | 0.00 | 1.29 | 0.31 | 6.17 | 0.00 | 0.00 | 0.25 |
| G | 4 | 0.00 | 0.00 | 1.29 | 0.31 | 6.17 | 0.00 | 0.00 | 0.25 |
| O | 4 | 0.00 | 0.00 | 0.86 | 0.25 | 4.19 | 0.00 | 0.00 | 0.19 |
| H | 4 | 0.00 | 0.00 | 1.24 | 0.25 | 6.21 | 0.00 | 0.00 | 0.13 |
| R | 4 | 0.00 | 0.00 | 1.22 | 0.19 | 4.59 | 0.00 | 0.00 | 0.13 |

Flesch-Kincaid grade (M6; no human reference band yet: the calibration on human paragraphs is not done):

| Task | B0 | v0 | G | O | H | R |
|---|---|---|---|---|---|---|
| DEV-01 | 16.15 | 17.36 | 17.36 | 16.45 | 17.32 | 17.23 |
| DEV-02 | 16.13 | 18.17 | 18.17 | 17.91 | 18.14 | 18.32 |
| DEV-03 | 15.69 | 17.05 | 17.05 | 17.05 | 17.04 | 17.14 |
| DEV-04 | 15.53 | 18.36 | 18.36 | 18.12 | 18.34 | 18.19 |

## 5. GPTZero (M5)

Primary metric: the AI probability of the whole paper (`class_probabilities.ai`), v0 against a final version of the same task. A detector score is one signal, not a verdict.

| Task | B0 | v0 | G | O | H | R |
|---|---|---|---|---|---|---|
| DEV-01 | 100.0% (api, 2045 w) | 100.0% (api, 2031 w) | 100.0% (api, 2031 w) | 100.0% (api, 2033 w) | 100.0% (api, 2014 w) | 100.0% (api, 1924 w) |
| DEV-02 |  |  |  |  |  |  |
| DEV-03 |  |  |  |  |  |  |
| DEV-04 | 100.0% (api, 1972 w) | 100.0% (api, 2023 w) | 100.0% (api, 2023 w) | 100.0% (api, 2029 w) | 100.0% (api, 2011 w) | 100.0% (api, 1930 w) |

Empty cells: 12 x pending: not scanned yet.

Change against v0 (percentage points of the AI probability):

| Arm | Tasks with both | AI probability: arm - v0, per task | Mean | Range | Direction |
|---|---|---|---|---|---|
| G | 2 | DEV-01 +0.0, DEV-04 +0.0 | +0.0 | +0.0 to +0.0 | 0 down, 0 up, 2 same |
| O | 2 | DEV-01 +0.0, DEV-04 +0.0 | +0.0 | +0.0 to +0.0 | 0 down, 0 up, 2 same |
| H | 2 | DEV-01 +0.0, DEV-04 +0.0 | +0.0 | +0.0 to +0.0 | 0 down, 0 up, 2 same |
| R | 2 | DEV-01 +0.0, DEV-04 +0.0 | +0.0 | +0.0 to +0.0 | 0 down, 0 up, 2 same |

## 6. Content preservation, automatic part (M7a)

Candidates of each revision chain: accepted, or rejected by a deterministic guard or check, by the revision audit, or by the no-gain rule. A candidate with several reasons is counted once, under the audit if the audit rejected it.

| Task | Arm | Rounds | Stop | Final | Candidates | Accepted | Rejected: guard | Rejected: audit | Rejected: no gain | Rewrite ratio per round | Reason codes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| DEV-01 | G | 1/2 | plateau | v0 | 6 | 4 | 2 | 0 | 0 |  | citation_check 1, guard:terms 1 |
| DEV-01 | O | 2/2 | max_rounds | O-fix-v2 | 13 | 5 | 3 | 3 | 2 |  | audit:citation_attachment 1, audit:meaning 3, format 1, guard:terms 1, no_gain 2, previously_rejected 2 |
| DEV-01 | H | 1/1 | max_rounds | H-v1 | 5 | 2 | 0 | 3 | 0 |  | audit:claims_preserved 3 |
| DEV-01 | R | 1/2 | plateau | R-w-v1 | 16 | 12 | 1 | 2 | 1 | 60.3% | audit:claims 1, audit:new_content 1, citation_check 1, guard:citations 1, guard:readability 2, no_gain 3 |
| DEV-02 | G | 1/2 | plateau | v0 | 6 | 4 | 2 | 0 | 0 |  | guard:terms 2 |
| DEV-02 | O | 2/2 | max_rounds | O-fix-v2 | 10 | 4 | 2 | 2 | 2 |  | audit:meaning 2, no_gain 2, previously_rejected 2 |
| DEV-02 | H | 1/1 | max_rounds | H-v1 | 5 | 3 | 2 | 0 | 0 |  | guard:citations 1, guard:length 1, guard:terms 2, support_audit 2 |
| DEV-02 | R | 1/2 | plateau | R-w-v1 | 16 | 15 | 1 | 0 | 0 | 41.6% | cards_mismatch 1 |
| DEV-03 | G | 1/2 | plateau | v0 | 6 | 2 | 3 | 1 | 0 |  | audit:meaning 1, citation_check 1, guard:terms 2 |
| DEV-03 | O | 1/2 | no_accepted_changes | v0 | 4 | 0 | 1 | 2 | 1 |  | audit:meaning 2, format 1, no_gain 1, unflagged_changed 1 |
| DEV-03 | H | 1/1 | max_rounds | H-v1 | 5 | 1 | 2 | 2 | 0 |  | audit:claims_preserved 2, guard:terms 1, unchanged 1 |
| DEV-03 | R | 2/2 | max_rounds | R-w-v2 | 30 | 22 | 3 | 2 | 3 | 43.7%, 49.3% | audit:certainty 2, cards_mismatch 2, citation_check 1, guard:readability 1, guard:terms 1, no_gain 4, unchanged 1 |
| DEV-04 | G | 1/2 | plateau | v0 | 6 | 5 | 1 | 0 | 0 |  | guard:terms 1 |
| DEV-04 | O | 2/2 | no_accepted_changes | O-fix-v1 | 10 | 2 | 1 | 1 | 6 |  | audit:meaning 1, no_gain 6, previously_rejected 1 |
| DEV-04 | H | 1/1 | max_rounds | H-v1 | 5 | 2 | 0 | 3 | 0 |  | audit:claims_preserved 3 |
| DEV-04 | R | 2/2 | max_rounds | R-w-v2 | 36 | 29 | 0 | 6 | 1 | 59.7%, 66.7% | audit:certainty 4, audit:claims 4, audit:fluency 1, audit:new_content 1, citation_check 1, guard:readability 1, guard:terms 1, no_gain 4 |

## 7. Cost and time (M8)

Arm: the arm's own model calls as first run (ledger), and its stage or round time. Whole run: v0 plus that arm, against the full-mode target of $0.60 and 10 min. A part that was reused from an earlier invocation keeps the numbers of its first run; a part answered from the model cache shows the cost recorded then (possibly $0).

| Task | Arm | Arm cost | Arm time (s) | Whole run cost | Whole run time (min) | Within target |
|---|---|---|---|---|---|---|
| DEV-01 | B0 | $0.0000 | 0 | $0.0000 | 0.0 |  |
| DEV-01 | v0 | $0.0000 | 2 | $0.0000 | 0.0 |  |
| DEV-01 | G | $0.0000 | 1 | $0.0000 | 0.0 | yes |
| DEV-01 | O | $0.0000 | 0 | $0.0000 | 0.0 | yes |
| DEV-01 | H | $0.0730 | 22 | $0.0730 | 0.4 | yes |
| DEV-01 | R | $0.0000 | 1 | $0.0000 | 0.0 | yes |
| DEV-02 | B0 | $0.0158 | 26 | $0.0158 | 0.4 |  |
| DEV-02 | v0 | $0.0762 | 161 | $0.0762 | 2.7 |  |
| DEV-02 | G | $0.0000 | 0 | $0.0762 | 2.7 | yes |
| DEV-02 | O | $0.0075 | 8 | $0.0837 | 2.8 | yes |
| DEV-02 | H | $0.0837 | 30 | $0.1599 | 3.2 | yes |
| DEV-02 | R | $0.0000 | 0 | $0.0762 | 2.7 | yes |
| DEV-03 | B0 | $0.0166 | 30 | $0.0166 | 0.5 |  |
| DEV-03 | v0 | $0.0708 | 131 | $0.0708 | 2.2 |  |
| DEV-03 | G | $0.0000 | 0 | $0.0708 | 2.2 | yes |
| DEV-03 | O | $0.0000 | 0 | $0.0708 | 2.2 | yes |
| DEV-03 | H | $0.0771 | 25 | $0.1479 | 2.6 | yes |
| DEV-03 | R | $0.0000 | 1 | $0.0708 | 2.2 | yes |
| DEV-04 | B0 | $0.0144 | 24 | $0.0144 | 0.4 |  |
| DEV-04 | v0 | $0.0797 | 223 | $0.0797 | 3.7 |  |
| DEV-04 | G | $0.0000 | 0 | $0.0797 | 3.7 | yes |
| DEV-04 | O | $0.0000 | 0 | $0.0797 | 3.7 | yes |
| DEV-04 | H | $0.0844 | 32 | $0.1641 | 4.2 | yes |
| DEV-04 | R | $0.0000 | 2 | $0.0797 | 3.7 | yes |

## 8. Human spot checks (M3, M3a, M7b)

Not available: the samples are drawn but not imported. `papertrail eval audit-sample --split dev` writes the sheets to D:\Dev\papertrail\eval\results\dev\audit; a person fills in `human_verdict`; `papertrail eval audit-import --split dev` brings the verdicts into this report.

## 9. Breakdowns (per category)

By task type (mean, range and number of tasks; no significance test with this few tasks):

| Group | Arm | Tasks done | D | D change vs v0 | Citation keys resolved (%) | GPTZero AI (%) |
|---|---|---|---|---|---|---|
| area_only | B0 | 3/3 | 8.08 (4.56 to 10.62; n=3) |  |  | 100.0 (100.0 to 100.0; n=2) |
| area_only | v0 | 3/3 | 8.67 (7.02 to 10.59; n=3) |  | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| area_only | G | 3/3 | 8.67 (7.02 to 10.59; n=3) | 0.00 (0.00 to 0.00; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| area_only | O | 3/3 | 5.87 (4.68 to 7.02; n=3) | -2.80 (-4.68 to 0.00; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| area_only | H | 3/3 | 8.48 (7.55 to 9.43; n=3) | -0.19 (-1.15 to 0.53; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| area_only | R | 3/3 | 6.14 (2.08 to 10.91; n=3) | -2.52 (-4.94 to 0.33; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=2) |
| idea_given | B0 | 1/1 | 5.14 (5.14 to 5.14; n=1) |  |  |  |
| idea_given | v0 | 1/1 | 6.06 (6.06 to 6.06; n=1) |  | 100.0 (100.0 to 100.0; n=1) |  |
| idea_given | G | 1/1 | 6.06 (6.06 to 6.06; n=1) | 0.00 (0.00 to 0.00; n=1) | 100.0 (100.0 to 100.0; n=1) |  |
| idea_given | O | 1/1 | 4.33 (4.33 to 4.33; n=1) | -1.73 (-1.73 to -1.73; n=1) | 100.0 (100.0 to 100.0; n=1) |  |
| idea_given | H | 1/1 | 5.85 (5.85 to 5.85; n=1) | -0.21 (-0.21 to -0.21; n=1) | 100.0 (100.0 to 100.0; n=1) |  |
| idea_given | R | 1/1 | 6.10 (6.10 to 6.10; n=1) | 0.04 (0.04 to 0.04; n=1) | 100.0 (100.0 to 100.0; n=1) |  |

By domain (mean, range and number of tasks; no significance test with this few tasks):

| Group | Arm | Tasks done | D | D change vs v0 | Citation keys resolved (%) | GPTZero AI (%) |
|---|---|---|---|---|---|---|
| bitcoin | B0 | 3/3 | 8.27 (5.14 to 10.62; n=3) |  |  | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | v0 | 3/3 | 7.89 (6.06 to 10.59; n=3) |  | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | G | 3/3 | 7.89 (6.06 to 10.59; n=3) | 0.00 (0.00 to 0.00; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | O | 3/3 | 5.75 (4.33 to 7.02; n=3) | -2.14 (-4.68 to 0.00; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | H | 3/3 | 7.61 (5.85 to 9.43; n=3) | -0.28 (-1.15 to 0.53; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| bitcoin | R | 3/3 | 6.36 (2.08 to 10.91; n=3) | -1.52 (-4.94 to 0.33; n=3) | 100.0 (100.0 to 100.0; n=3) | 100.0 (100.0 to 100.0; n=1) |
| other | B0 | 1/1 | 4.56 (4.56 to 4.56; n=1) |  |  | 100.0 (100.0 to 100.0; n=1) |
| other | v0 | 1/1 | 8.40 (8.40 to 8.40; n=1) |  | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |
| other | G | 1/1 | 8.40 (8.40 to 8.40; n=1) | 0.00 (0.00 to 0.00; n=1) | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |
| other | O | 1/1 | 4.68 (4.68 to 4.68; n=1) | -3.72 (-3.72 to -3.72; n=1) | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |
| other | H | 1/1 | 8.45 (8.45 to 8.45; n=1) | 0.05 (0.05 to 0.05; n=1) | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |
| other | R | 1/1 | 5.44 (5.44 to 5.44; n=1) | -2.96 (-2.96 to -2.96; n=1) | 100.0 (100.0 to 100.0; n=1) | 100.0 (100.0 to 100.0; n=1) |

By section (mean D of the section over the tasks with a result):

| Arm | Tasks | abstract | introduction | related_work | methodology | experiments | conclusion |
|---|---|---|---|---|---|---|---|
| B0 | 4 | 15.91 | 8.31 | 9.20 | 1.66 | 2.88 | 18.64 |
| v0 | 4 | 10.01 | 10.10 | 9.48 | 4.62 | 7.01 | 9.67 |
| G | 4 | 10.01 | 10.10 | 9.48 | 4.62 | 7.01 | 9.67 |
| O | 4 | 7.13 | 6.48 | 6.36 | 3.31 | 3.45 | 9.67 |
| H | 4 | 10.01 | 9.57 | 9.48 | 5.20 | 5.81 | 9.67 |
| R | 4 | 9.88 | 6.00 | 6.89 | 4.46 | 4.65 | 8.73 |

By symptom category: section 4.

## 10. Our diagnostic against human text and against GPTZero (E6)

Discrimination: can paragraph-level D tell the split's v0 paragraphs from human reference paragraphs (calib and study)? AUC is the chance that a v0 paragraph has a higher D than a human one (0.5: none).

| v0 paragraphs | Human paragraphs | AUC | Mean D of v0 paragraphs | Mean D of human paragraphs |
|---|---|---|---|---|
| 68 | 12 | 0.473 | 3.63 | 4.06 |

Agreement with GPTZero over every scanned unit (whole papers and sections, all arms):

| Scanned units | Spread of AI probability (points) | Spearman rho (D, AI probability) | Reading |
|---|---|---|---|
| 12 | 0.0 |  | cannot be judged: the AI probabilities span only 0.0 percentage points, so a rank correlation carries no information |

Units scanned both in v0 and in a final version: D and the AI probability moved the same way in 0, opposite ways in 0; at least one of the two did not move in 8.

## 11. Reader study (M9)

Not available: no scored reader study (`papertrail study build`, then `papertrail study score` once the readers returned their sheets).

## 12. Failures

`eval/failures.jsonl` holds 626 case(s); 606 belong to this split's runs or tasks.

| Type | Cases | Of this split | Detected by | Status | Highest severity |
|---|---|---|---|---|---|
| revision_rejected_hard | 202 | 200 | guard 202 | open 202 | 1 |
| no_gain | 151 | 150 | guard 144, runtime 7 | open 150, fixed 1 | 2 |
| revision_rejected_audit | 112 | 104 | audit 112 | open 103, fixed 9 | 1 |
| claim_unsupported | 49 | 45 | audit 47, build_agent 2 | open 49 | 2 |
| readability_out_of_band | 26 | 26 | guard 26 | open 26 | 1 |
| other | 25 | 25 | guard 12, build_agent 9, runtime 3, human 1 | fixed 13, open 12 | 3 |
| score_regression | 18 | 17 | runtime 18 | open 17, fixed 1 | 1 |
| evidence_not_verbatim | 12 | 11 | guard 12 | open 12 | 1 |
| number_mismatch | 8 | 8 | guard 8 | fixed 5, open 3 | 1 |
| guard_false_positive | 5 | 5 | build_agent 5 | open 4, fixed 1 | 3 |
| retrieval_irrelevant | 4 | 3 | build_agent 4 | fixed 3, open 1 | 2 |
| guard_false_negative | 4 | 3 | build_agent 4 | open 3, fixed 1 | 2 |
| agent_fallback | 3 | 3 | build_agent 2, runtime 1 | fixed 2, open 1 | 2 |
| infra | 2 | 1 | runtime 1, build_agent 1 | open 2 | 2 |
| retrieval_empty | 2 | 2 | build_agent 1, runtime 1 | fixed 1, open 1 | 2 |
| novelty_miss | 1 | 1 | build_agent 1 | fixed 1 | 3 |
| idea_generic | 1 | 1 | build_agent 1 | open 1 | 1 |
| status_upgrade | 1 | 1 | build_agent 1 | open 1 | 2 |

Candidate cases for the case-by-case analysis: `failure_candidates.md` (10 case(s)).

## 13. Files

- `metrics.json`: every row with every number; `metrics.csv`: the main columns.
- `charts/density_by_arm.svg`: D by task and arm.
- `charts/gptzero_by_arm.svg`: GPTZero AI probability by task and arm.
- `charts/categories_by_arm.svg`: symptom categories by arm.

Notes on single rows:

- DEV-01 / G: no round was accepted: the final version is v0
- DEV-02 / G: no round was accepted: the final version is v0
- DEV-03 / G: no round was accepted: the final version is v0
- DEV-03 / O: no round was accepted: the final version is v0
- DEV-04 / G: no round was accepted: the final version is v0
