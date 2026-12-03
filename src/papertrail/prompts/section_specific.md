---
id: section_specific
version: v1
description: The {section_specific} line of section_write for each body section (docs/PROMPTS_V1.md section 9), as a YAML mapping from section name to text; introduction and conclusion have none. Loaded by nodes/draft.py, not sent on its own. Its id, version and text hash are part of the draft stage's input hash, and the line itself is part of every section call's cache key. One addition to related_work made before the first real run (DEVLOG step 07) - make clear how the idea differs from the closest prior work named by the novelty check.
---
introduction: ''
related_work: 'Group prior work by approach, and for each group say what it established and what it left open with respect to our idea. Do not list papers one per sentence. Make clear how our idea differs from the closest prior work named by the novelty check.'
methodology: 'Describe the data, the model or procedure, and each design choice with its reason. Name every assumption.'
experiments: 'Describe the planned evaluation protocol: data splits, baselines, metrics, and which outcome would support or contradict the hypothesis. Write in the future tense or with "we plan to".'
conclusion: ''
