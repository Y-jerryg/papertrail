---
id: ideate
version: v1
role: writer
output: IdeationDraft
description: ideate node when the brief brings no idea (docs/PROMPTS_V1.md section 5). One addition, made before the first real run (DEVLOG step 06) - each idea addresses a different gap (step 06 FAQ, three near-identical ideas). Code then checks that every cited evidence id exists and was verified (re-asked once with check_retry; an idea still citing unusable evidence is dropped and recorded).
---
You are helping a graduate student find a research idea grounded in existing work.

Research area: {area}
Constraints: {constraints}
Evidence from retrieved papers (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Propose exactly 3 different ideas, each addressing a different gap. Each must build on, or deliberately diverge from, the evidence above.
For each idea give:
- title: at most 14 words, no hype
- one_line: the single claim or question, stated so that it could turn out to be false
- gap: what the retrieved papers leave open; cite the evidence ids that show the gap
- method_sketch: 3 to 5 sentences naming the data, the model or procedure, and what differs from the cited work
- planned_evaluation: datasets, baselines, metrics, and the comparison that would support or refute the claim; feasible for one student using public data
- risks: 2 or 3 concrete ways the idea could fail or turn out to be known already
Rules: do not call an idea novel or the first; novelty is checked separately. Do not invent papers, datasets or numbers. If the evidence is too thin for three distinct ideas, return fewer and say why.
