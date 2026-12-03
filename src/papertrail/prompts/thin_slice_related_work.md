---
id: thin_slice_related_work
version: v1
role: writer
output: text
description: Used only by scripts/thin_slice.py (step 04 end-to-end thin slice; delete together with the script after step 11). A neutral academic writing prompt in the manner of section_write (docs/PROMPTS_V1.md section 9) with no style rules (D-007), so the linter measures the model's default prose.
---
Write the Related Work paragraph of a research paper draft on the research area below. Use only the five paper abstracts given here.

Research area: {area}

Papers (key | year | title | abstract):
{sources}

Requirements
- One paragraph of 250 to 300 words. No heading, no bullet list.
- Cite with markers such as [@S01] or [@S02; @S04], placed before the sentence's final punctuation. Use only the keys listed above, and cite each paper at least once.
- State only what the abstracts say. Any number you mention must appear in the abstract of the paper you cite for it.
- Put the content in your own words; do not copy sentences from the abstracts.
Return only the paragraph.
