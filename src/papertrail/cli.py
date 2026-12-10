"""Command-line entry point: ``uv run papertrail <command>`` (SPEC §11).

Commands that later build steps implement are registered already, so ``--help`` shows the whole
surface; running one of them before its step exits with a non-zero code and says which step adds it.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence

# Commands registered as placeholders until their build step implements them.
PLANNED_COMMANDS: dict[str, tuple[str, str]] = {
    "calibrate-style": ("08", "calibrate style rules on human reference paragraphs (deferred)"),
}
# SPEC §11 also lists an optional `demo-run-dir` (a demo run folder built from fake data). It was not
# built in step 02: fake data in src/ would break the "no fake data outside tests" rule (DEVLOG step 02).


def _configure_stdio() -> None:
    """Windows consoles may default to a legacy code page; force UTF-8 output."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def _not_implemented(name: str, step: str) -> Callable[[argparse.Namespace], int]:
    def handler(_: argparse.Namespace) -> int:
        message = f"error: `papertrail {name}` is not implemented yet (planned for build step {step})."
        print(message, file=sys.stderr)
        return 2

    return handler


def _cmd_doctor(args: argparse.Namespace) -> int:
    from papertrail.doctor import run_doctor

    return run_doctor(online=args.online, probe_llm=args.probe_llm)


def _cmd_budget(_: argparse.Namespace) -> int:
    from papertrail import config
    from papertrail.llm import format_budget_report, ledger_report

    config.load_env()  # the caps come from .env
    print(format_budget_report(ledger_report()))
    return 0


def _cmd_lint(args: argparse.Namespace) -> int:
    from papertrail.tools.style_lint import run_lint

    return run_lint(args.file, config_path=args.config, rule_set=args.lint_rules)


def _cmd_search(args: argparse.Namespace) -> int:
    from papertrail import config
    from papertrail.tools.paper_tools import run_search

    config.load_env()  # S2_API_KEY and PAPERTRAIL_CONTACT come from .env
    return run_search(args.query, source=args.source, limit=args.limit)


def _cmd_scout(args: argparse.Namespace) -> int:
    from papertrail import config
    from papertrail.scout_command import run_scout_command

    config.load_env()  # keys, models and caps come from .env; must happen before the run is created
    return run_scout_command(args.brief, scout=args.scout, mode=args.mode)


def _cmd_ideate(args: argparse.Namespace) -> int:
    from papertrail import config
    from papertrail.ideate_command import run_ideate_command

    config.load_env()  # keys, models, caps and S2_API_KEY come from .env
    return run_ideate_command(args.run_id, auto=args.auto, choice=args.choice)


def _cmd_draft(args: argparse.Namespace) -> int:
    from papertrail import config
    from papertrail.draft_command import run_draft_command

    config.load_env()  # keys, models and caps come from .env
    return run_draft_command(args.run_id)


def _cmd_revise(args: argparse.Namespace) -> int:
    from papertrail import config
    from papertrail.revise_command import run_revise_command

    config.load_env()  # keys, models and caps come from .env
    return run_revise_command(
        args.run_id,
        strategy=args.strategy,
        rounds=args.rounds,
        chain=args.chain,
        keep_going=args.keep_going,
        lint_rules=args.lint_rules,
    )


def _cmd_run(args: argparse.Namespace) -> int:
    from papertrail import config
    from papertrail.pipeline_command import run_pipeline_command

    config.load_env()  # keys, models, caps and the strategy setting come from .env, before the run exists
    return run_pipeline_command(
        args.brief,
        mode=args.mode,
        strategy=args.strategy,
        auto=args.auto,
        run_id=args.run_id,
        max_rounds=args.max_rounds,
    )


def _cmd_resume(args: argparse.Namespace) -> int:
    from papertrail import config
    from papertrail.pipeline_command import resume_pipeline_command

    config.load_env()  # keys, models and caps come from .env
    return resume_pipeline_command(args.run_id)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="papertrail",
        description="PaperTrail: grounded research-paper drafting with a write -> score -> revise loop.",
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    doctor = sub.add_parser(
        "doctor", help="check Python, packages, folders, keys (and services with --online)"
    )
    doctor.add_argument("--online", action="store_true", help="also check that OpenAI, S2 and arXiv answer")
    doctor.add_argument(
        "--probe-llm",
        action="store_true",
        help="probe what the configured models accept (tiny cached calls, well under $0.01) and write "
        "capabilities.json",
    )
    doctor.set_defaults(func=_cmd_doctor)

    budget = sub.add_parser("budget", help="spending so far, share of the cap, by node and model, cache hits")
    budget.set_defaults(func=_cmd_budget)

    lint = sub.add_parser("lint", help="style diagnostics for a Markdown or text file (not an AI detector)")
    lint.add_argument("--file", required=True, help="Markdown or text file; # and ## headings split sections")
    lint.add_argument("--config", help="JSON file with weights, thresholds, word_weights, target_density")
    lint.add_argument(
        "--lint-rules",
        choices=("v1", "v2"),
        default=None,
        help="style rule set: v2 (default: the original rules plus rules from Wikipedia's "
        '"Signs of AI writing" and four extra rules, triad_weak at 0) or v1 (the original rules); '
        "recorded in the chain's settings and input hash",
    )
    lint.set_defaults(func=_cmd_lint)

    search = sub.add_parser(
        "search", help="search Semantic Scholar or arXiv and print a table (tool self-test)"
    )
    search.add_argument("query", help='plain keywords, e.g. "bitcoin price prediction"')
    search.add_argument("--source", choices=("s2", "arxiv"), required=True, help="s2 = Semantic Scholar")
    search.add_argument("--limit", type=int, default=10, help="number of results (default 10)")
    search.set_defaults(func=_cmd_search)

    scout = sub.add_parser(
        "scout", help="literature search (agent or scripted scout) and evidence extraction for a brief"
    )
    scout.add_argument("--brief", required=True, help="task file, e.g. eval/tasks/dev/DEV-01.yaml")
    scout.add_argument(
        "--scout",
        choices=("agent", "scripted"),
        default="agent",
        help="agent: the model decides what to search (falls back to scripted); scripted: fixed steps",
    )
    scout.add_argument(
        "--mode", choices=("quick", "full"), default="full", help="full: 6-12 sources (default); quick: 4-5"
    )
    scout.set_defaults(func=_cmd_scout)

    ideate = sub.add_parser(
        "ideate", help="generate candidate ideas, check their novelty and pick one (continues a scouted run)"
    )
    ideate.add_argument("--run-id", required=True, help="a run that finished `papertrail scout`")
    how = ideate.add_mutually_exclusive_group()
    how.add_argument(
        "--auto",
        action="store_true",
        help="pick by rule: drop ideas judged likely_already_done, take the highest novelty score",
    )
    how.add_argument(
        "--choice",
        metavar="N",
        help="pick candidate N (1, 2, ... or I1, I2, ...) without asking; without --auto or --choice the "
        "command asks in the terminal",
    )
    ideate.set_defaults(func=_cmd_ideate)

    draft = sub.add_parser(
        "draft",
        help="plan, write and verify the paper up to the frozen v0 (continues a run with a chosen idea)",
    )
    draft.add_argument("--run-id", required=True, help="a run whose idea was picked with `papertrail ideate`")
    draft.set_defaults(func=_cmd_draft)

    revise = sub.add_parser(
        "revise",
        help="run a revision chain (write -> score -> revise) from a run's frozen v0 and print every round",
    )
    revise.add_argument("--run-id", required=True, help="a run whose v0 is frozen (`papertrail draft`)")
    revise.add_argument(
        "--strategy",
        choices=("O", "G", "H", "R"),
        required=True,
        help="O: targeted edits of the linter's findings; G: generic 'write like a human' rewrite (control "
        "arm); H: humanizer rewrite agent with evidence tools, one session per body section (step 09B); R: "
        "full rewrite of every paragraph from its claim cards, with human-written examples (step 09C)",
    )
    revise.add_argument(
        "--rounds",
        type=int,
        default=None,
        help="at most this many rounds (O and G: 1-5, default the run mode's limit, 2 in full mode, 1 in "
        "quick mode; H: 1-2, default 1; R: 1-5, default 2)",
    )
    revise.add_argument(
        "--chain",
        default=None,
        help="name of the chain folder runs/<id>/chains/<name>/ (default: the strategy letter); a chain made "
        "with other inputs is never replaced, so a changed loop runs as another chain",
    )
    revise.add_argument(
        "--keep-going",
        action="store_true",
        help="experiments only (O, G, R): do not stop at a plateau; every round starts from the latest "
        "version whether or not it met the gain rule, until --rounds. The final version stays the last one "
        "that met the rule",
    )
    revise.add_argument(
        "--lint-rules",
        choices=("v1", "v2"),
        default=None,
        help="style rule set: v2 (default: the original rules plus rules from Wikipedia's "
        '"Signs of AI writing" and four extra rules, triad_weak at 0) or v1 (the original rules); '
        "recorded in the chain's settings and input hash",
    )
    revise.set_defaults(func=_cmd_revise)

    run = sub.add_parser(
        "run",
        help="the whole pipeline from a brief to final.md (LangGraph: scout, read, ideas, plan, draft, "
        "verify, revision loop, finalize)",
    )
    run.add_argument("--brief", required=True, help="task file, e.g. eval/tasks/dev/DEV-01.yaml")
    run.add_argument(
        "--mode", choices=("quick", "full"), required=True, help="quick: 4-5 sources, 1 round; full: 6-12, 2"
    )
    run.add_argument(
        "--strategy",
        choices=("O", "H", "R"),
        default=None,
        help="revision loop: O targeted edits, H humanizer rewrite agent, R full rewrite from claim cards "
        "(default: PAPERTRAIL_STYLE_STRATEGY, else O)",
    )
    run.add_argument(
        "--auto",
        action="store_true",
        help="the --auto rule picks the idea; without it the terminal asks (only when it is interactive)",
    )
    run.add_argument(
        "--run-id", default=None, help="continue this existing run (same brief and mode) instead of a new one"
    )
    run.add_argument(
        "--max-rounds",
        type=int,
        default=None,
        help="at most this many revision rounds (O: 1-5, default the mode's limit; H: 1-2, default 1; R: "
        "1-5, default 2 and never above the mode's limit)",
    )
    run.set_defaults(func=_cmd_run)

    resume = sub.add_parser(
        "resume", help="continue a stopped or failed run from its archive; finished steps are reused"
    )
    resume.add_argument("--run-id", required=True, help="the run to continue (its folder under runs/)")
    resume.set_defaults(func=_cmd_resume)

    from papertrail.scan_command import add_scan_parser  # light module: the scan code loads on use

    add_scan_parser(sub)

    from papertrail.refs_command import add_refs_parser  # light module: the checks load on use

    add_refs_parser(sub)

    from papertrail.evalkit.commands import add_eval_parsers  # baseline, eval, study, failures (step 13)

    add_eval_parsers(sub)

    from papertrail.probe_command import add_probe_parser  # detector probes (step 09D)

    add_probe_parser(sub)

    for name, (step, summary) in PLANNED_COMMANDS.items():
        placeholder = sub.add_parser(name, help=f"{summary} (step {step}, not implemented yet)")
        placeholder.set_defaults(func=_not_implemented(name, step), placeholder=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args, unknown = parser.parse_known_args(list(argv) if argv is not None else None)
    if unknown and not getattr(args, "placeholder", False):
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    return int(args.func(args) or 0)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
