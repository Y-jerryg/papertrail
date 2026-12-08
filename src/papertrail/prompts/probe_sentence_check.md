---
id: probe_sentence_check
version: v1
role: judge
output: SentenceCheckDraft
description: Build step 09D (detector probe), level B4 - one candidate sentence written by the base model is checked against the author's note it was written from, before it is taken. Added after level B3, where paragraphs passed the deterministic sentence checks (numbers, terms) and then failed the content audit because sentences said something else than their note, attributed earlier work to the authors or turned a statement into a plan. kind is built by code from the status and certainty of the sentence's archived claim card (who the statement belongs to, planned or done, how sure). A candidate is taken only when all four answers are true. The paragraph as a whole still goes through the unchanged guard and reauthor_audit afterwards.
---
You are checking one sentence of a research paper against the author's note it was written from.

Note: {note}
What kind of statement this is: {kind}
Sentence: {sentence}

Answer four questions about the sentence.
- says_the_note: does the sentence say what the note says? Other words are fine. A different claim, or a part of the note left out, is not.
- attribution_ok: does the sentence attribute the statement as described above (to earlier work by other authors, to the authors of this paper, or to nobody in particular)?
- plan_or_done_ok: does the sentence present it as planned, as done, or as a plain statement exactly as described above, and is it as sure as described above (not stronger, not weaker)?
- nothing_added: is the sentence free of any fact, reason, example, number, name or reference that is not in the note?

For every answer that is false, give one short reason.
