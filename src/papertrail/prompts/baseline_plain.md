---
id: baseline_plain
version: v1
role: writer
output: text
description: Baseline B0 of the evaluation (docs/PROMPTS_V1.md section 17, copied verbatim) - the course's "plain ChatGPT/Claude with the same prompt". One writer call per brief, no tools, no evidence, no loop. The idea_line variable is the word Idea, a colon and the brief's idea when the brief brings one, otherwise empty. Must not change after the freeze tag.
---
Write a research paper draft on the following topic.
Topic: {area}
{idea_line}
Target venue: {target_venue}
The draft must contain these sections: Abstract, Introduction, Related Work, Methodology, Experiments, Conclusion. Length: about {words} words. Include citations to related work and a reference list.
