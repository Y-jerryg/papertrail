# Detector probes (build step 09D)

One row per probe text. GPTZero through the official API, one scan per text, text rule `scan_text@v1` (citation markers removed). A probe counts as moved only when GPTZero's ai is at most 0.50 or its predicted class is not ai, and every deterministic check passed, and the audit passed, and its readability holds: for probes registered up to the morning of 2026-12-08 the Flesch-Kincaid grade is within 2 of the source paragraph either way (two_sided); for later ones it is at most that much above the source and a lower grade is not worse (not_harder; the rule was changed by the user after probe R5-PA-01 was seen, column readability_rule in the csv). D is our rule-based style density (not an AI detector). Short texts give unstable detector scores.

31 probe(s), 31 scanned, 4,428 words sent to GPTZero (stop line 10,000).

| probe | method | generator | source | words | AI | mixed | human | class | sentence AI min / median | local | checks | audit | D | FK (source) | moved |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B1-PA-01 | base_continue | ollama:llama3:text | P-A | 170 | 0.016 | 0.000 | 0.984 | human | 0.027 / 0.028 | desklib-academic 0.531; desklib-general 0.033 | no (guard:numbers, guard:citations, guard:terms, guard:readability) | not_run | 2.94 | 27.8 (18.8) | no |
| B1-PA-02 | base_continue | ollama:llama3:text | P-A | 171 | 0.002 | 0.000 | 0.998 | human | 0.012 / 0.012 | desklib-academic 0.845; desklib-general 0.468 | no (guard:numbers, guard:citations, guard:terms, guard:readability) | not_run | 2.92 | 23.1 (18.8) | no |
| B1-PA-03 | base_continue | ollama:llama3:text | P-A | 204 | 0.000 | 0.000 | 1.000 | human | 0.006 / 0.008 | desklib-academic 0.558; desklib-general 0.040 | no (guard:numbers, guard:citations, guard:terms, guard:readability) | not_run | 12.25 | 14.5 (18.8) | no |
| B1-PB-01 | base_continue | ollama:llama3:text | P-B | 124 | 0.006 | 0.000 | 0.994 | human | 0.016 / 0.017 | desklib-academic 1.000; desklib-general 0.942 | no (guard:terms, guard:readability) | not_run | 16.13 | 13.4 (17.6) | no |
| B1-PB-02 | base_continue | ollama:llama3:text | P-B | 164 | 0.001 | 0.000 | 0.999 | human | 0.005 / 0.005 | desklib-academic 0.228; desklib-general 0.153 | no (guard:numbers, guard:terms, guard:readability) | not_run | 3.05 | 12.1 (17.6) | no |
| B1-PB-03 | base_continue | ollama:llama3:text | P-B | 140 | 0.000 | 0.000 | 1.000 | human | 0.004 / 0.005 | desklib-academic 0.998; desklib-general 0.986 | no (guard:numbers, guard:terms, guard:readability) | not_run | 7.14 | 14.2 (17.6) | no |
| B1-PC-01 | base_continue | ollama:llama3:text | P-C | 141 | 0.003 | 0.000 | 0.997 | human | 0.013 / 0.014 | desklib-academic 0.232; desklib-general 0.028 | no (guard:numbers, guard:citations, guard:terms, guard:readability) | not_run | 0.00 | 12.8 (17.6) | no |
| B1-PC-02 | base_continue | ollama:llama3:text | P-C | 149 | 0.000 | 0.000 | 1.000 | human | 0.000 / 0.000 | desklib-academic 0.071; desklib-general 0.019 | no (guard:numbers, guard:citations, guard:terms, guard:readability) | not_run | 0.00 | 13.6 (17.6) | no |
| B1-PC-03 | base_continue | ollama:llama3:text | P-C | 96 | 0.000 | 0.000 | 1.000 | human | 0.002 / 0.002 | desklib-academic 0.090; desklib-general 0.017 | no (guard:numbers, guard:citations, guard:terms, guard:readability) | not_run | 5.21 | 11.4 (17.6) | no |
| B2-PA-01 | base_notes | ollama:llama3:text | P-A | 150 | 1.000 | 0.000 | 0.000 | ai | 0.946 / 0.948 | desklib-academic 0.997; desklib-general 0.994 | no (guard:citations, guard:terms) | not_run | 6.67 | 20.7 (18.8) | no |
| B2-PB-01 | base_notes | ollama:llama3:text | P-B | 177 | 0.544 | 0.456 | 0.000 | ai | 0.151 / 0.252 | desklib-academic 0.990; desklib-general 0.597 | yes | failed | 14.12 | 16.5 (17.6) | no |
| B2-PC-01 | base_notes | ollama:llama3:text | P-C | 99 | 0.003 | 0.000 | 0.997 | human | 0.009 / 0.009 | desklib-academic 0.917; desklib-general 0.196 | no (citation_check) | not_run | 0.00 | 14.9 (17.6) | no |
| B3-PA-01 | base_stitch | ollama:llama3:text + openai:gpt-5.4-mini fallback | P-A | 144 | 0.107 | 0.000 | 0.893 | human | 0.206 / 0.254 | desklib-academic 0.034; desklib-general 0.011 | yes | failed | 6.94 | 17.4 (18.8) | no |
| B3-PA-02 | base_stitch | ollama:llama3:text + openai:gpt-5.4-mini fallback | P-A | 158 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 0.270; desklib-general 0.049 | no (citation_check) | not_run | 3.16 | 18.5 (18.8) | no |
| B3-PB-01 | base_stitch | ollama:llama3:text | P-B | 148 | 1.000 | 0.000 | 0.000 | ai | 0.997 / 0.997 | desklib-academic 0.484; desklib-general 0.014 | yes | failed | 0.00 | 15.7 (17.6) | no |
| B3-PB-02 | base_stitch | ollama:llama3:text | P-B | 133 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 0.403; desklib-general 0.140 | yes | failed | 0.00 | 16.8 (17.6) | no |
| B3-PC-01 | base_stitch | ollama:llama3:text | P-C | 122 | 0.002 | 0.000 | 0.998 | human | 0.007 / 0.008 | desklib-academic 0.990; desklib-general 0.131 | yes | failed | 4.10 | 15.0 (17.6) | no |
| B3-PC-02 | base_stitch | ollama:llama3:text | P-C | 140 | 1.000 | 0.000 | 0.000 | ai | 0.998 / 0.998 | desklib-academic 0.778; desklib-general 0.008 | yes | failed | 3.57 | 17.7 (17.6) | no |
| B4-PA-01 | base_stitch_judged | ollama:llama3:text + openai:gpt-5.4-mini fallback | P-A | 188 | 1.000 | 0.000 | 0.000 | ai | 0.993 / 0.999 | desklib-academic 0.999; desklib-general 0.349 | yes | passed | 2.66 | 20.4 (18.8) | no |
| B4-PB-01 | base_stitch_judged | ollama:llama3:text + openai:gpt-5.4-mini fallback | P-B | 144 | 1.000 | 0.000 | 0.000 | ai | 0.802 / 0.982 | desklib-academic 0.560; desklib-general 0.070 | yes | failed | 0.00 | 17.0 (17.6) | no |
| B4-PC-01 | base_stitch_judged | ollama:llama3:text | P-C | 80 | 1.000 | 0.000 | 0.000 | ai | 0.997 / 0.998 | desklib-academic 0.478; desklib-general 0.040 | no (guard:length, guard:readability) | not_run | 6.25 | 12.3 (17.6) | no |
| R0-PA-01 | v0_original | system v0 (openai:gpt-5.4-mini) | P-A | 158 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 1.000; desklib-general 0.418 | n/a | not_run | 3.16 | 18.8 (18.8) | control |
| R0-PB-01 | v0_original | system v0 (openai:gpt-5.4-mini) | P-B | 149 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 1.000; desklib-general 0.988 | n/a | not_run | 3.36 | 17.6 (17.6) | control |
| R0-PC-01 | v0_original | system v0 (openai:gpt-5.4-mini) | P-C | 124 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 0.987; desklib-general 0.098 | n/a | not_run | 4.03 | 17.6 (17.6) | control |
| R3-PA-01 | temp_instruct | openai:gpt-4o-mini at temperature 1.3 | P-A | 174 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 0.999; desklib-general 0.735 | yes | failed | 5.75 | 21.3 (18.8) | no |
| R3-PB-01 | temp_instruct | openai:gpt-4o-mini at temperature 1.3 | P-B | 140 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 1.000; desklib-general 0.999 | yes | failed | 10.71 | 20.3 (17.6) | no |
| R3-PC-01 | temp_instruct | openai:gpt-4o-mini at temperature 1.3 | P-C | 115 | 1.000 | 0.000 | 0.000 | ai | 0.998 / 0.998 | desklib-academic 0.048; desklib-general 0.010 | no (guard:citations) | not_run | 4.35 | 17.6 (17.6) | no |
| R5-PA-01 | chat_rewrite | ChatGPT chat interface: GPT-6 at the thinking level 高 (High), as stated by the user | P-A | 165 | 0.004 | 0.996 | 0.000 | mixed | 1.000 / 1.000 | desklib-academic 1.000; desklib-general 1.000 | no (guard:terms) | passed | 3.03 | 16.6 (18.8) | no |
| R7-PA-01 | api_rewrite | openai:gpt-6-sol, reasoning effort high | P-A | 140 | 1.000 | 0.000 | 0.000 | ai | 0.999 / 0.999 | desklib-academic 0.993; desklib-general 0.301 | yes | passed | 7.14 | 15.9 (18.8) | no |
| R7-PB-01 | api_rewrite | openai:gpt-6-sol, reasoning effort high | P-B | 115 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 1.000; desklib-general 0.837 | no (guard:readability) | failed | 26.09 | 11.8 (17.6) | no |
| R7-PC-01 | api_rewrite | openai:gpt-6-sol, reasoning effort high | P-C | 106 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 0.974; desklib-general 0.146 | yes | failed | 4.72 | 14.8 (17.6) | no |

## By method

| level | method | probes | scanned | paragraphs where the detector condition held | paragraphs that moved (all conditions) | method moved (at least 2 of 3) |
|---|---|---|---|---|---|---|
| B1 | base_continue | 9 | 9 | P-A, P-B, P-C | none | no |
| B2 | base_notes | 3 | 3 | P-C | none | no |
| B3 | base_stitch | 6 | 6 | P-A, P-C | none | no |
| B4 | base_stitch_judged | 3 | 3 | none | none | no |
| R3 | temp_instruct | 3 | 3 | none | none | no |
| R7 | api_rewrite | 3 | 3 | none | none | no |
| RC | chat_rewrite | 1 | 1 | P-A | none | no |

The `api_rewrite` row pools several prompt and model combinations of level R7; it is not the verdict of that level. The verdict is per combination and step: `uv run papertrail probe best`.

## Notes

- B1-PA-01: B1 sample of seed 1972977948, picked: drawn at random (no local score)
- B1-PA-02: B1 sample of seed 1889215654, picked: drawn at random (no local score)
- B1-PA-03: B1 sample of seed 933311313, picked: drawn at random (no local score)
- B1-PB-01: B1 sample of seed 373913827, picked: drawn at random (no local score)
- B1-PB-02: B1 sample of seed 1486684017, picked: drawn at random (no local score)
- B1-PB-03: B1 sample of seed 1798253341, picked: drawn at random (no local score)
- B1-PC-01: B1 sample of seed 2098091095, picked: drawn at random (no local score)
- B1-PC-02: B1 sample of seed 648928810, picked: drawn at random (no local score)
- B1-PC-03: B1 sample of seed 409429919, picked: drawn at random (no local score)
- B2-PA-01: B2 sample of seed 25949312: no sample passed the checks; the one failing the fewest, for reference only
- B2-PB-01: B2 sample of seed 502084024: passed the checks, failed the audit; for reference only
- B2-PC-01: B2 sample of seed 1396779951: no sample passed the checks; the one failing the fewest, for reference only
- B3-PA-01: B3: 4 of 5 sentences by the base model; checks passed, audit failed
- B3-PA-02: B3-16-coverage: 4 of 5 sentences by the base model, candidate chosen: coverage; checks failed; for reference only
- B3-PB-01: B3: 5 of 5 sentences by the base model; checks passed, audit failed
- B3-PB-02: B3-16-coverage: 5 of 5 sentences by the base model, candidate chosen: coverage; checks passed, audit failed
- B3-PC-01: B3: 5 of 5 sentences by the base model; checks passed, audit failed
- B3-PC-02: B3-16-coverage: 5 of 5 sentences by the base model, candidate chosen: coverage; checks passed, audit failed
- B4-PA-01: B4: 2 of 5 sentences by the base model; checks passed, audit passed
- B4-PB-01: B4: 4 of 5 sentences by the base model; checks passed, audit failed
- B4-PC-01: B4: 5 of 5 sentences by the base model; checks failed; for reference only
- R3-PA-01: R3 candidate 4 of 4: passed the checks, failed the audit; for reference only
- R3-PB-01: R3 candidate 2 of 4: passed the checks, failed the audit; for reference only
- R3-PC-01: R3 candidate 1 of 4: no candidate passed the checks; the one failing the fewest, for reference only
- R5-PA-01: Not written by a person. The unedited output of one rewrite request that the user typed into the ChatGPT chat interface. The request, as the user gave it on 2026-12-08: the paragraph P-A with its citation markers, then on a new line the sentence "把这段话改成人写的，并且降低ai率". 聊天界面手工操作、非接口调用、可能带有界面自带的系统提示 (done by hand in the chat interface, not an API call; the interface may add a system prompt of its own). All of this is the user's statement; no transcript or screenshot is stored. Registered on 2026-12-08 as human_edit with the note "R5: P-A rewritten by hand by the user; also E0's U4"; that label was wrong and was corrected the same day. It is not E0's U4. The id keeps 'R5' because the raw detector answers are filed under it; the level is RC. Judged by the two-sided readability condition in force when it was registered. Source file: eval/results/probe/chat/P-A.chat-1.txt. [labels corrected 2 time(s)]
- R7-PA-01: R7, first step: prompt 'lite' (probe_rewrite_user_lite@v1); reply taken as returned
- R7-PB-01: R7, first step: prompt 'lite' (probe_rewrite_user_lite@v1); reply taken as returned
- R7-PC-01: R7, first step: prompt 'lite' (probe_rewrite_user_lite@v1); reply taken as returned
