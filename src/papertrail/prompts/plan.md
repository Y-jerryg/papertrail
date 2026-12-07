---
id: plan
version: v5
role: writer
output: PlanDraft
description: plan node (docs/PROMPTS_V1.md section 8). Additions made before the first real run (DEVLOG step 07) - the idea is shown with its novelty check (status, score, rationale, closest prior work with titles), the novelty_claim_forbidden flag and the pick warnings, so that Related Work can position the idea against the closest prior work; a source list (key, year, title); the results the user has actually obtained (observed_system_result is allowed only with them); no novelty claims. Code then checks claim kinds against evidence, the experiments kinds, that every evidence id exists, the claim counts and that the closest prior work is cited in related_work (re-asked once with check_retry; claims still breaking a rule are dropped and recorded). v2 (after the first real run, DEVLOG step 07) - claim texts carry no source keys or evidence ids (the section writers copied 'S01 predicts ...' from the plan into the running text). v3 (step 09C, A3; runs 20261204-045400-dev-01-b801 and ...-3496) - terminology names are written in sentence case, because the plan returned names such as 'Mixed-Feature Model' and 'On-Chain Metrics', and the section writers, told to use the exact names, capitalised these common noun phrases all through v0. v4 (step 09C, A4; BLOCKERS B-015, run 20261204-025414-dev-01-b542) - the claim pair (what the paper did, how we differ) is asked for the two closest papers only and one literature_fact claim for any further one, because three pairs plus general positioning do not fit into 4 to 8 claims and the model split Related Work in two or returned 9 to 12 claims. The code check that every closest paper with evidence is cited in related_work is unchanged. v5 (step 09C, first real run of strategy R, run 20261207-160150-dev-01-2ac0) - the examples of v3 are gone and names carry no leading article, because the plan echoed them ('the predictive model', 'the trading rule', 'held-out test set' became terminology names) and a name with its article is a protected term no rewrite can keep word for word at the start of a sentence or after 'a'; the sentence about a concept of its own states up front the rule that code re-asked for in the same run, where several metrics were all filed under one concept such as 'evaluation metric' and all but the first were dropped.
---
Plan a research paper draft for the idea below. The work is proposed, not carried out.

Idea, with the result of its novelty check against retrieved papers (JSON):
{idea_json}

Sources (key | year | title):
{sources}

Evidence (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Results the user has actually obtained: {user_results}

Return:
- title
- terminology: canonical names for the method, the datasets and the metrics, to be used identically in every section. Write each name the way it appears in the middle of a sentence, without a leading article: lower case, except proper nouns and acronyms. A descriptive phrase is not a proper name. Every entry needs a concept of its own: several metrics, models or data sets are several concepts, each described by what sets it apart, never the same label twice.
- protected_terms: names and acronyms that must never be reworded
- for each section (introduction, related_work, methodology, experiments, conclusion): a one-sentence goal and 4 to 8 claims
Each claim has: text (one sentence), kind, evidence_ids.
- kind "literature_fact" or "observed_external_result": a statement about prior work. It must list at least one evidence id, and the evidence must actually say it.
- kind "proposal": what we propose. kind "hypothesis": what we expect and why. kind "planned_experiment": what will be measured and how.
- kind "observed_system_result": only for results the user has actually obtained, listed above. If none are listed, never use it.
- The experiments section may only contain "planned_experiment" and "hypothesis" claims.
- Related work positions the idea against the closest prior work named by the novelty check, which lists it closest first. For each of the two closest papers, one literature_fact claim says what it did (with its evidence ids) and a proposal claim says how our idea differs. For any further paper named there, one literature_fact claim (with its evidence ids) is enough. Related work stays within its 4 to 8 claims like every other section.
- Do not call the idea novel or the first anywhere: the novelty check is not proof of novelty. If novelty_claim_forbidden is true, present the work as a re-examination of the closest prior work.
Write claim texts without source keys or evidence ids; the evidence_ids field links a claim to its evidence. Do not include results of our own method anywhere. Do not include a claim that needs evidence you were not given. Write evidence ids exactly as listed.
