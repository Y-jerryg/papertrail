---
id: evidence_extract
version: v1
role: judge
output: EvidenceExtractionDraft
description: read node (docs/PROMPTS_V1.md section 4, copied verbatim). Code then checks that every quote is a verbatim substring of the text (whitespace and Unicode normalised) and drops the rest.
---
Extract evidence from one paper for a literature-grounded draft.

Paper: {title} ({year}, {venue})
Text (the only text you may quote):
"""{text}"""

Return 2 to 5 items. For each item:
- quote: copied character for character from the text above. One clause or sentence, at most 40 words. Do not fix typos, do not join distant parts, do not add ellipses.
- kind: finding | method | dataset | limitation | definition | background
- paraphrase: one plain sentence stating what the quote establishes, adding nothing the quote does not say.
If the text has no usable statement, return an empty list.
