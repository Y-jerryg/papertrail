# Candidate failure cases (dev)

10 case(s) chosen by `papertrail eval report` to cover as many failure types as possible (PROTOCOL section 7). They are candidates: pick at least 10 for the evaluation report, including ones that are not fixed, and write each analysis yourself.

## 1. no_gain (F-20261203-181248-2663)

- Stage: thin_slice; severity 2; detected by runtime; status open
- Run: 20261203-181248-dev-01-ae83; task: DEV-01; evidence: runs/20261203-181248-dev-01-ae83/thin_slice/summary.json
- Summary: thin slice: weighted style issues unchanged at 2.5; the density moved 9.88 -> 9.8 only through the word count (253 -> 255); still flagged: ['sentence 7: triad_weak']
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 2. revision_rejected_hard (F-20261210-014055-1e8d)

- Stage: style_loop; severity 1; detected by guard; status open
- Run: 20261207-164027-dev-04-48c4; task: DEV-04; evidence: runs/20261207-164027-dev-04-48c4/chains/R5-v2/candidates/r4/experiments-p2.json
- Summary: Strategy R round 4, experiments-p2, candidate 3: rejected (guard:citations). guard:citations: citation keys changed: missing ['S04', 'S07'], added []. Original: 'On the annotated subset, we will measure precision, recall, and F1 for claim-support detection against the human labels. We will also use expert annotations and supporting evidence to compare automatic judgments against...' Candidate: 'On the annotated subset, we will measure precision, recall, and F1 for claim-support detection against the human labels, while expert annotations and supporting evidence will be used to compare automatic judgments agains...'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 3. revision_rejected_audit (F-20261208-011908-5dff)

- Stage: probe; severity 2; detected by audit; status accepted_limitation
- Run: -; task: DEV-01; evidence: eval/results/probe/generation/B3/P-A.json
- Summary: Step 09D B3, P-A: the paragraph stitched from base-model sentences passes the strict guard (numbers, terms, citation keys) but fails all five audit checks. Sentence 1 turns 'a note that evaluated ... [@S08]' into 'We will evaluate ... [@S08]', so the citation is attached to the authors' own plan; sentence 3 invents 'the actual physical trading of cryptocurrency is blocked by regulation'.
- Recorded root cause: The note of sentence 1 ('Related-work note: evaluate Bitcoin trading; ...') lost who did the work, and a base model continues plausibly rather than faithfully; the sentence checks see numbers and terms, not meaning.
- Recorded fix: None: the audit is what caught it. Probe reported as not moved.

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 4. claim_unsupported (F-20261204-042924-b66e)

- Stage: verify; severity 2; detected by audit; status open
- Run: 20261204-025414-dev-01-b542; task: DEV-01; evidence: runs/20261204-025414-dev-01-b542/verify_report.json
- Summary: introduction sentence deleted from v0: 'Related studies have also tended to emphasize technical indicators, sentiment, or broader market variables, but the feature sets are not consistently organized around public derivatives microstructure signals [@S01; @S02; @S05; @S20].'. Problem: the support audit judged it unsupported: S01 emphasizes “popular technical indicators … momentum, volume, and sentiment,” S02 discusses “Bitcoin market sentiment and technical analysis measures,” and S20 focuses on constructing “new indicators” from blockchain node data, but none of the provided evidence mentions “public derivatives microstructure signals,” only that feature sets aren’t organized around them.. Why deleted: after the repair the support audit judged it unsupported: S01 emphasizes “a multitude of popular technical indicators” and S20 builds “new indicators…based on public data obtained from th...
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 5. readability_out_of_band (F-20261210-014055-5cd5)

- Stage: style_loop; severity 1; detected by guard; status open
- Run: 20261207-164027-dev-04-48c4; task: DEV-04; evidence: runs/20261207-164027-dev-04-48c4/chains/R5-v2/candidates/r4/methodology-p3.json
- Summary: Strategy R round 4, methodology-p3, candidate 3: rejected (guard:readability). guard:readability: readability: grade shift too large (3.32). Original: 'We will compare this method against baseline citation-quality scores computed on the same responses, including citation recall and FActScore-style support measures, together with related faithfulness-style metrics. This...' Candidate: 'We will compare this method against baseline citation-quality scores computed on the same responses, including citation recall and FActScore-style support measures, together with related faithfulness-style metrics, using...'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 6. score_regression (F-20261210-013918-3cab)

- Stage: style_loop; severity 1; detected by runtime; status open
- Run: 20261207-164027-dev-04-48c4; task: DEV-04; evidence: runs/20261207-164027-dev-04-48c4/chains/G5-v2/loop_report.json
- Summary: Strategy G round 4: plateau. D 11.0240 -> 11.0728 (rose; at least 3% needed) with 2 accepted candidate(s) (section:methodology, section:experiments); the round's version is archived with accepted=false and the chain went on from it (--keep-going, an experiment chain).
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 7. other (F-20261207-170546-2b5b)

- Stage: style_loop/R5; severity 3; detected by runtime; status open
- Run: 20261207-162355-dev-01-8e63; task: DEV-01; evidence: runs/20261207-162355-dev-01-8e63/failures/style_loop_R5_20261207T170546730573Z.json
- Summary: Stage style_loop/R5 failed and the run stopped there: ArchiveError: 'chains/R5/cards/r1/introduction.json' points outside run 20261207-162355-dev-01-8e63
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 8. guard_false_negative (F-20261210-004431-bc07)

- Stage: style_loop; severity 2; detected by build_agent; status open
- Run: 20261207-164027-dev-04-48c4; task: DEV-04; evidence: runs/20261207-164027-dev-04-48c4/chains/O-w2/versions/O-w2-v1.json; runs/20261207-164027-dev-04-48c4/chains/O-w2/audit/revision_r1.json
- Summary: Lint v2 experiment, chain O-w2 round 1, experiments (section item): the claim 'This comparison is necessary because' was deleted: 'This comparison is necessary because prior work has argued that citation recall ...' -> 'Prior work has argued that citation recall ...'. The revision audit passed it; the phrase is absent from the final version.
- Recorded root cause: Likely (not verified): the strategy-O prompts allow deleting a flagged phrase, the work item was a whole section, and the revision audit did not treat this change as a change of meaning.
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 9. evidence_not_verbatim (F-20261207-163326-d70a)

- Stage: read; severity 1; detected by guard; status open
- Run: 20261207-163253-dev-03-8dec; task: DEV-03; evidence: runs/20261207-163253-dev-03-8dec/evidence_report.json
- Summary: S07 item 4: quote dropped, not in the text, even ignoring case, punctuation and spacing (reworded or joined): 'Our experimental results show that the proposed GCN model gives the accuracy 98.5%, the AUC 0.9444 and the RMSE 0.1123, which concludes that our GCN is better than the existing models.'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 10. number_mismatch (F-20261207-160946-f739)

- Stage: verify; severity 1; detected by guard; status open
- Run: 20261207-160906-dev-01-f175; task: DEV-01; evidence: runs/20261207-160906-dev-01-f175/verify_report.json
- Summary: related_work sentence repaired before v0: 'A more direct comparison appears in a 2025 note that evaluated Bitcoin trading performance using LightGBM and LSTM alongside EMA crossover and MACD+ADX rules [@S08].'. Problem: the number(s) 2025 appear in no evidence quote of the cited source(s) S08. Repaired as: 'A more direct comparison appears in a note that evaluated Bitcoin trading performance using LightGBM and LSTM alongside EMA crossover and MACD+ADX rules [@S08].'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.
