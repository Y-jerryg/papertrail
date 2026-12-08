# Detector probes (build step 09D)

One row per probe text. GPTZero through the official API, one scan per text, text rule `scan_text@v1` (citation markers removed). A probe counts as moved only when GPTZero's ai is at most 0.50 or its predicted class is not ai, and every deterministic check passed, and the audit passed, and its Flesch-Kincaid grade is within 2 of the source paragraph. D is our rule-based style density (not an AI detector). Short texts give unstable detector scores.

12 probe(s), 12 scanned, 1,790 words sent to GPTZero (stop line 8,000).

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
| R0-PA-01 | v0_original | system v0 (openai:gpt-5.4-mini) | P-A | 158 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 1.000; desklib-general 0.418 | n/a | not_run | 3.16 | 18.8 (18.8) | control |
| R0-PB-01 | v0_original | system v0 (openai:gpt-5.4-mini) | P-B | 149 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 1.000; desklib-general 0.988 | n/a | not_run | 3.36 | 17.6 (17.6) | control |
| R0-PC-01 | v0_original | system v0 (openai:gpt-5.4-mini) | P-C | 124 | 1.000 | 0.000 | 0.000 | ai | 1.000 / 1.000 | desklib-academic 0.987; desklib-general 0.098 | n/a | not_run | 4.03 | 17.6 (17.6) | control |

## By method

| level | method | probes | scanned | paragraphs where the detector condition held | paragraphs that moved (all conditions) | method moved (at least 2 of 3) |
|---|---|---|---|---|---|---|
| B1 | base_continue | 9 | 9 | P-A, P-B, P-C | none | no |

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
