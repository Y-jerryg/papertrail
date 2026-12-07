"""Evaluation tooling (build step 13; eval/PROTOCOL.md v1.1, eval/EXPERIMENTS.md).

- :mod:`papertrail.evalkit.stats`: exact binomial intervals, paired differences, Spearman, AUC.
- :mod:`papertrail.evalkit.tasks`: task files with their hashes, the template check, the pre-registered arms.
- :mod:`papertrail.evalkit.baseline`: B0 (one writer call), its six sections, its reference list and the
  citation-existence screen.
- :mod:`papertrail.evalkit.runner`: ``eval run`` (B0, the system run to v0, the revision chains).
- :mod:`papertrail.evalkit.metrics`: the per-paper, per-version numbers, read from the archives.
- :mod:`papertrail.evalkit.sampling`: the human spot-check sheets (M3, M3a, M7b).
- :mod:`papertrail.evalkit.study`: reader-study sheets and scoring (M9).
- :mod:`papertrail.evalkit.report`: ``eval report`` (tables, breakdowns, charts, E6, failure summary).
- :mod:`papertrail.evalkit.commands`: the command-line glue.

Nothing here changes what the drafting pipeline produces. Every number in a report is read from an archive
file; a number that does not exist is shown as empty with its reason, never as zero.
"""
