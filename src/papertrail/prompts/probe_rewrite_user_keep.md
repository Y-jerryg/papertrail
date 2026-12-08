---
id: probe_rewrite_user_keep
version: v1
role: writer
output: text
description: Build step 09D (detector probe), level R7, second step - probe_rewrite_user with two lines added that name what must be kept word for word, the protected terms of the paragraph and its citation markers. Used only for the prompt and model combination that scored lowest on the detector in the first step, to see whether the score stays low once the guard passes. terms is the list of protected terms and acronyms that occur in the paragraph; markers is its citation markers, or the word for none when it has none.
---
{paragraph}
把这段话改成人写的，并且降低ai率
以下术语原样保留：{terms}
以下引用标记原样保留：{markers}
