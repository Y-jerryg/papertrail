# GPTZero calibration scans of human reference paragraphs

Human-written paragraphs of the `study` half of `eval/human_refs/`, scanned through the official
GPTZero API. Text rule `human_ref_text@v1`: numeric bracket references removed, whitespace squashed.
One scan per paragraph; the raw answers are in `raw/`. Short texts give unstable scores.

| id | section type | words | AI % | mixed % | human % | predicted class | detector version | scanned (UTC) |
|---|---|---|---|---|---|---|---|---|
| H101 | related_work | 102 | 0.0 | 0.0 | 100.0 | human | 2026-11-04-base | 2026-12-07T17:13 |
| H102 | introduction | 102 | 0.0 | 0.0 | 100.0 | human | 2026-11-04-base | 2026-12-07T17:13 |
| H103 | methodology | 88 | 0.1 | 0.0 | 99.9 | human | 2026-11-04-base | 2026-12-07T17:13 |
| H104 | introduction | 130 | 0.0 | 0.0 | 100.0 | human | 2026-11-04-base | 2026-12-07T17:13 |
| H105 | related_work | 79 | 0.0 | 0.0 | 100.0 | human | 2026-11-04-base | 2026-12-07T17:13 |
| H106 | methodology | 87 | 1.2 | 0.0 | 98.8 | human | 2026-11-04-base | 2026-12-07T17:13 |

6 paragraph(s) scanned; 0 not classed as human.
