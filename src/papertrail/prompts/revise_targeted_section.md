---
id: revise_targeted_section
version: v1
role: writer
output: text
description: Strategy O, section work item (docs/PROMPTS_V1.md section 15). Used when the linter found a section-level problem (uniform sentence or paragraph lengths, uniform paragraph shape, connector density, em-dash density); the section's sentence-level findings are fixed in the same call, so section and paragraph work items never overlap (D-062). The code fills in the measurements behind each finding (for example the sentence lengths and their coefficient of variation), every number, every citation marker with the sentence it sits on, and the protected terms of the text; the quality guard, the citation checks and the revision audit check the result. Changed from PROMPTS_V1 before the first real run (DEVLOG step 09) - one added line "An abstract stays a single paragraph." (the abstract is one paragraph by design, and a split abstract is rejected by the format check).
---
You are editing one section of a research paper draft. Its paragraphs and sentences are too uniform in shape.

Section: {section}
Text:
"""{text}"""

Measured problems:
{findings}
Sentence-level problems to fix at the same time (sentence | problem | flagged text | what to do):
{sentence_findings}

Reshape the section: join sentences that belong together, split overloaded ones, and let paragraph length follow how much there is to say. You may move a sentence only within its paragraph, and merge or split paragraphs. An abstract stays a single paragraph. Most sentences should start with their subject rather than a connective.

Hard constraints
- Keep every number, unit and citation marker exactly, attached to the same statement: {numbers}; {cite_markers}
- Keep these terms unchanged: {protected_terms}
- Do not add or remove facts, results or citations. Do not make any claim stronger or weaker. Planned work stays planned.
- No typos, no unusual characters, no broken grammar. Keep the length within 20% of the original.
Return only the revised section text, paragraphs separated by a blank line.
