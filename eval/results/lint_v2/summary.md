# Lint v2 experiment: summary

Generated 2026-12-10 00:45 UTC by `uv run python scripts/lint_v2_experiment.py summary` from the run archives. Dev tasks only (DEV-01 to DEV-04), branch `exp/lint-v2`.

**Rule set.** Every D in this file is computed with style rule set **v2** (`{"rule_set": "v2"}`: the v1 rules with `triad_weak` at weight 0, plus 9 Wikipedia rules and 4 extra rules at weight 0.5). Before and after are scored with the same rule set. D under v2 cannot be compared with D under v1 (`eval/results/dev_lint_v1/report.md`).

**Deviation from Wikipedia.** `triad_weak` (three-item lists that are not adjective triads) has weight 0 in v2, although Wikipedia's "Signs of AI writing" still counts lists of three as a sign. Reason given for the experiment: in 3 of the 8 meaning-audit rejections on the dev set the writer had deleted real list items to break such a list. `triad_strong` keeps weight 1.

**Where the rules come from.** Rules 1-9 (`wikipedia`) are the phrase lists of the task, taken from Wikipedia's "Signs of AI writing" (October 2026 version) literally, without added synonyms. Rules 10-13 (`extra`) are not Wikipedia's: their phrases are the ones the task lists; the humanizer skill's sections 2, 7, 17 and 25 (`src/papertrail/prompts/third_party/humanizer/SKILL.md`) describe these patterns but do not contain these phrases word for word, so nothing was added from them.

**GPTZero.** Step 3 scanned the final versions of O-w2 and R-w2 on DEV-01 and DEV-04 (the tasks whose v0 was scanned before). All four came back at 100%, so the second step (the other two tasks and their v0) was not run; G-w2 and H-w2 were not scanned. Words sent: 7,771 (budget 12,000). Raw answers: `runs/<run_id>/scores/gptzero/raw/`.

## 1. Each task and arm

D (rule set v2): weighted findings per 1,000 words, lower is better; for G, O, H, R: v0 -> final version of the `<arm>-w2` chain. Changed sentences: share of the final version's sentences that are not a sentence of v0 (whitespace aside). FK: Flesch-Kincaid grade of the six sections. GPTZero: AI probability of the whole text (`class_probabilities.ai`, official API); empty = not scanned.

| Task | Arm | Chain / version | D (v2) | Changed sentences | FK grade | GPTZero AI (full text) |
|---|---|---|---|---|---|---|
| DEV-01 | B0 | B0 | 6.36 | | 16.15 | 100.0% |
| DEV-01 | v0 | v0 | 13.05 | | 17.36 | 100.0% |
| DEV-01 | G | G-w2 / G-w2-v1 | 13.05 -> 12.32 | 49.3% | 17.47 |  |
| DEV-01 | O | O-w2 / O-w2-v2 | 13.05 -> 2.85 | 47.6% | 16.05 | 100.0% |
| DEV-01 | H | H-w2 / H-w2-v1 | 13.05 -> 12.24 | 2.7% | 17.26 |  |
| DEV-01 | R | R-w2 / R-w2-v2 | 13.05 -> 5.51 | 76.8% | 17.65 | 100.0% |
| DEV-02 | B0 | B0 | 5.38 | | 16.13 |  |
| DEV-02 | v0 | v0 | 7.76 | | 18.17 |  |
| DEV-02 | G | G-w2 / v0 | 7.76 -> 7.76 | 0.0% | 18.17 |  |
| DEV-02 | O | O-w2 / O-w2-v1 | 7.76 -> 5.41 | 16.2% | 18.01 |  |
| DEV-02 | H | H-w2 / H-w2-v1 | 7.76 -> 6.84 | 12.2% | 17.71 |  |
| DEV-02 | R | R-w2 / R-w2-v1 | 7.76 -> 7.56 | 41.6% | 18.36 |  |
| DEV-03 | B0 | B0 | 7.73 | | 15.69 |  |
| DEV-03 | v0 | v0 | 9.02 | | 17.05 |  |
| DEV-03 | G | G-w2 / v0 | 9.02 -> 9.02 | 0.0% | 17.05 |  |
| DEV-03 | O | O-w2 / O-w2-v2 | 9.02 -> 5.20 | 8.3% | 16.98 |  |
| DEV-03 | H | H-w2 / H-w2-v1 | 9.02 -> 8.40 | 12.0% | 16.71 |  |
| DEV-03 | R | R-w2 / R-w2-v2 | 9.02 -> 3.12 | 54.9% | 17.12 |  |
| DEV-04 | B0 | B0 | 5.58 | | 15.53 | 100.0% |
| DEV-04 | v0 | v0 | 10.87 | | 18.36 | 100.0% |
| DEV-04 | G | G-w2 / v0 | 10.87 -> 10.87 | 0.0% | 18.36 | 100.0% (final = v0: v0's scan) |
| DEV-04 | O | O-w2 / O-w2-v1 | 10.87 -> 8.70 | 25.6% | 17.59 | 100.0% |
| DEV-04 | H | H-w2 / H-w2-v1 | 10.87 -> 9.66 | 8.0% | 18.08 |  |
| DEV-04 | R | R-w2 / R-w2-v2 | 10.87 -> 5.19 | 77.0% | 17.84 | 100.0% |

For comparison of how much was changed (not of D): share of changed sentences in the final versions of the v1 chains of `eval/results/dev_lint_v1/` (same v0, rule set v1).

| Task | G (v1 chain) | O (v1 chain) | H (v1 chain) | R (v1 chain) | G-w2 | O-w2 | H-w2 | R-w2 |
|---|---|---|---|---|---|---|---|---|
| DEV-01 | 0.0% (G-fix) | 25.6% (O-fix) | 4.0% (H) | 60.3% (R-w) | 49.3% | 47.6% | 2.7% | 76.8% |
| DEV-02 | 0.0% (G-fix) | 11.0% (O-fix) | 6.3% (H) | 41.6% (R-w) | 0.0% | 16.2% | 12.2% | 41.6% |
| DEV-03 | 0.0% (G-fix) | 0.0% (O-fix) | 4.1% (H) | 49.3% (R-w) | 0.0% | 8.3% | 12.0% | 54.9% |
| DEV-04 | 0.0% (G-fix) | 10.7% (O-fix) | 4.1% (H) | 66.7% (R-w) | 0.0% | 25.6% | 8.0% | 77.0% |

## 2. Findings on v0 (rule set v2), by source and category

Findings with a weight above 0. Source `wikipedia`: rules 1-9; `extra`: rules 10-13 (not from Wikipedia); `v1`: the rules carried over from rule set v1. A phrase is counted once: a match that lies inside a phrase an earlier rule already counted in the same sentence is skipped (v1 rules first, then the v2 rules in their listed order).

| Source | Category | DEV-01 | DEV-02 | DEV-03 | DEV-04 | Total |
|---|---|---|---|---|---|---|
| wikipedia | significance | 1 | 0 | 1 | 0 | 2 |
| wikipedia | ai_vocab | 3 | 1 | 2 | 2 | 8 |
| wikipedia | negative_parallelism | 5 | 8 | 10 | 7 | 30 |
| wikipedia | corrective_framing | 2 | 0 | 0 | 0 | 2 |
| extra | about_the_document | 5 | 1 | 0 | 1 | 7 |
| extra | staged_opener | 3 | 1 | 0 | 2 | 6 |
| extra | borrowed_authority | 1 | 0 | 0 | 0 | 1 |
| v1 | promo | 1 | 1 | 2 | 1 | 5 |
| v1 | symmetry | 8 | 6 | 6 | 8 | 28 |
| v1 | construction | 2 | 0 | 1 | 1 | 4 |
| **wikipedia** | all | 11 | 9 | 13 | 9 | 42 |
| **extra** | all | 9 | 2 | 0 | 3 | 14 |
| **v1** | all | 11 | 7 | 9 | 10 | 37 |

Share of v0 sentences with at least one finding (weight above 0). The task expected about 13-18% for the Wikipedia rules alone and about 25-40% with the extra rules added:

| Rules | DEV-01 | DEV-02 | DEV-03 | DEV-04 |
|---|---|---|---|---|
| v1 rules (rule set v1) | 12/75 = 16.0% | 5/79 = 6.3% | 8/74 = 10.8% | 4/73 = 5.5% |
| Wikipedia rules only | 12/75 = 16.0% | 10/79 = 12.7% | 11/74 = 14.9% | 10/73 = 13.7% |
| v1 rules (v2 weights) + Wikipedia | 12/75 = 16.0% | 10/79 = 12.7% | 12/74 = 16.2% | 10/73 = 13.7% |
| Wikipedia + extra rules | 19/75 = 25.3% | 12/79 = 15.2% | 11/74 = 14.9% | 12/73 = 16.4% |
| rule set v2 (v1 rules + Wikipedia + extra) | 19/75 = 25.3% | 12/79 = 15.2% | 12/74 = 16.2% | 12/73 = 16.4% |

## 3. Candidates of the revision chains

Accepted candidates passed every deterministic guard and the revision audit; a candidate with several reasons is counted once in the guard / audit / no-gain columns (audit first), as in the dev report. Reason codes count every code of every rejected candidate.

| Task | Chain | Rounds | Stop | Final | Candidates | Accepted | Rejected: guard | Rejected: audit | Rejected: no gain | Reason codes |
|---|---|---|---|---|---|---|---|---|---|---|
| DEV-01 | G-w2 | 2/2 | plateau | G-w2-v1 | 12 | 7 | 5 | 0 | 0 | citation_check 2, guard:terms 3 |
| DEV-02 | G-w2 | 1/2 | plateau | v0 | 6 | 4 | 2 | 0 | 0 | guard:terms 2 |
| DEV-03 | G-w2 | 1/2 | plateau | v0 | 6 | 2 | 3 | 1 | 0 | audit:meaning 1, citation_check 1, guard:terms 2 |
| DEV-04 | G-w2 | 1/2 | plateau | v0 | 6 | 5 | 1 | 0 | 0 | guard:terms 1 |
| DEV-01 | O-w2 | 2/2 | max_rounds | O-w2-v2 | 9 | 7 | 0 | 0 | 2 | no_gain 2 |
| DEV-02 | O-w2 | 2/2 | no_accepted_changes | O-w2-v1 | 12 | 3 | 5 | 1 | 3 | audit:meaning 1, format 2, guard:readability 2, guard:terms 2, no_gain 3, previously_rejected 1 |
| DEV-03 | O-w2 | 2/2 | max_rounds | O-w2-v2 | 15 | 3 | 6 | 0 | 6 | format 4, guard:readability 4, guard:terms 2, no_gain 6, unflagged_changed 2 |
| DEV-04 | O-w2 | 2/2 | no_accepted_changes | O-w2-v1 | 12 | 3 | 4 | 3 | 2 | audit:meaning 3, format 1, guard:citations 1, no_gain 2, previously_rejected 3 |
| DEV-01 | H-w2 | 1/1 | max_rounds | H-w2-v1 | 5 | 1 | 0 | 4 | 0 | audit:claims_preserved 4 |
| DEV-02 | H-w2 | 1/1 | max_rounds | H-w2-v1 | 5 | 2 | 1 | 2 | 0 | audit:citation_attachment_ok 1, audit:claims_preserved 1, audit:no_uncited_new_facts 1, guard:citations 1, guard:length 1, support_audit 1 |
| DEV-03 | H-w2 | 1/1 | max_rounds | H-w2-v1 | 5 | 3 | 0 | 2 | 0 | audit:claims_preserved 2 |
| DEV-04 | H-w2 | 1/1 | max_rounds | H-w2-v1 | 5 | 2 | 0 | 3 | 0 | audit:claims_preserved 3, audit:no_uncited_new_facts 1 |
| DEV-01 | R-w2 | 2/2 | max_rounds | R-w2-v2 | 32 | 25 | 2 | 1 | 4 | audit:new_content 1, citation_check 1, guard:citations 2, guard:readability 2, no_gain 5 |
| DEV-02 | R-w2 | 1/2 | plateau | R-w2-v1 | 16 | 15 | 1 | 0 | 0 | cards_mismatch 1 |
| DEV-03 | R-w2 | 2/2 | max_rounds | R-w2-v2 | 31 | 22 | 2 | 4 | 3 | audit:certainty 4, audit:claims 1, cards_mismatch 2, citation_check 2, guard:citations 1, guard:readability 2, guard:terms 1, no_gain 4, unchanged 1 |
| DEV-04 | R-w2 | 2/2 | max_rounds | R-w2-v2 | 36 | 33 | 0 | 2 | 1 | audit:certainty 2, citation_check 1, no_gain 2 |

O-w2 and the rule negative_parallelism (candidates whose work item had a negative_parallelism finding):

| Task | Such candidates | Accepted | Rejected by the meaning audit (audit:meaning) | Other rejections |
|---|---|---|---|---|
| DEV-01 | 3 | 3 | 0 | 0 |
| DEV-02 | 6 | 2 | 0 | 4 |
| DEV-03 | 12 | 2 | 0 | 10 |
| DEV-04 | 7 | 2 | 2 | 3 |
| all | 28 | 9 | 2 | 17 |

## 4. Three accepted edits (O-w2, before -> after, verbatim)

1. DEV-01, rule `negative_parallelism` (flagged: "rather than"), round 1, work item `section:methodology`
   - before: Using the same holdout period for both sets of metrics will make it possible to compare predictive accuracy and tradable edge directly, rather than treating them as separate questions.
   - after: Using the same holdout period for both sets of metrics will make it possible to compare predictive accuracy and tradable edge directly.
2. DEV-03, rule `significance` (flagged: "is important because"), round 1, work item `section:related_work`
   - before: Our study differs by treating subgraph pooling as a transfer setting and by asking whether a model trained on one graph granularity can generalize to another after minimal adaptation. That comparison is important because transfer may fail not only across datasets, but also across the representation choices that define the benchmark itself.
   - after: Our study treats subgraph pooling as a transfer setting and asks whether a model trained on one graph granularity can generalize to another after minimal adaptation.
3. DEV-01, rule `ai_vocab` (flagged: "practical"), round 1, work item `section:introduction`
   - before: Prior Bitcoin forecasting studies often present directional classification results alongside trading backtests, but the two dimensions are frequently discussed as if they answer the same practical question.
   - after: Prior Bitcoin forecasting studies often pair directional classification results with trading backtests, although the two are not the same question.

All 16 accepted O-w2 edits of a sentence flagged `negative_parallelism` are listed verbatim in `negative_parallelism_edits.md`. In 4 of them "rather than" became "instead of", which rule set v2 does not flag: the construction stays and the score falls.

Problems in accepted O-w2 edits that the guards and the revision audit let through, found by reading the edits (all the negative_parallelism edits above and the three examples; the other accepted edits were not read one by one). Each is logged in `eval/failures.jsonl` (detected by build_agent): 13 case(s), 11 guard_false_negative, 2 status_upgrade.

- DEV-01, `F-20261210-004131-b51f` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, methodology (sentence flagged negative_parallelism): the accepted edit deleted the contrasted half 'rather than forced exposure', which the rule's hint says to keep; the revision audit passed it and the phrase is absent from the final version.
- DEV-01, `F-20261210-004131-efc9` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, methodology (sentence flagged negative_parallelism): the accepted edit deleted the contrasted half 'rather than treating them as separate questions', which the rule's hint says to keep; the revision audit passed it and the phrase is absent from the final version.
- DEV-02, `F-20261210-004131-4620` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, methodology (sentence flagged negative_parallelism): the accepted edit deleted the contrasted half 'rather than as a gain that depends on a particular split or tuning choice', which the rule's hint says to keep; the revision audit passed it and the phrase is absent from the final version.
- DEV-03, `F-20261210-004131-7452` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, related_work (sentence flagged negative_parallelism): the accepted edit deleted the contrasted half 'rather than treating the benchmark as fixed', which the rule's hint says to keep; the revision audit passed it and the phrase is absent from the final version.
- DEV-03, `F-20261210-004131-3dba` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, related_work (sentence flagged negative_parallelism): the accepted edit deleted the contrasted half 'rather than comparing whether a trained model preserves its advantage after moving to another dataset', which the rule's hint says to keep; the revision audit passed it and the phrase is absent from the final version.
- DEV-03, `F-20261210-004230-37d5` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, related_work (section item; sentence flagged significance, 'is important because'): the accepted edit deleted the whole sentence 'That comparison is important because transfer may fail not only across datasets, but also across the representation choices that define the benchmark itself.' The claim is absent from the final version; the section's length ratio was 0.838 (inside the guard's 0.75-1.30) and the revision audit passed it.
- DEV-01, `F-20261210-004431-2f80` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, related_work (section item): the accepted edit deleted the unflagged contrast 'instead of merely raising classification scores' from 'We build on that setup by asking whether stronger directional accuracy actually persists once position sizing and abstention are introduced, instead of merely raising classification scores.' The revision audit passed it; the phrase is absent from the final version.
- DEV-01, `F-20261210-004431-148d` (status_upgrade): Lint v2 experiment, chain O-w2 round 1, conclusion (section item): planned work was rewritten as present-tense statements: 'The conclusion will separate' -> 'This analysis separates', 'the final discussion will assess' -> 'The final discussion assesses', 'It will also summarize' -> 'It also summarizes', 'the conclusion will emphasize that directional accuracy by itself is not sufficient evidence' -> 'directional accuracy alone is not sufficient evidence', and 'This framing is intended to make clear that' was removed. The prompt says planned work stays planned; the guard's status check only looks for result claims; the revision audit passed it.
- DEV-02, `F-20261210-004431-ccf1` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, methodology (section item): two assumptions became plain statements ('We assume that any advantage attributable to sentiment should appear ...' -> 'Any advantage attributable to sentiment should appear ...'; 'We assume that directional correctness is the relevant criterion ...' -> 'Directional correctness is the relevant criterion ...') and the contrast 'instead of generic loss minimization' was deleted. The revision audit passed it; the original wording is absent from the final version.
- DEV-03, `F-20261210-004431-5a38` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, related_work (section item): the attribution was removed: 'That line of work establishes that temporal message passing can improve transaction-level illicit detection ...' -> 'Temporal message passing can improve transaction-level illicit detection ...', so the claim now reads as the paper's own. The revision audit passed it.
- DEV-03, `F-20261210-004431-0c18` (status_upgrade): Lint v2 experiment, chain O-w2 round 1, conclusion paragraph 1: the planned framing became a general claim: 'Rather than treating performance on a single benchmark as sufficient evidence of generalization, we will frame transfer as a stricter test of whether ...' -> 'Performance on a single benchmark is not sufficient evidence of generalization, and transfer is a stricter test of whether ...'. The revision audit passed it.
- DEV-04, `F-20261210-004431-bc07` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, experiments (section item): the claim 'This comparison is necessary because' was deleted: 'This comparison is necessary because prior work has argued that citation recall ...' -> 'Prior work has argued that citation recall ...'. The revision audit passed it; the phrase is absent from the final version.
- DEV-01, `F-20261210-004431-3df1` (guard_false_negative): Lint v2 experiment, chain O-w2 round 1, introduction (section item; 'practical' flagged ai_vocab): the statement about how prior studies frame the two dimensions was replaced: '... but the two dimensions are frequently discussed as if they answer the same practical question.' -> '... although the two are not the same question.' The revision audit passed it.

## 5. Verdict (criteria fixed before the run)

"Feasible" (可行): the final version passed the guards and the audit (every edit in it was accepted by both) and the GPTZero AI probability of the whole text is at most 50% on both scanned tasks (DEV-01, DEV-04). "Promising" (有苗头): on some task the AI probability fell by at least 10 percentage points against that task's v0. Otherwise "not feasible" (不可行).

| Arm | GPTZero DEV-01 (v0 -> arm) | GPTZero DEV-04 (v0 -> arm) | Verdict |
|---|---|---|---|
| B0 | 100.0% -> 100.0% | 100.0% -> 100.0% | 不可行 (not feasible) |
| v0 | 100.0% -> 100.0% | 100.0% -> 100.0% | 不可行 (not feasible) |
| G | 100.0% -> not scanned | 100.0% -> 100.0% (final = v0: v0's scan) | 不可行 (not feasible) |
| O | 100.0% -> 100.0% | 100.0% -> 100.0% | 不可行 (not feasible) |
| H | 100.0% -> not scanned | 100.0% -> not scanned | 不可行 (not feasible): not scanned |
| R | 100.0% -> 100.0% | 100.0% -> 100.0% | 不可行 (not feasible) |

## 6. Cost of the chains

OpenAI cost of each `<arm>-w2` chain as recorded in its loop report (calls answered from the cache cost $0).

| Task | G-w2 | O-w2 | H-w2 | R-w2 | Task total |
|---|---|---|---|---|---|
| DEV-01 | $0.0000 | $0.0265 | $0.0584 | $0.0577 | $0.1427 |
| DEV-02 | $0.0000 | $0.0241 | $0.0602 | $0.0003 | $0.0845 |
| DEV-03 | $0.0000 | $0.0321 | $0.0561 | $0.0419 | $0.1301 |
| DEV-04 | $0.0000 | $0.0243 | $0.0677 | $0.0516 | $0.1436 |
| all |  |  |  |  | $0.5010 |

