"""``uv run papertrail refs check|attribution``: the human reference paragraphs in ``eval/human_refs/``
(build step 09C, part B; the checks are in :mod:`papertrail.human_refs`).

``check`` validates ``MANIFEST.csv`` and the files it lists and says whether strategy R has enough examples.
``attribution`` writes ``ATTRIBUTION.md`` from the manifest. Neither changes a paragraph or the manifest:
collecting the texts and reading their licences is a person's job.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TextIO


def run_refs_check(root: str | None = None, *, out: TextIO | None = None, err: TextIO | None = None) -> int:
    """Returns 0 when nothing is wrong, 1 when a row or file has a problem, 2 when strategy R's minimum is not
    met (the more serious of the two wins)."""
    from papertrail import human_refs as refs

    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    report = refs.validate(Path(root) if root else None)
    usable = {p.id for p in report.usable()}
    print(
        f"Human reference paragraphs in {report.root} ({refs.MANIFEST_FILE}: {report.rows} row(s))", file=out
    )
    print(f"  {'id':<6} {'split':<6} {'section type':<13} {'words':>5}  {'licence':<8} file", file=out)
    for paragraph in report.paragraphs:
        licence = "filled" if paragraph.licensed else "EMPTY"
        flag = "" if paragraph.id in usable else "  <- unusable"
        print(
            f"  {paragraph.id:<6} {paragraph.split:<6} {paragraph.section_type:<13} {paragraph.words:>5}  "
            f"{licence:<8} {paragraph.file}{flag}",
            file=out,
        )
    by_split: dict[str, int] = {}
    for paragraph in report.paragraphs:
        by_split[paragraph.split] = by_split.get(paragraph.split, 0) + 1
    papers = {p.doi_or_url or p.source_title for p in report.paragraphs}
    print(
        "Readable paragraphs: "
        + ", ".join(f"{split} {by_split.get(split, 0)}" for split in refs.SPLITS)
        + f"; {len(papers)} paper(s)",
        file=out,
    )
    if report.notes:
        print("Notes:", file=out)
        for note in report.notes:
            print(f"  - {note}", file=out)
    code = 0
    if report.problems:
        code = 1
        print("Problems (nothing was changed; replace or fix these by hand):", file=out)
        for where, problems in report.problems.items():
            for problem in problems:
                rule = "" if where in report.unusable else " [collection rule; still usable as an example]"
                print(f"  - {where}: {problem}{rule}", file=out)
    else:
        print("Problems: none", file=out)
    pool, _ = refs.exemplar_pool(report.root)
    lacking = refs.pool_shortfalls(pool)
    pool_text = "; ".join(f"{name}: {', '.join(p.id for p in pool[name]) or 'none'}" for name in pool)
    print(f"Strategy R exemplar pool (calib, licence filled in, usable): {pool_text}", file=out)
    if lacking:
        code = 2
        print("error: refs: strategy R cannot run with this pool: " + "; ".join(lacking), file=err)
    else:
        print("Strategy R: the pool meets its minimum.", file=out)
    return code


def run_refs_attribution(
    root: str | None = None, *, out: TextIO | None = None, err: TextIO | None = None
) -> int:
    """Write ``ATTRIBUTION.md`` next to the manifest. Returns 0, or 2 when the manifest cannot be read."""
    from papertrail import human_refs as refs

    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    report = refs.validate(Path(root) if root else None)
    if "MANIFEST" in report.problems:
        print("error: refs: " + "; ".join(report.problems["MANIFEST"]), file=err)
        return 2
    target = report.root / refs.ATTRIBUTION_FILE
    target.write_text(refs.attribution_markdown(report.paragraphs), encoding="utf-8", newline="\n")
    cleared = sum(p.licensed for p in report.paragraphs)
    print(
        f"Wrote {target}: {cleared} paragraph(s) with a recorded licence, "
        f"{len(report.paragraphs) - cleared} not cleared for redistribution",
        file=out,
    )
    return 0


def add_refs_parser(sub: argparse._SubParsersAction) -> None:
    refs = sub.add_parser(
        "refs",
        help="human reference paragraphs (eval/human_refs): validate the manifest, write ATTRIBUTION.md",
    )
    actions = refs.add_subparsers(dest="action", metavar="<action>", required=True)
    check = actions.add_parser(
        "check", help="validate MANIFEST.csv and its files; say whether strategy R has enough examples"
    )
    check.add_argument("--dir", default=None, help="folder to check (default: eval/human_refs)")
    check.set_defaults(func=lambda args: run_refs_check(args.dir))
    attribution = actions.add_parser(
        "attribution", help="write ATTRIBUTION.md (title, authors, year, DOI, licence) from the manifest"
    )
    attribution.add_argument("--dir", default=None, help="folder to use (default: eval/human_refs)")
    attribution.set_defaults(func=lambda args: run_refs_attribution(args.dir))
