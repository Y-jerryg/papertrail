---
id: ai_statement
version: v1
description: The AI use statement at the end of an exported draft (docs/PROMPTS_V1.md section 18, copied verbatim). Not a prompt - no model ever sees it. Code (nodes/finalize.py) fills in the variables and appends it to final.md and final_numbered.md only when PAPERTRAIL_AI_STATEMENT=1 (default 0, D-015). writer_model is the model name of the writer role (and of the agent role when strategy H revised the text with another model); n_sources the number of the run's sources; human_check_clause stays empty because the pipeline records no human spot check.
---
AI use statement. This draft was produced with PaperTrail, a course project for NTU SC6117. A large language model ({writer_model}) drafted and revised the text from {n_sources} papers retrieved from Semantic Scholar and arXiv. Citations were resolved against the retrieved metadata by code. Statements about prior work were checked against the retrieved abstracts by an automated audit{human_check_clause}. The experiments described are planned and have not been run. The authors are responsible for the content.
