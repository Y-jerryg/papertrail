"""Command-line glue of the evaluation tooling (SPEC section 11; build step 13):

    papertrail baseline --brief <file> [--no-citation-check]
    papertrail eval run --split dev|heldout [--only <task,...>] [--arms B0,v0,G,O,H,R] [--no-citation-check]
    papertrail eval audit-sample --split dev|heldout [--only <task,...>] [--arm <arm>] [--edit-arms <arm,...>]
    papertrail eval audit-import --split dev|heldout
    papertrail eval report --split dev|heldout
    papertrail study build [--split dev|heldout] [--arm O|H|R] [--readers N] [--dry-run]
    papertrail study score [--dry-run]
    papertrail failures add --stage S --type T --summary "..." --detected-by D [...]

Exit codes: 0 done; 1 something failed while running (an arm, a model call; the message says what and how
to continue); 2 unusable input.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from typing import Any, TextIO

from papertrail import config


def _split_list(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [part.strip() for part in value.split(",") if part.strip()]


# =========================================================================== baseline
def run_baseline_command(
    brief_path: str,
    *,
    citation_check: bool = True,
    out: TextIO | None = None,
    err: TextIO | None = None,
    gateway: Any = None,
    searchers: Any = None,
    runs_dir: Any = None,
) -> int:
    from papertrail.evalkit import baseline
    from papertrail.llm import LLMError, LLMGateway
    from papertrail.schemas import SECTION_NAMES, TaskFileError, load_task
    from papertrail.store import ArchiveError

    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        brief, _meta = load_task(brief_path)
    except (TaskFileError, OSError) as exc:
        print(f"error: baseline: cannot use the brief {brief_path}: {exc}", file=err)
        return 2
    print(
        f"Baseline B0 for task {brief.task_id or '-'}: one writer call with the "
        f"{config.BASELINE_PROMPT_ID} prompt (the brief only; no tools, evidence or loop)",
        file=out,
    )
    try:
        result = baseline.run_baseline(brief, gateway or LLMGateway(), runs_dir=runs_dir)
    except (LLMError, ArchiveError, baseline.BaselineError) as exc:
        print(f"error: baseline: the baseline call failed: {type(exc).__name__}: {exc}", file=err)
        print("Nothing is filled in instead. Running the command again makes a new baseline run.", file=err)
        return 1
    store, analysis = result.store, result.analysis
    print(f"Run {store.run_id} (kind baseline, model {analysis['model']})", file=out)
    print(f"Run folder: {store.root}", file=out)
    print(f"Title: {analysis['title'] or '(none found)'}", file=out)
    words = analysis["words_by_section"]
    print(
        f"Structure: {analysis['structure']}; words in the six sections: {analysis['words_total']} ("
        + ", ".join(f"{name} {words[name]}" for name in SECTION_NAMES)
        + ")",
        file=out,
    )
    if analysis["sections_missing"]:
        print(
            f"  Sections not found: {', '.join(analysis['sections_missing'])}. This is reported as it "
            "is; the "
            "draft is not repaired, and it gets no style, readability or scan numbers.",
            file=out,
        )
    for item in analysis["other_sections"]:
        print(f"  Other part (none of the six): {item['title']!r}, {item['words']} words", file=out)
    markers = analysis["own_citation_markers"]["counts"]
    print(
        f"Reference list: {len(analysis['references'])} entr(ies); own citation markers in the body: "
        + (", ".join(f"{kind} {count}" for kind, count in markers.items()) or "none"),
        file=out,
    )
    if citation_check:
        try:
            screen = baseline.run_citation_check(store, searchers=searchers)
        except Exception as exc:  # the screen is reported, never faked; the draft itself is kept
            print(f"error: baseline: the citation screen failed: {type(exc).__name__}: {exc}", file=err)
            print(
                f"The baseline draft is kept in {store.root}; run the command again to repeat the screen.",
                file=err,
            )
            return 1
        counts = ", ".join(f"{name} {count}" for name, count in screen["counts"].items())
        print(
            f"Citation screen (automatic first pass, services: {', '.join(screen['services_asked'])}): "
            f"{counts}",
            file=out,
        )
        print(
            f"  Table for the human review: {store.path(baseline.CITATIONS_CSV)} (fill in human_verdict: "
            f"{', '.join(baseline.HUMAN_CITATION_VERDICTS)}). The reviewed counts are the ones to report.",
            file=out,
        )
    else:
        print("Citation screen: not run (--no-citation-check)", file=out)
    print(f"Files: {baseline.BASELINE_MD} (the reply), {baseline.BASELINE_JSON} (what it contains)", file=out)
    print(
        f"Cost of this command: ${result.cost_usd:.6f}"
        + (" (reused from the archive)" if result.reused else ""),
        file=out,
    )
    return 0


# =========================================================================== eval
def run_eval_command(
    args: argparse.Namespace, *, out: TextIO | None = None, err: TextIO | None = None, deps: Any = None
) -> int:
    from papertrail.evalkit import report, runner, sampling
    from papertrail.evalkit.tasks import EvalInputError
    from papertrail.schemas import ContractViolation

    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        if args.action == "run":
            deps = deps or runner.EvalDeps()
            if getattr(args, "no_citation_check", False):
                deps.citation_check = False
            chains: dict[str, str] = {}
            for item in _split_list(getattr(args, "chains", None)) or []:
                arm, _, name = item.partition("=")
                if arm.strip() not in config.EVAL_CHAIN_ARMS or not name.strip():
                    print(
                        "error: eval run: --chains takes ARM=NAME pairs for the arms "
                        f"{', '.join(config.EVAL_CHAIN_ARMS)}, got {item!r}",
                        file=err,
                    )
                    return 2
                chains[arm.strip()] = name.strip()
            result = runner.run_eval(
                args.split, only=_split_list(args.only), arms=args.arms, deps=deps, out=out, chains=chains
            )
            return 1 if result.failed else 0
        if args.action == "audit-sample":
            state = runner.read_state(args.split)
            drawn = sampling.build_samples(
                args.split,
                state,
                only=_split_list(args.only),
                arm=args.arm,
                edit_arms=_split_list(args.edit_arms),
                runs_dir=getattr(deps, "pipeline", None) and deps.pipeline.runs_dir,
            )
            print(
                f"Samples for split {args.split} (seed {config.EVAL_SAMPLE_SEED}; drawn before anyone "
                "reads the "
                "texts):",
                file=out,
            )
            print(
                f"  support sheet: {drawn['folder'] / sampling.SUPPORT_SHEET}: {drawn['support_rows']} "
                f"sentence(s), system version = arm {drawn['support_arm']} ({drawn['support_arm_reason']}); "
                f"{drawn['support_sheet']}",
                file=out,
            )
            print(
                f"  edit sheet:    {drawn['folder'] / sampling.EDITS_SHEET}: {drawn['edit_rows']} accepted "
                f"edit(s); {drawn['edits_sheet']}",
                file=out,
            )
            for task_id, info in drawn["populations"].items():
                system = info.get("system")
                if system:
                    low = " (below the minimum of 6: say so in the report)" if system["below_minimum"] else ""
                    print(
                        f"  {task_id}: {system['sampled']} of {system['cited_sentences']} cited "
                        "sentence(s) of "
                        f"{system['version_id']}{low}",
                        file=out,
                    )
            for line in drawn["skipped"]:
                print(f"  not sampled: {line}", file=out)
            print(
                f"Fill in human_verdict (support: {', '.join(config.HUMAN_SUPPORT_VERDICTS)}; edits: "
                f"{', '.join(config.HUMAN_EDIT_VERDICTS)}), then: uv run papertrail eval audit-import "
                "--split "
                f"{args.split}",
                file=out,
            )
            return 0
        if args.action == "audit-import":
            summary = sampling.import_samples(args.split)
            support = summary.get("support")
            if support:
                for label in ("system", "baseline"):
                    group = support[label]
                    counts = ", ".join(f"{name} {count}" for name, count in group["counts"].items())
                    print(
                        f"Support ({label}): {group['judged']} of {group['rows']} judged: {counts}", file=out
                    )
                agreement = support["agreement_with_auto"]
                share = "n/a" if agreement["share"] is None else f"{agreement['share']:.1%}"
                print(
                    "Agreement with the automatic audit (M3a): "
                    f"{agreement['agree']}/{agreement['compared']} = {share}",
                    file=out,
                )
            edits = summary.get("edits")
            if edits:
                for arm, group in edits["by_arm"].items():
                    counts = ", ".join(f"{name} {count}" for name, count in group["counts"].items())
                    print(
                        f"Edits (arm {arm}): {group['judged']} of {group['rows']} judged: {counts}", file=out
                    )
            print(f"Written: {sampling.audit_dir(args.split) / sampling.SUMMARY_FILE}", file=out)
            return 0
        if args.action == "report":
            built = report.build_report(
                args.split, runs_dir=getattr(deps, "pipeline", None) and deps.pipeline.runs_dir
            )
            done = sum(1 for row in built["rows"] if row["status"] == "done")
            print(
                f"Report for split {args.split}: {built['report']} ({len(built['tasks'])} task(s), arms "
                f"{', '.join(built['arms'])}; {done} of {len(built['rows'])} arm result(s) available)",
                file=out,
            )
            print(
                f"Also written: {report.METRICS_JSON}, {report.METRICS_CSV}, {report.CANDIDATES_FILE} "
                f"({built['candidates']} of {built['failures']} failure case(s)), "
                f"{len(built['charts'])} chart(s)",
                file=out,
            )
            return 0
        if args.action == "plateau":
            from papertrail.evalkit import plateau

            try:
                built = plateau.build_plateau(
                    args.split,
                    runner.read_state(args.split),
                    tasks=_split_list(args.tasks) or [],
                    chains=_split_list(args.chains) or [],
                    runs_dir=getattr(deps, "pipeline", None) and deps.pipeline.runs_dir,
                )
            except plateau.PlateauError as exc:
                print(f"error: eval plateau: {exc}", file=err)
                return 2
            print(f"Plateau table (E1) for split {args.split}: {built.folder}", file=out)
            for chain in built.chains:
                print(
                    f"  {chain['task']} {chain['arm']:<4} strategy {chain['strategy']}: "
                    f"{chain['rounds']} round(s), "
                    f"stop {chain['stop_reason']}, final {chain['final_version_id']}, D "
                    f"{chain['d_start']:.2f} -> {chain['d_final']:.2f}"
                    + (" (keep going)" if chain["keep_going"] else ""),
                    file=out,
                )
            for line in built.missing:
                print(f"  missing: {line}", file=out)
            print("Files: " + ", ".join(path.name for path in built.files), file=out)
            return 0
    except EvalInputError as exc:
        print(f"error: eval {args.action}: {exc}", file=err)
        return 2
    except ContractViolation as exc:
        print(f"error: eval {args.action}: {exc}", file=err)
        print(
            "A mock detector score never enters a report. Remove it from the run's scores/gptzero/ folder.",
            file=err,
        )
        return 2
    print(f"error: eval: unknown action {args.action!r}", file=err)
    return 2


# =========================================================================== study
def run_study_command(
    args: argparse.Namespace, *, out: TextIO | None = None, err: TextIO | None = None, deps: Any = None
) -> int:
    from papertrail.evalkit import runner, study
    from papertrail.evalkit.tasks import EvalInputError

    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        if args.action == "build":
            split = args.split or ("dev" if args.dry_run else "heldout")
            state = runner.read_state(split)
            built = study.build_study(
                state,
                split=split,
                arm=args.arm,
                readers=args.readers,
                dry_run=args.dry_run,
                runs_dir=getattr(deps, "pipeline", None) and deps.pipeline.runs_dir,
            )
            kind = "TRIAL sheets (dry run; not the real study)" if built.dry_run else "Reader sheets"
            print(
                f"{kind} from split {built.split}, A1 = final version of arm {built.arm}: "
                f"{built.units} content "
                f"unit(s), {built.human} human paragraph(s), {len(built.readers)} reader(s)",
                file=out,
            )
            for path in built.files:
                print(f"  {path}", file=out)
            print(f"  answer key (private, do not send to readers): {built.key_file}", file=out)
            for warning in built.warnings:
                print(f"  warning: {warning}", file=out)
            print(
                "Send each reader their CSV (or the HTML to print) with "
                "eval/study/READER_INSTRUCTIONS.md; put "
                f"the returned CSVs into {built.folder / study.RESPONSES_DIR} and run `papertrail "
                "study score`" + (" --dry-run" if built.dry_run else ""),
                file=out,
            )
            return 0
        if args.action == "score":
            folder = config.study_dir() / study.DRY_RUN_DIR if args.dry_run else config.study_dir()
            result = study.score_study(
                key_file=folder / study.PRIVATE_DIR / study.KEY_FILE,
                responses=folder / study.RESPONSES_DIR,
                out_dir=folder,
            )
            print(study.score_markdown(result), file=out)
            print(f"Written: {folder / 'score.json'}, {folder / 'score.md'}", file=out)
            return 0
    except EvalInputError as exc:  # StudyError is one
        print(f"error: study {args.action}: {exc}", file=err)
        return 2
    print(f"error: study: unknown action {args.action!r}", file=err)
    return 2


# =========================================================================== failures
def run_failures_command(
    args: argparse.Namespace, *, out: TextIO | None = None, err: TextIO | None = None
) -> int:
    from papertrail.store import append_failure

    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        record = append_failure(
            stage=args.stage,
            type=args.type,
            summary=args.summary,
            detected_by=args.detected_by,
            severity=args.severity,
            run_id=args.run_id,
            task_id=args.task_id,
            evidence_path=args.evidence_path,
            root_cause=args.root_cause,
            fix=args.fix,
            status=args.status,
        )
    except ValueError as exc:
        print(f"error: failures add: {exc}", file=err)
        return 2
    print(
        f"Added {record['id']} ({record['type']}, severity {record['severity']}) to {config.failures_file()}",
        file=out,
    )
    return 0


# =========================================================================== parsers
def _cmd_baseline(args: argparse.Namespace) -> int:
    config.load_env()  # keys, models and caps come from .env
    return run_baseline_command(args.brief, citation_check=not args.no_citation_check)


def _cmd_eval(args: argparse.Namespace) -> int:
    if args.action == "run":
        config.load_env()
    return run_eval_command(args)


def _cmd_study(args: argparse.Namespace) -> int:
    return run_study_command(args)


def _cmd_failures(args: argparse.Namespace) -> int:
    return run_failures_command(args)


def add_eval_parsers(sub: Any) -> None:
    """Register ``baseline``, ``eval``, ``study`` and ``failures`` on the top-level subparsers."""
    from papertrail.store import FAILURE_DETECTORS, FAILURE_STATUSES, FAILURE_TYPES

    arms = ", ".join(config.EVAL_ARMS)
    baseline = sub.add_parser(
        "baseline", help="B0 baseline: the same writer model, the brief only, one call; stored as its own run"
    )
    baseline.add_argument("--brief", required=True, help="task file, e.g. eval/tasks/dev/DEV-01.yaml")
    baseline.add_argument(
        "--no-citation-check",
        action="store_true",
        help="do not screen the reference list against Semantic Scholar and arXiv",
    )
    baseline.set_defaults(func=_cmd_baseline)

    evaluation = sub.add_parser("eval", help="evaluation runs, human spot-check sheets and the report")
    actions = evaluation.add_subparsers(dest="action", metavar="<action>", required=True)
    run = actions.add_parser(
        "run", help="run the arms on every task of a split: B0, the system run to v0, the revision chains"
    )
    run.add_argument("--split", choices=config.EVAL_SPLITS, required=True)
    run.add_argument("--only", help="comma-separated task ids, e.g. DEV-01")
    run.add_argument(
        "--arms",
        help=f"comma-separated arms out of {arms} (default: all on dev; on heldout the "
        "`heldout_arms:` line of "
        "eval/PREREGISTRATION.md)",
    )
    run.add_argument("--no-citation-check", action="store_true", help="skip the baseline's citation screen")
    run.add_argument(
        "--chains",
        help="ARM=NAME pairs, e.g. O=O-fix,G=G-fix: run these arms as chains of another name in the same "
        "system run (a rerun under changed code never replaces an archived chain; the earlier result stays "
        "in the state file)",
    )
    sample = actions.add_parser(
        "audit-sample", help="draw the fixed-seed sheets for the human checks (claim support, accepted edits)"
    )
    sample.add_argument("--split", choices=config.EVAL_SPLITS, required=True)
    sample.add_argument("--only", help="comma-separated task ids")
    sample.add_argument(
        "--arm",
        help="system version of the support sample: v0 or the final version of G, O, H or R (default: the "
        "pre-registered selected_arm, else v0)",
    )
    sample.add_argument(
        "--edit-arms", help="comma-separated chains for the edit sample (default: every chain run)"
    )
    imported = actions.add_parser(
        "audit-import", help="read the filled-in sheets: verdict counts and agreement"
    )
    imported.add_argument("--split", choices=config.EVAL_SPLITS, required=True)
    report = actions.add_parser(
        "report", help="write eval/results/<split>/report.md with every table and chart"
    )
    report.add_argument("--split", choices=config.EVAL_SPLITS, required=True)
    plateau = actions.add_parser(
        "plateau",
        help="the plateau experiment (E1): per-round table and figures of named chains in the tasks' "
        "system runs, written to eval/results/plateau/",
    )
    plateau.add_argument("--split", choices=config.EVAL_SPLITS, default="dev")
    plateau.add_argument("--tasks", required=True, help="comma-separated task ids, e.g. DEV-01,DEV-04")
    plateau.add_argument("--chains", required=True, help="comma-separated chain names, e.g. G5,O5,R5")
    evaluation.set_defaults(func=_cmd_eval)

    study = sub.add_parser("study", help="reader-study sheets and scoring (human vs generated paragraphs)")
    study_actions = study.add_subparsers(dest="action", metavar="<action>", required=True)
    build = study_actions.add_parser(
        "build", help="one CSV and one printable HTML page per reader, and the key"
    )
    build.add_argument(
        "--split",
        choices=config.EVAL_SPLITS,
        default=None,
        help="the runs the generated paragraphs come from (default: heldout; with --dry-run: dev)",
    )
    build.add_argument(
        "--arm", help="the arm whose final version is A1 (default: the pre-registered selected_arm)"
    )
    build.add_argument(
        "--readers", type=int, default=config.STUDY_READERS, help="number of readers (default 3)"
    )
    build.add_argument(
        "--dry-run",
        action="store_true",
        help="a trial of the tool: writes to eval/study/dry_run/, marks the sheets as a trial, and goes "
        "on with "
        "a warning when there are too few paragraphs",
    )
    score = study_actions.add_parser("score", help="score the returned sheets in eval/study/responses/")
    score.add_argument("--dry-run", action="store_true", help="score the trial in eval/study/dry_run/")
    study.set_defaults(func=_cmd_study)

    failures = sub.add_parser("failures", help="the failure log eval/failures.jsonl")
    failure_actions = failures.add_subparsers(dest="action", metavar="<action>", required=True)
    add = failure_actions.add_parser(
        "add", help="append one failure case (fields of eval/PROTOCOL.md section 7)"
    )
    add.add_argument("--stage", required=True, help="where it happened, e.g. scout, verify, style_loop, ui")
    add.add_argument("--type", required=True, choices=FAILURE_TYPES)
    add.add_argument("--summary", required=True, help="what happened, concretely")
    add.add_argument("--detected-by", required=True, choices=FAILURE_DETECTORS)
    add.add_argument("--severity", type=int, choices=(1, 2, 3), default=2)
    add.add_argument("--run-id")
    add.add_argument("--task-id")
    add.add_argument("--evidence-path")
    add.add_argument("--root-cause")
    add.add_argument("--fix")
    add.add_argument("--status", choices=FAILURE_STATUSES, default="open")
    failures.set_defaults(func=_cmd_failures)


def main(
    argv: Sequence[str] | None = None,
) -> int:  # pragma: no cover - the real entry point is papertrail.cli
    from papertrail.cli import main as cli_main

    return cli_main(argv)


__all__ = [
    "add_eval_parsers",
    "run_baseline_command",
    "run_eval_command",
    "run_failures_command",
    "run_study_command",
]
