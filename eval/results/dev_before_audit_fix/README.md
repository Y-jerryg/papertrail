# Dev-set results before the audit pair-id fix (snapshot, 2026-12-08 00:47)

This folder is a copy of `eval/results/dev/` as it was after the first dev-set run of 2026-12-08 (arms B0,
v0, G, O, H; `runs.json` names the runs and chains). It is kept for the record and is not regenerated.

Why it exists: in these runs the revision audit of strategies O and G lost the verdicts of 13 candidates.
The judge answered with pair ids such as `Pair 1 (Introduction, paragraph 2)`, the code only read bare ids,
and the candidates were rejected as `audit:missing` (8 of the 13 verdicts were passes). The parsing was fixed
in commit d56ee97 (DECISIONS D-105, advisor directive S-004). The arms O and G were then run again as new
chains from the same v0; those numbers are in `eval/results/dev/`. The chains behind this snapshot (chain
names `O`, `G`, and `O5`, `G5` for the plateau experiment) are still in the run folders, unchanged.

`eval/results/plateau_before_audit_fix/` is the same kind of snapshot for the plateau table.
