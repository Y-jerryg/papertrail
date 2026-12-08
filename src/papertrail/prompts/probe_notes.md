---
id: probe_notes
version: v1
role: judge
output: NotesDraft
description: Build step 09D (detector probe), levels B2 and B3 - turns the sentences of one paragraph into the terse notes an author might have jotted down before writing it. The notes are put in front of a base model as the author's notes of a draft; they must not carry the wording of the sentences, because the claim cards of strategy R mostly repeat the sentence itself (BLOCKERS B-021) and a base model shown the sentence would copy it. Used for the three probe paragraphs and for the human example paragraphs that show the base model what a note and its sentence look like. Code checks every note - its number, the word limit given in front of each sentence, every number of the sentence, every listed term the sentence contains, no citation marker, no run of eight consecutive words shared with the sentence - and re-asks once.
---
You are reconstructing an author's working notes for one paragraph of a research paper. For each numbered sentence below, write the note the author might have jotted down before writing that sentence.

A note is a fragment in shorthand, not a sentence. Drop articles and filler, use a colon, a semicolon or an arrow where the sentence uses a clause, and choose your own words: apart from the terms listed below, do not reuse the wording of the sentence.

Each note must:
- say what its sentence says, nothing more and nothing less;
- keep how sure the sentence is (words such as may, suggests, approximately) and whether it reports something others did, states the authors' own position, or describes planned work (keep "will" or write "plan:");
- contain every number of its sentence exactly as written;
- contain every one of these terms that its sentence contains, exactly as written: {protected_terms}
- contain no citation marker and no reference;
- stay within the word limit given in front of its sentence.

Section: {section}
Sentences:
{sentences}

Return one note per sentence, with the number of its sentence.
