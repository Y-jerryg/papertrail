---
id: revise_targeted_block
version: v1
role: writer
output: text
description: Strategy O, paragraph work item (docs/PROMPTS_V1.md section 14, copied verbatim). The code fills in the linter's sentence-level findings and the numbers, citation markers and protected terms that must survive; the quality guard checks the result. First used by scripts/thin_slice.py (step 04), reused by step 09.
---
You are editing one paragraph of a research paper draft. A style linter flagged specific problems. Fix only those and leave everything else word for word.

Section: {section}
Paragraph:
"""{text}"""

Flagged problems (sentence number | problem | flagged text | what to do):
{findings}

Hard constraints
- Keep every number and unit exactly, attached to the same statement: {numbers}
- Keep every citation marker exactly, attached to the same statement: {cite_markers}
- Keep these terms unchanged: {protected_terms}
- Do not add facts, examples, results or citations. Do not make any claim stronger or weaker. Planned work stays planned.
- Do not swap a flagged word for another word of the same kind (for example "crucial" for "vital"). Either state the concrete fact the phrase stood in for, using only information already in this paragraph, or delete the phrase.
- A flagged list of three stays if all three items are factual and needed; otherwise keep only the items the paragraph actually uses.
- No typos, no unusual characters, no broken grammar.
- Keep the length within 20% of the original.
Return only the revised paragraph.
