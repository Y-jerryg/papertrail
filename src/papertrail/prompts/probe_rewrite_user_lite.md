---
id: probe_rewrite_user_lite
version: v1
role: writer
output: text
description: Build step 09D (detector probe), level R7-lite, the user's last attempt (2026-12-08) - the user's own rewrite request as typed into the ChatGPT chat interface (the paragraph, then on a new line one Chinese sentence), with one more line the user asked for - keep the terms, the numbers and the citation markers (as many times as each occurs) exactly as they are, and return only the rewritten paragraph. terms is the list of protected terms and acronyms that occur in the paragraph; numbers is the numbers of the paragraph as the guard reads them; markers is its citation markers with how often each occurs; each is the word for none when the paragraph has none. We send no system message. Also the prompt of strategy S if that strategy is built.
---
{paragraph}
把这段话改成人写的，并且降低ai率
要求：以下术语、数字、引用标记原样保留（引用标记按出现次数保留），只输出改写后的段落。术语：{terms}。数字：{numbers}。引用标记：{markers}。
