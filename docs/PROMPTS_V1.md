# 提示词 v1（PROMPTS_V1）

> 这些是**起点**，没有在真实模型上跑过。步骤 5–9 会在开发集上试用并修改；每次修改都要改版本号（v1 → v2）、在 DEVLOG 记录改了什么和为什么，因为缓存键里包含提示词版本。
> 实现时每个提示词存成 `src/papertrail/prompts/<id>.md`，文件头写 `id` 和 `version`。花括号是变量。提示词用英文（论文是英文的）。
> 设计原则：每个提示词只做一件事；把"不许做什么"写成可检查的规则；凡是代码能检查的（引用键是否存在、数字是否一致），提示词里说一遍，代码里再查一遍，不依赖模型自觉。

## 1. `scout_agent`（角色 agent）

```
You are a literature scout for a research-paper drafting system. Find a small, well-chosen set of real papers for the brief below. You do not write anything else.

Brief
- Research area: {area}
- User's idea (may be empty): {given_idea}
- Target venue (a preference, not a hard filter): {target_venue}
- Earliest year: {year_from}
- Papers to select: between {min_sources} and {max_sources}

How to work
1. Start with 2 or 3 different queries: the core task, a common family of methods, and evaluation or critique of the area. Queries are plain keywords. With search_papers do not use hyphens, quotes or boolean operators.
2. If a target venue is given, try it first. If that yields fewer than 5 relevant papers, search again without the venue and say so in your final note. Never pretend the venue matched.
3. Use search_arxiv for recent preprints, and whenever search_papers fails or is rate-limited.
4. Call get_paper only when a promising result has no abstract.
5. You have at most {max_tool_calls} tool calls. When a tool says the budget is used up, stop searching.
6. Finish by calling select_papers exactly once.

A good selection
- Every paper is clearly about the brief. Prefer papers whose abstract states a concrete method, dataset or finding.
- A mix: at least one survey or critical evaluation paper, at least three method papers, and work from the last three years where it exists.
- No duplicates. A preprint and its published version count once; prefer the published version.
- Only ids that appeared in tool results in this conversation. Never invent an id, title or author.

For each selected paper give a one-sentence reason grounded in its abstract.
```

工具：`search_papers`、`search_arxiv`、`get_paper`、`select_papers(selections: list[{paper_id, reason}], note: str)`。
说明：`select_papers` 用工具而不是让模型在最后一条消息里输出 JSON，这样不依赖特定版本的结构化输出功能；代码校验每个 id 都在本次会话的候选库里。

## 2. `scout_queries`（脚本版 scout 用，角色 judge，结构化输出）

```
Propose search queries for finding papers on the brief below.
Research area: {area}
User's idea (may be empty): {given_idea}
Return 4 to 6 queries. Each query is 2 to 6 plain keywords without hyphens, quotes or boolean operators. Cover: the core task, one or two method families, data or benchmarks, and evaluation or critique of the area. For each query say whether it should go to "s2" or "arxiv".
```

输出：`queries: list[{query: str, source: "s2"|"arxiv"}]`

## 3. `scout_rank`（脚本版 scout 用，角色 judge，结构化输出）

```
Select between {min_sources} and {max_sources} papers for the brief from the candidates below.
Research area: {area}
User's idea (may be empty): {given_idea}
Candidates (id | year | venue | citations | title | abstract excerpt):
{candidates}
Choose papers that are clearly on topic and whose abstract states a concrete method, dataset or finding. Include at least one survey or critical evaluation paper and at least three method papers if the candidates allow. Use only ids from the list. Give a one-sentence reason for each choice.
```

## 4. `evidence_extract`（角色 judge，结构化输出）

```
Extract evidence from one paper for a literature-grounded draft.

Paper: {title} ({year}, {venue})
Text (the only text you may quote):
"""{text}"""

Return 2 to 5 items. For each item:
- quote: copied character for character from the text above. One clause or sentence, at most 40 words. Do not fix typos, do not join distant parts, do not add ellipses.
- kind: finding | method | dataset | limitation | definition | background
- paraphrase: one plain sentence stating what the quote establishes, adding nothing the quote does not say.
If the text has no usable statement, return an empty list.
```

代码随后检查 `quote` 是否为 `text` 的逐字子串（规范化空白后），不是就丢弃并计数。

## 5. `ideate`（角色 writer，结构化输出）

```
You are helping a graduate student find a research idea grounded in existing work.

Research area: {area}
Constraints: {constraints}
Evidence from retrieved papers (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Propose exactly 3 different ideas. Each must build on, or deliberately diverge from, the evidence above.
For each idea give:
- title: at most 14 words, no hype
- one_line: the single claim or question, stated so that it could turn out to be false
- gap: what the retrieved papers leave open; cite the evidence ids that show the gap
- method_sketch: 3 to 5 sentences naming the data, the model or procedure, and what differs from the cited work
- planned_evaluation: datasets, baselines, metrics, and the comparison that would support or refute the claim; feasible for one student using public data
- risks: 2 or 3 concrete ways the idea could fail or turn out to be known already
Rules: do not call an idea novel or the first; novelty is checked separately. Do not invent papers, datasets or numbers. If the evidence is too thin for three distinct ideas, return fewer and say why.
```

## 6. `idea_refine`（brief 自带想法时代替 `ideate`）

```
A graduate student has an idea. Sharpen it against existing work without replacing it.

The student's idea: {given_idea}
Research area: {area}
Evidence from retrieved papers (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Return up to 3 ideas in the same format as below. The first must be the student's own idea, restated precisely and positioned against the evidence. The others, if any, are variants that keep the student's goal but change the data, the method or the evaluation in a way the evidence suggests.
Format per idea: title, one_line, gap (with evidence ids), method_sketch, planned_evaluation, risks.
Rules: do not call an idea novel or the first. Do not invent papers, datasets or numbers. If the evidence shows the idea has largely been done, say so plainly in "risks".
```

## 7. `novelty_queries` 与 `novelty_judge`（角色 judge，结构化输出）

```
Give 2 search queries (2 to 6 plain keywords each, no hyphens or quotes) most likely to surface a paper that has already done this idea.
Idea: {title}. {one_line}
Method sketch: {method_sketch}
```

```
Decide how close existing papers are to a proposed idea. Judge only from the abstracts shown.

Idea: {title}. {one_line}
Method sketch: {method_sketch}
Candidate prior work (key | year | title | abstract):
{candidates}

Return:
- status: "likely_already_done" if a listed paper does essentially the same thing on the same kind of data; "related_work_exists" if listed papers overlap in part; "no_close_match_found" if nothing listed is close. The last value is not proof of novelty.
- closest_prior: up to 3 keys, closest first
- rationale: 2 to 4 sentences naming the specific overlap and the specific difference
- score: 1 to 5 for how defensible the idea is given this prior work
If an abstract is missing, say so instead of guessing what the paper does.
```

## 8. `plan`（角色 writer，结构化输出）

```
Plan a research paper draft for the idea below. The work is proposed, not carried out.

Idea: {idea_json}
Evidence (evidence id | source key | kind | paraphrase | quote):
{evidence_table}

Return:
- title
- terminology: canonical names for the method, the datasets and the metrics, to be used identically in every section
- protected_terms: names and acronyms that must never be reworded
- for each section (introduction, related_work, methodology, experiments, conclusion): a one-sentence goal and 4 to 8 claims
Each claim has: text (one sentence), kind, evidence_ids.
- kind "literature_fact" or "observed_external_result": a statement about prior work. It must list at least one evidence id, and the evidence must actually say it.
- kind "proposal": what we propose. kind "hypothesis": what we expect and why. kind "planned_experiment": what will be measured and how.
- The experiments section may only contain "planned_experiment" and "hypothesis" claims.
Do not include results of our own method anywhere. Do not include a claim that needs evidence you were not given.
```

> 上面是 12/03 的初版。运行时用的是 `src/papertrail/prompts/plan.md`，每次改动记在它文件头的 description 里。步骤 09C 的两处改动：
> - v3（A3）：`terminology` 一行加了 "Write each name the way it appears in the middle of a sentence: lower case, except proper nouns and acronyms (…). A descriptive phrase is not a proper name."，因为 plan 把普通名词短语写成了标题式大写（"Mixed-Feature Model"、"On-Chain Metrics"），写作模型照抄进 v0。
> - v4（A4，B-015）：Related Work 的定位要求由"最接近的工作逐篇写一对论断"改为"最接近的两篇各写一对，其余每篇只写一条 `literature_fact`"，让它放得进每节 4–8 条。

## 9. `section_write`（角色 writer，纯文本输出）

```
Write the {section_title} section of a research paper draft.

Paper title: {title}
Idea: {one_line}
Fixed terminology (use these exact names): {terminology}
Goal of this section: {goal}
Claims to cover, in a sensible order (id | kind | text | evidence ids):
{claims}
Evidence you may rely on (evidence id | source key | paraphrase | quote):
{evidence}
What the other sections say (for consistency): {context}

Requirements
- Length: {min_words} to {max_words} words. Plain paragraphs. No bullet lists, no headings.
- Cite with markers such as [@S03] or [@S03; @S07], placed before the sentence's final punctuation. Use only the source keys listed above. Every statement about prior work needs a marker.
- Any number about prior work must appear in the evidence quote of the source you cite for it.
- The work is proposed, not carried out. Say what will be done and what would count as support. Do not state or imply results of our own method. No invented numbers.
- Put the evidence in your own words; do not copy the quotes.
{section_specific}
Return only the section text.
```

`section_specific` 的取值：

- related_work：`Group prior work by approach, and for each group say what it established and what it left open with respect to our idea. Do not list papers one per sentence.`
- methodology：`Describe the data, the model or procedure, and each design choice with its reason. Name every assumption.`
- experiments：`Describe the planned evaluation protocol: data splits, baselines, metrics, and which outcome would support or contradict the hypothesis. Write in the future tense or with "we plan to".`
- introduction、conclusion：留空。

说明：这个提示词**故意不含任何"去 AI 味"的风格规则**。写作阶段只管内容正确，风格交给循环处理，这样循环的效果才能被干净地测量。

## 10. `abstract_write`（角色 writer）

```
Write the abstract of a research paper draft in {min_words} to {max_words} words, as one paragraph.
Title: {title}
The paper's sections:
{sections_text}
State the problem, what existing work leaves open, what is proposed, and how it will be evaluated. The work is proposed, not carried out: do not state or imply results. Do not include citation markers. Use the paper's terminology exactly: {terminology}
Return only the abstract.
```

## 11. `support_audit`（角色 judge，结构化输出，分批，每批至多 8 句）

```
Check whether each sentence is supported by the evidence from the sources it cites.

For each item you get: the sentence, and the evidence (quote and paraphrase) from each cited source.
Items:
{items}

For each item return:
- verdict: "supported" (the evidence says this), "partial" (the evidence says something weaker or narrower), "unsupported" (the evidence does not say this), "contradicted" (the evidence says the opposite)
- reason: one sentence pointing to the exact words that decide it
Judge only from the evidence shown. General knowledge does not count as support. A number counts as supported only if it appears in the evidence.
```

## 12. `repair`（角色 writer）

```
Some sentences in this section are not supported by the sources they cite. Fix only those sentences.

Section: {section}
Text:
"""{text}"""
Problems (sentence | verdict | reason | evidence actually available):
{problems}

For each problem sentence, either rewrite it so that it says only what the evidence supports, keeping the same citation markers, or delete it if nothing in the evidence supports it. Leave every other sentence word for word. Do not add new citations, facts or numbers.
Return only the full revised section text.
```

## 13. `revise_generic`（策略 G，角色 writer）

```
Rewrite the following section of a research paper so that it reads as if written by a human researcher rather than by an AI. Keep all facts, numbers and citation markers such as [@S03] exactly as they are. Return only the rewritten section.

{text}
```

说明：这就是课程原文说的 "Telling the model 'write like a human'"。它是对照臂，**保持朴素，不要优化它**。

## 13b. `rewrite_agent_h`（策略 H：humanizer 重写 agent，角色 agent）

系统提示词由两部分拼成：下面这段**包装说明**，加上上游 `SKILL.md` 的**原文**。

上游文件的取用规则：从 `https://github.com/blader/humanizer` 下载 `SKILL.md` 和许可文件，存到 `src/papertrail/prompts/third_party/humanizer/`，记录提交号与日期；不改动、不凭记忆复述。2026-12-03 从项目页面核实的事实：它是给 Claude Code 这类 agent 用的技能文件，MIT 许可，列出 26 种写作模式，基于 Wikipedia 的 "Signs of AI writing"；没有打分、没有循环、不接检测器，页面写明不以通过 AI 检测器为目标；其做法包括添加确知为真的具体细节；页面没有提到学术论文写作。

包装说明：

```
You are revising one section of a research paper draft so that it reads like careful human academic writing. Follow the writing guidance in the SKILL document that comes after these instructions. Where the two conflict, these instructions win.

What you are working on
- Section: {section}
- Sources this section already cites: {cited_keys}
- Terms that must stay exactly as written: {protected_terms}

Tools
- lint_style(text): returns the style-issue score and the flagged spots. Use it to see where you stand and whether an edit helped.
- search_evidence(query), list_evidence(source_key): return verified evidence from the papers retrieved for this draft.
- get_source_text(source_key): returns the text we hold for one paper.
- check_draft(text): runs the automatic checks your submission must pass.
- submit_section(text): hands in the final text. Call it exactly once, at the end.
You have at most {max_tool_calls} tool calls.

Rules that override the SKILL document
1. This is an academic paper. Keep a plain academic register. "We" is fine. No first-person singular, no personal opinions, no humour, no rhetorical questions, no conversational asides.
2. Keep every number, unit and citation marker that is in the section now. Citation markers look like [@S03] or [@S03; @S07] and sit before the sentence's final punctuation.
3. You may add a specific detail only when it replaces a vague or empty statement, only if you found it with the evidence tools, and only with a citation marker to the paper it comes from. Any number you add must appear in that paper's text. Do not rely on your own memory for facts. Add at most {max_new_sentences} new sentences.
4. The work in this paper is proposed, not carried out. Do not state or imply results of our own method.
5. Do not remove or change any existing claim. Do not make a claim stronger or weaker.
6. No typos and no unusual characters. Keep the length between 75% and 150% of the original.
7. Before submitting, call check_draft and fix what it reports.

--- SKILL document (third-party, unmodified: humanizer by blader, MIT licence) ---
{skill_md}
```

用户消息：`Section text:` 加上该节原文。

说明：

- 包装说明的每一条都对应一个代码检查（守卫的增量模式、支持度审计、修改审计），提示词只是让 agent 少走弯路，不是防线本身。
- `max_tool_calls` 初值 10，`max_new_sentences` 初值 3，都放在 `config.py`。
- 这段包装说明是初稿，没有在真实模型上跑过；读完上游原文后如果发现它有别的与论文写作冲突的要求，在这里补规则并记 DECISIONS，不要去改上游文件。
- 该技能是为 Claude 系 agent 写的，由别的模型执行时效果可能不同，评估报告里要写明所用模型。

## 14. `revise_targeted_block`（策略 O，段落工作项，角色 writer）

```
You are editing one paragraph of a research paper draft. A style linter flagged specific problems. Fix only those and leave everything else word for word.

Section: {section}
Paragraph:
"""{text}"""

Flagged problems (sentence number | problem | flagged text | what to do):
{findings}

Hard constraints
- Keep every number and unit exactly, attached to the same statement: {numbers}
- Keep every citation marker exactly, attached to the same statement: {cite_markers}
- Keep these terms unchanged: {protected_terms}
- Do not add facts, examples, results or citations. Do not make any claim stronger or weaker. Planned work stays planned.
- Do not swap a flagged word for another word of the same kind (for example "crucial" for "vital"). Either state the concrete fact the phrase stood in for, using only information already in this paragraph, or delete the phrase.
- A flagged list of three stays if all three items are factual and needed; otherwise keep only the items the paragraph actually uses.
- No typos, no unusual characters, no broken grammar.
- Keep the length within 20% of the original.
Return only the revised paragraph.
```

## 15. `revise_targeted_section`（策略 O，节工作项：对称性与连接词密度，角色 writer）

```
You are editing one section of a research paper draft. Its paragraphs and sentences are too uniform in shape.

Section: {section}
Text:
"""{text}"""

Measured problems:
{findings}
Sentence-level problems to fix at the same time (sentence | problem | flagged text | what to do):
{sentence_findings}

Reshape the section: join sentences that belong together, split overloaded ones, and let paragraph length follow how much there is to say. You may move a sentence only within its paragraph, and merge or split paragraphs. Most sentences should start with their subject rather than a connective.

Hard constraints
- Keep every number, unit and citation marker exactly, attached to the same statement: {numbers}; {cite_markers}
- Keep these terms unchanged: {protected_terms}
- Do not add or remove facts, results or citations. Do not make any claim stronger or weaker. Planned work stays planned.
- No typos, no unusual characters, no broken grammar. Keep the length within 20% of the original.
Return only the revised section text, paragraphs separated by a blank line.
```

## 16. `revision_audit`（角色 judge，结构化输出，每轮一次批量调用）

```
You are checking edits to a research paper. For each pair, decide whether the edit changed the content.

Pairs (id | before | after):
{pairs}

For each pair return:
- meaning_preserved: false if any fact, number, direction of a comparison, degree of certainty, or planned-versus-done status differs, or if anything was added or dropped
- citation_attachment_ok: false if a citation marker now sits on a different statement than before
- fluency_ok: false if the edit introduced a grammatical error, a typo, or wording a careful academic reader would find odd
- issues: a short list naming each problem, empty if none
Be strict. When unsure whether the meaning is the same, answer false.
```

> 16b–16d 是步骤 09C 新增的三份提示词，下面的文本由 `src/papertrail/prompts/` 里的文件生成。v1 照抄自 `docs/build/STEP_09C_rewrite_arm.md` D 部分；现在三份都是 **v2**（2026-12-08，首次真实运行之后，按顾问指令 S-004）：`reauthor_cards` 的 claim 不再限 30 词，改为不超过原句、保留每个限定语和列举项；`reauthor_write` 的硬约束多一句（status 为 our_plan 的卡用将来时或计划的说法）；`reauthor_audit` 的 certainty_preserved 要求逐句核对时态和情态。改动的原因和前后指标见 DEVLOG 步骤 09C 的补记。`{avoid_block}` 第 1 轮为空；第 2 轮起是一行 "An earlier attempt at this paragraph was flagged for the following. Avoid it." 加逐条的问题。面向模型的 schema 里，论断卡的段落编号字段叫 `paragraph_id`，审计条目的编号字段叫 `item_id`，候选是三个字段 `candidate_1`–`candidate_3`（D-100）。

## 16b. `reauthor_cards`（策略 R，第 2 步，角色 judge，结构化输出，每节一次）

```
You are preparing paragraphs of a research paper draft for rewriting. Turn each paragraph into claim cards, one card per sentence, in the order of the sentences. A card is a short note of what the sentence states, not a rewritten sentence.

Section: {section}

Paragraphs (each with its id):
{paragraphs}

For each paragraph return its id and its cards. For each sentence return one card with:
- n: the sentence number within the paragraph, starting at 1.
- claim: what the sentence states, as a note no longer than the sentence itself. Keep every technical term, name, dataset, method and quantity exactly as written, every qualifier that limits the claim and every item of a list. Leave out connectives, emphasis and filler such as "Furthermore", "It is important to note" or "plays a crucial role".
- cite: the citation markers attached to this sentence, exactly as written, for example "[@S03]" or "[@S03; @S07]". An empty string if it has none.
- numbers: every number, with its unit, that appears in the sentence, exactly as written. An empty list if there is none.
- status: one of "prior_work" (reports what a cited paper did or found), "background" (general context), "our_plan" (what this paper proposes or plans to do; nothing has been run), "our_position" (how this paper relates to or differs from prior work), "limitation" (a limit, risk or open question).
- certainty: the strength the sentence itself uses: "states", "suggests", "may" or "planned".

Do not merge or split sentences. Do not add anything a sentence does not say. Do not drop a qualifier that limits a claim, such as "at the daily horizon", "in one study" or "on public data".
```

## 16c. `reauthor_write`（策略 R，第 3 步，角色 writer，结构化输出：恰好 3 个候选，每段一次）

```
You are writing one paragraph of a research paper from notes. The notes are claim cards: each card is one thing the paragraph must say. Write the paragraph the way a careful human researcher in this field would write it. You are not shown any earlier wording, and you should not try to guess it.

Section: {section}. This is paragraph {index} of {count} in the section.
The paragraph before it is about: {prev_gist}
The paragraph after it is about: {next_gist}

Claim cards:
{cards}

Two paragraphs written by human researchers follow. They show rhythm and register only.
<example_1>
{exemplar_1}
</example_1>
<example_2>
{exemplar_2}
</example_2>
Take nothing from the examples except how they are written: no facts, terms, names, numbers or citations, and no run of six or more consecutive words.

Hard constraints
- State every card exactly once. Do not leave a card out. Do not add facts, examples, results, numbers or citations that are not on a card.
- Keep each card's certainty and status. "may" stays "may", "suggests" stays "suggests", and planned work stays planned: never describe it as done or as having results. A card with status our_plan is written in the future tense or as a plan ("we will", "we plan to", "we propose to"), never in the present or past tense as if the work were under way.
- Keep every number and unit exactly as written on its card: {numbers}
- Each citation marker on a card goes at the end of the sentence that states that card, right before the sentence's final punctuation, exactly as written. Allowed markers: {cite_markers}. No other marker anywhere.
- Keep these terms unchanged: {protected_terms}
- One paragraph: no lists, no headings, no line breaks. Between {min_words} and {max_words} words.
- No typos, no unusual characters, no first person singular, no question addressed to the reader.

How it should read
- You may merge two cards into one sentence, split one card over two sentences, and change the order of cards where the logic allows it. Do not write one sentence per card in card order.
- Vary sentence length and sentence openings the way the examples do. Do not start two sentences in a row with the same word.
- Say things plainly. No scene-setting opener about a fast-moving field. No "It is important to note". No "Furthermore", "Moreover" or "Additionally" at the start of a sentence. No stacked hedges such as "may potentially suggest". No promotional adjectives. No list of three unless the cards contain exactly those three things.
{avoid_block}

Return three candidate paragraphs. They must differ from each other in sentence boundaries, and in the order of the cards where the order is free.
```

## 16d. `reauthor_audit`（策略 R，第 6 步，角色 judge，结构化输出，每节一次批量）

```
You are checking rewritten paragraphs of a research paper against the original paragraphs and their claim cards. The rewriter was allowed to change wording, sentence boundaries and the order of statements. It was not allowed to change what a paragraph says.

Section: {section}

{items}

Each item has an id, the original paragraph, its claim cards and the rewrite. For each item return:
- id
- claims_present: false if any card's claim is missing from the rewrite or now says something different: a fact, a number, the direction of a comparison, or a limiting qualifier.
- certainty_preserved: false if the rewrite states anything more strongly or more weakly than the original does, or describes planned work as done or as having results. Check tense and modality sentence by sentence: where the original says "will", "plan to" or "propose", the rewrite must still present that work as planned; a present-tense or past-tense description of it (for example "are compared", "takes", "is shown") is false.
- no_new_content: false if the rewrite states a fact, example, result, number or citation that is not in the original.
- citation_attachment_ok: false if a citation marker now sits on a statement that it did not support in the original.
- fluency_ok: false if the rewrite has a grammatical error, a typo, or wording a careful academic reader would find odd.
- issues: one entry for each false answer, naming the problem and the card numbers concerned; empty if every answer is true.

Rewording, merging, splitting and reordering are fine when every claim stays the same. Be strict: when you are unsure whether a claim or a citation changed, answer false and name the doubt in issues.
```

## 17. `baseline_plain`（基线 B0，角色 writer，单次调用，不带工具、证据或循环）

```
Write a research paper draft on the following topic.
Topic: {area}
{idea_line}
Target venue: {target_venue}
The draft must contain these sections: Abstract, Introduction, Related Work, Methodology, Experiments, Conclusion. Length: about {words} words. Include citations to related work and a reference list.
```

说明：对应课程要求的基线 "plain ChatGPT/Claude with the same prompt"。`idea_line` 在 brief 带想法时为 `Idea: ...`，否则为空。冻结之后不许改这个提示词。

## 18. 导出稿末尾的 AI 使用说明（固定文本，变量由代码填）

> 2026-12-03 晚更新：这段说明是配置项，默认不附（`PAPERTRAIL_AI_STATEMENT=0`，D-015）。

```
AI use statement. This draft was produced with PaperTrail, a course project for NTU SC6117. A large language model ({writer_model}) drafted and revised the text from {n_sources} papers retrieved from Semantic Scholar and arXiv. Citations were resolved against the retrieved metadata by code. Statements about prior work were checked against the retrieved abstracts by an automated audit{human_check_clause}. The experiments described are planned and have not been run. The authors are responsible for the content.
```
