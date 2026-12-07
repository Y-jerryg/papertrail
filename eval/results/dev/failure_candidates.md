# Candidate failure cases (dev)

10 case(s) chosen by `papertrail eval report` to cover as many failure types as possible (PROTOCOL section 7). They are candidates: pick at least 10 for the evaluation report, including ones that are not fixed, and write each analysis yourself.

## 1. revision_rejected_hard (F-20261207-170623-3d91)

- Stage: style_loop; severity 1; detected by guard; status open
- Run: 20261207-164027-dev-04-48c4; task: DEV-04; evidence: runs/20261207-164027-dev-04-48c4/chains/R5/candidates/r3/experiments-p2.json
- Summary: Strategy R round 3, experiments-p2, candidate 3: rejected (guard:citations). guard:citations: citation keys changed: missing ['S04', 'S07'], added []. Original: 'On the annotated subset, we will measure precision, recall, and F1 for claim-support detection against the human labels. We will also use expert annotations and supporting evidence to compare automatic judgments against...' Candidate: 'Using expert annotations and supporting evidence, we will compare automatic judgments against human labels, following related work on faithfulness and relevance evaluation and on fine-grained scientific claim verificatio...'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 2. no_gain (F-20261203-181248-2663)

- Stage: thin_slice; severity 2; detected by runtime; status open
- Run: 20261203-181248-dev-01-ae83; task: DEV-01; evidence: runs/20261203-181248-dev-01-ae83/thin_slice/summary.json
- Summary: thin slice: weighted style issues unchanged at 2.5; the density moved 9.88 -> 9.8 only through the word count (253 -> 255); still flagged: ['sentence 7: triad_weak']
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 3. revision_rejected_audit (F-20261207-170623-9115)

- Stage: style_loop; severity 1; detected by audit; status open
- Run: 20261207-164027-dev-04-48c4; task: DEV-04; evidence: runs/20261207-164027-dev-04-48c4/chains/R5/candidates/r3/conclusion-p1.json
- Summary: Strategy R round 3, conclusion-p1, candidate 1: rejected (audit:certainty). audit:certainty: certainty_preserved is false (Certainty/strength changed for card 3: original says the metric "can serve" (conditional possibility), but rewrite says "we suggest that it will be" (more committed/stronger future claim).). Original: 'Reliable attribution matters because citation errors can undermine trust and leave readers with misplaced confidence in retrieval-augmented systems, and accurate citations are central to guiding readers toward evidence [...' Candidate: 'Reliable attribution matters because citation errors can weaken trust and leave readers with misplaced confidence in retrieval-augmented systems, while accurate citations direct readers toward the evidence [@S01; @S17]....'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 4. claim_unsupported (F-20261204-042924-b66e)

- Stage: verify; severity 2; detected by audit; status open
- Run: 20261204-025414-dev-01-b542; task: DEV-01; evidence: runs/20261204-025414-dev-01-b542/verify_report.json
- Summary: introduction sentence deleted from v0: 'Related studies have also tended to emphasize technical indicators, sentiment, or broader market variables, but the feature sets are not consistently organized around public derivatives microstructure signals [@S01; @S02; @S05; @S20].'. Problem: the support audit judged it unsupported: S01 emphasizes “popular technical indicators … momentum, volume, and sentiment,” S02 discusses “Bitcoin market sentiment and technical analysis measures,” and S20 focuses on constructing “new indicators” from blockchain node data, but none of the provided evidence mentions “public derivatives microstructure signals,” only that feature sets aren’t organized around them.. Why deleted: after the repair the support audit judged it unsupported: S01 emphasizes “a multitude of popular technical indicators” and S20 builds “new indicators…based on public data obtained from th...
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 5. readability_out_of_band (F-20261207-170623-54c8)

- Stage: style_loop; severity 1; detected by guard; status open
- Run: 20261207-164027-dev-04-48c4; task: DEV-04; evidence: runs/20261207-164027-dev-04-48c4/chains/R5/candidates/r3/introduction-p2.json
- Summary: Strategy R round 3, introduction-p2, candidate 2: rejected (guard:readability). guard:readability: readability: grade shift too large (4.49). Original: 'These findings suggest that strong-looking citations do not guarantee that every statement in an answer is actually supported. Existing factuality metrics such as FActScore and citation recall can also overestimate factu...' Candidate: 'Existing factuality metrics such as FActScore and citation recall can also overestimate factuality when paragraphs contain entity ambiguity or other cases that are difficult to judge as a whole, which motivates a finer-g...'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 6. other (F-20261207-170546-2b5b)

- Stage: style_loop/R5; severity 3; detected by runtime; status open
- Run: 20261207-162355-dev-01-8e63; task: DEV-01; evidence: runs/20261207-162355-dev-01-8e63/failures/style_loop_R5_20261207T170546730573Z.json
- Summary: Stage style_loop/R5 failed and the run stopped there: ArchiveError: 'chains/R5/cards/r1/introduction.json' points outside run 20261207-162355-dev-01-8e63
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 7. score_regression (F-20261207-170548-fc57)

- Stage: style_loop; severity 1; detected by runtime; status open
- Run: 20261207-164027-dev-04-48c4; task: DEV-04; evidence: runs/20261207-164027-dev-04-48c4/chains/G5-fix/loop_report.json
- Summary: Strategy G round 4: plateau. D 9.0642 -> 9.1043 (rose; at least 3% needed) with 2 accepted candidate(s) (section:methodology, section:experiments); the round's version is archived with accepted=false and the chain went on from it (--keep-going, an experiment chain).
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 8. evidence_not_verbatim (F-20261207-163326-d70a)

- Stage: read; severity 1; detected by guard; status open
- Run: 20261207-163253-dev-03-8dec; task: DEV-03; evidence: runs/20261207-163253-dev-03-8dec/evidence_report.json
- Summary: S07 item 4: quote dropped, not in the text, even ignoring case, punctuation and spacing (reworded or joined): 'Our experimental results show that the proposed GCN model gives the accuracy 98.5%, the AUC 0.9444 and the RMSE 0.1123, which concludes that our GCN is better than the existing models.'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 9. number_mismatch (F-20261207-160946-f739)

- Stage: verify; severity 1; detected by guard; status open
- Run: 20261207-160906-dev-01-f175; task: DEV-01; evidence: runs/20261207-160906-dev-01-f175/verify_report.json
- Summary: related_work sentence repaired before v0: 'A more direct comparison appears in a 2025 note that evaluated Bitcoin trading performance using LightGBM and LSTM alongside EMA crossover and MACD+ADX rules [@S08].'. Problem: the number(s) 2025 appear in no evidence quote of the cited source(s) S08. Repaired as: 'A more direct comparison appears in a note that evaluated Bitcoin trading performance using LightGBM and LSTM alongside EMA crossover and MACD+ADX rules [@S08].'
- Recorded root cause: (none recorded)
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.

## 10. guard_false_positive (F-20261207-163853-a426)

- Stage: style_loop; severity 3; detected by build_agent; status open
- Run: 20261207-162649-dev-02-8aad; task: DEV-02; evidence: runs/20261207-162649-dev-02-8aad/chains/O/audit/revision_r1.json
- Summary: The revision audit answered every pair, but its verdicts were thrown away and the candidates rejected as audit:missing. The judge returns the pair id as the whole heading it was shown, e.g. 'Pair 1 (Introduction, paragraph 2)'; normalize_pair_id only strips a leading 'Pair' and trailing punctuation, so the id is '1 (Introduction, paragraph 2', which is not the asked id '1'. The re-ask gets the same ids. In tonight's dev runs (E3 and E1) this hit 13 candidates in four audit calls: DEV-01 chain O round 2 (3) and its replay O5 (3), DEV-02 chain O round 1 (4, every candidate that reached the audit, so the chain stopped with no_accepted_changes) and DEV-03 chain G round 1 (3). Reading the archived replies by the leading number: 8 of the 13 verdicts pass all three checks, 5 fail one. Found by the build agent; the counts come from the archived audit files.
- Recorded root cause: nodes/revision.py normalize_pair_id does not handle an id followed by the heading's parenthesis. Present since step 09 (the 12/04 case F-20261204-001713-6542 was the same symptom; B-016 guessed at key order). Strategies O and G use this audit; H and R have their own.
- Recorded fix: (none recorded)

Analysis (to be written by a person): what happened; in which stage; root cause; did the system catch it itself (guard or audit); what would change with more time.
