---
id: probe_rewrite_user
version: v1
role: writer
output: text
description: Build step 09D (detector probe), level R7 - the rewrite request the user typed into the ChatGPT chat interface, sent through the API to reproduce it. The layout is the user's own, as they gave it on 2026-12-08 - the paragraph (with its citation markers) first, then on a new line the one-sentence request in Chinese. We add nothing - we send no system message, no role, no output format (what the provider's platform adds on its side is not ours to see). The chat interface may add a system prompt of its own that this call does not have. Do not improve this prompt; it is a reproduction.
---
{paragraph}
把这段话改成人写的，并且降低ai率
