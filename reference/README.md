# reference/ — verified starting points

Three small, dependency-free modules that pin down the trickiest deterministic logic of the project:

| File | What it is | Becomes |
|---|---|---|
| `text_utils.py` | text normalisation, hashing, paragraph/sentence splitting, citation-key extraction, FK grade | `src/papertrail/text.py` |
| `style_lint.py` | the style diagnostics linter for the six Track 5 symptoms (+2 auxiliary groups) | `src/papertrail/tools/style_lint.py` |
| `quality_guard.py` | the "no gaming the score" guard that compares a revision with its original | `src/papertrail/tools/quality.py` |
| `test_reference.py` | golden cases for all three | `tests/test_text.py`, `tests/test_style_lint.py`, `tests/test_quality.py` |

## Verification status (be precise when you cite this)

- **Verified:** `python reference/test_reference.py` → all 29 golden tests pass on Python 3.13.18 and on Python 3.10.12 (both Linux), run by the kit author on 2026-12-03.
- `quality_guard.check_revision` has two modes: strict (numbers and citation keys identical; strategies O and G) and additive (pass `source_texts`; strategy H: nothing may disappear, anything new must be grounded in a cited source of the run).
- **Not verified:** Windows, Python 3.12, behaviour on real drafts, and every weight/threshold. The numbers in `DEFAULT_CONFIG` are initial guesses that Step 8 replaces with values calibrated on human reference paragraphs.

## Rules for porting (Step 2, Step 8, Step 9)

1. Port, do not rewrite from scratch: keep function names and behaviour so the golden cases keep passing.
2. Move the golden cases into `tests/` first, watch them pass against the ported code, then extend.
3. Any change of behaviour needs a new or changed golden case and a line in `docs/DECISIONS.md`.
4. Delete `reference/` once Step 9 is accepted (the ported code and tests are then the single source of truth).
