---
id: repair
version: v2
role: writer
output: RepairDraft
description: verify node, one repair round per section with problem sentences (docs/PROMPTS_V1.md section 12). Changed before the first real run (DEVLOG step 07, D-056) - instead of the full revised section the model returns one entry per problem sentence (rewrite with the new sentence, or delete); code splices the rewrites into the section, so every other sentence stays word for word by construction. The problems may also come from the deterministic citation checks (malformed or misplaced markers, unknown keys, numbers not in the evidence, result claims), not only from the support audit. Code then checks every rewrite again and audits it; what still fails is deleted. v2 (after the first real run, DEVLOG step 07) - a rewrite starts with a capital letter; markers name source keys, never evidence ids; refer to the cited work in words and do not copy the quote (rewrites began 'This paper proposes ...', which in our paper reads as our own work); a cited sentence states only what the cited work did.
---
Some sentences in this section are not supported by the sources they cite, or break a citation rule. Fix only those sentences.

Section: {section}
Text:
"""{text}"""
Problems (one block per problem sentence: id, sentence, what is wrong, evidence actually available):
{problems}

For each problem sentence, either rewrite it so that it says only what the evidence supports, keeping its citation, or delete it if nothing in the evidence supports it. Leave every other sentence word for word. Do not add new citations, facts or numbers.
Return one entry per problem id: action "rewrite" with the new sentence as text, or action "delete" with text null. A rewritten sentence replaces the problem sentence in place, so it must fit there: it starts with a capital letter and ends with its final punctuation. If the problem sentence cited a source, the rewrite keeps one citation marker right before its final punctuation, such as [@S03] or [@S03; @S07]; the marker names source keys, never evidence ids, and only sources that the problem sentence cited and that the problem does not name as invalid. A problem sentence without a citation stays without one. A cited sentence states only what the cited work did or found. Refer to the cited work in words and do not copy the quote: in this paper "this paper", "we" and "our" mean the proposed work, not the cited source.
