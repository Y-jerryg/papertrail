---
id: abstract_write
version: v1
role: writer
output: text
description: draft node, the abstract, written last from the five body sections (docs/PROMPTS_V1.md section 10). One addition made before the first real run (DEVLOG step 07) - the novelty check and "do not call the proposed work novel or the first" (as in section_write). Code checks one paragraph, no bullets or headings, the word budget, no citation markers and no result claims (one rewrite with text_retry).
---
Write the abstract of a research paper draft in {min_words} to {max_words} words, as one paragraph.
Title: {title}
The paper's sections:
{sections_text}
State the problem, what existing work leaves open, what is proposed, and how it will be evaluated. The work is proposed, not carried out: do not state or imply results. Do not include citation markers. Use the paper's terminology exactly: {terminology}
Novelty check of the idea: {novelty}
Do not call the proposed work novel or the first; follow any novelty warning above.
Return only the abstract.
