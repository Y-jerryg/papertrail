---
id: section_write
version: v2
role: writer
output: text
description: draft node, one call per body section (docs/PROMPTS_V1.md section 9). Changes made before the first real run (DEVLOG step 07) - the parts shared by the five section calls (title, idea, terminology, protected terms, novelty check, the plan of the whole paper, the requirements) come first and the section's own material (name, length, goal, claims, evidence, section_specific line) last, so the shared prefix can be served from OpenAI's prompt cache (SPEC section 6); the protected terms and the novelty check are shown; "do not call the proposed work novel or the first" was added (the novelty check is no proof of novelty, D-051). Neutral academic-writing requirements only, no style rules (D-007). Code checks bullets and headings, the word budget, citation keys outside the section's evidence, malformed or misplaced markers and result claims in planned sections (one rewrite with text_retry). v2 (after the first real run, DEVLOG step 07, run 20261203-195706-dev-01-b224) - markers name source keys, never evidence ids (Experiments cited [@E06-2] and was deleted down to 110 words); no source keys in the running text (Related Work wrote 'S01 predicts ...'); a cited sentence states only what the cited work did, our plan goes in separate sentences without a marker (positioning sentences such as 'Compared with S01, our study will ... [@S01]' were judged on the plan part and deleted).
---
Write one section of a research paper draft. The plan of the whole paper comes first; the section to write and its material follow.

Paper title: {title}
Idea: {one_line}
Fixed terminology (use these exact names): {terminology}
Protected terms (never reword them): {protected_terms}
Novelty check of the idea: {novelty}
What the sections of the paper say (section | goal | claims), for consistency:
{context}

Requirements
- Plain paragraphs. No bullet lists, no headings.
- Cite with markers that hold source keys, such as [@S03] or [@S03; @S07]: the key in the second column of the evidence table below, never an evidence id such as E03-2. Use one marker per sentence, right before its final punctuation, and only the source keys of the evidence listed below. Every statement about prior work needs a marker.
- Refer to prior work in words (for example "one study" or "work on sentiment features"); never write a source key or an evidence id in the running text.
- A sentence with a citation marker states only what the cited work did or found. Say what we propose, plan or expect in separate sentences without a marker.
- Any number about prior work must appear in the evidence quote of the source you cite for it.
- The work is proposed, not carried out. Say what will be done and what would count as support. Do not state or imply results of our own method. No invented numbers.
- Do not call the proposed work novel or the first; follow any novelty warning above.
- Put the evidence in your own words; do not copy the quotes.

Section to write: {section_title}
Length: {min_words} to {max_words} words.
Goal of this section: {goal}
Claims to cover, in a sensible order (id | kind | text | evidence ids):
{claims}
Evidence you may rely on (evidence id | source key | paraphrase | quote):
{evidence}
{section_specific}
Return only the section text.
