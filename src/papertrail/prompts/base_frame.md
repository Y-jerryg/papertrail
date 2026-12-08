---
id: base_frame
version: v1
role: base
output: text
description: Build step 09D (detector probe) - not an instruction. It is the opening of a document that a base (not instruction-tuned) language model continues, sent to Ollama in raw mode without any chat template. The frame is a paper title, an anonymous author line as on a double-blind submission (no person is named), two human-written reference paragraphs from eval/human_refs/calib as the text that came before (the same pool and the same copy check as strategy R), then target_opening and lead. target_opening is the heading of the target section followed by a blank line, or empty when the target paragraph continues the section of the two paragraphs; the later probe levels put the author's notes there as well. lead is the first words of the paragraph to write; the model's continuation up to the first blank line is the sample.
---
{title}

Anonymous Author(s)
Paper under double-blind review

{prior_heading}

{exemplar_1}

{exemplar_2}

{target_opening}{lead}
