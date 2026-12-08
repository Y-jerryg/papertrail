# Local detectors on v0 paragraphs against human paragraphs (step 09D, R1)

68 v0 paragraphs of the dev-set system runs (text rule `scan_text@v1`) against 12 human reference paragraphs (calib and study, text rule `human_ref_text@v1`). AUC: the chance that a v0 paragraph gets a higher AI score than a human one (0.5: none). A detector qualifies at 0.85. The interval is a 95% bootstrap interval; with so few human paragraphs it is wide. Scores of every paragraph are in `local_detector_auc.json`.

| detector | AUC | 95% interval | mean score v0 | mean score human | lowest v0 | highest human | v0 at 0.5 or more | human at 0.5 or more | qualifies |
|---|---|---|---|---|---|---|---|---|---|
| desklib-academic | 0.707 | 0.504 to 0.865 | 0.959 | 0.849 | 0.412 | 1.000 | 66 of 68 | 12 of 12 | no |
| desklib-general | 0.393 | 0.247 to 0.538 | 0.330 | 0.406 | 0.008 | 0.868 | 18 of 68 | 5 of 12 | no |

Ranker of the generating levels: none (no detector qualified; samples are drawn at random).

## Words per paragraph

| group | n | min | lower quartile | median | upper quartile | max | mean |
|---|---|---|---|---|---|---|---|
| v0 | 68 | 55 | 87.8 | 116.0 | 144.0 | 243 | 119.3 |
| human | 12 | 78 | 87.8 | 98.0 | 104.2 | 201 | 105.6 |
