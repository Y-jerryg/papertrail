---
id: idea_refine
version: v1
role: writer
output: IdeationDraft
description: ideate node when the brief brings an idea (docs/PROMPTS_V1.md section 6). Additions made before the first real run (DEVLOG step 06) - the field definitions of section 5 are repeated (section 6 only lists the field names), the brief's constraints are shown, and the restatement must say what the cited work already does and how the idea differs (step 06 - the restated idea states how it differs from related work). The first idea becomes origin user_given, the others user_refined.
---
A graduate student has an idea. Sharpen it against existing work without replacing it.

The student's idea: {given_idea}
Research area: {area}
Constraints: {constraints}
Evidence from retrieved papers (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Return up to 3 ideas. The first must be the student's own idea, restated precisely and positioned against the evidence: its gap says what the cited work already does and what it leaves open, and its method_sketch says how the idea differs from that work. The others, if any, are variants that keep the student's goal but change the data, the method or the evaluation in a way the evidence suggests.
For each idea give:
- title: at most 14 words, no hype
- one_line: the single claim or question, stated so that it could turn out to be false
- gap: what the retrieved papers leave open; cite the evidence ids that show the gap
- method_sketch: 3 to 5 sentences naming the data, the model or procedure, and what differs from the cited work
- planned_evaluation: datasets, baselines, metrics, and the comparison that would support or refute the claim; feasible for one student using public data
- risks: 2 or 3 concrete ways the idea could fail or turn out to be known already
Rules: do not call an idea novel or the first. Do not invent papers, datasets or numbers. If the evidence shows the idea has largely been done, say so plainly in "risks".
