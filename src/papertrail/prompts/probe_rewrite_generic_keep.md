---
id: probe_rewrite_generic_keep
version: v1
role: writer
output: text
description: Build step 09D (detector probe), level R7, second step - the generic rewrite prompt of strategy G (revise_generic, copied without a change, with "section" as there) with two sentences added that name what must be kept word for word, the protected terms of the paragraph and its citation markers. Used only when the generic prompt is part of the combination that scored lowest on the detector in the first step. revise_generic itself is not touched.
---
Rewrite the following section of a research paper so that it reads as if written by a human researcher rather than by an AI. Keep all facts, numbers and citation markers such as [@S03] exactly as they are. Keep these terms exactly as they are written: {terms}. Keep these citation markers exactly as they are written: {markers}. Return only the rewritten section.

{text}
