"""``papertrail probe``: paragraph-level detector probes (build step 09D).

    probe init      fix the three probe paragraphs (v0 paragraphs of dev-set runs)
    probe add       register a text written in place of a probe paragraph (a person's rewrite, a file)
    probe generate  let the base model write samples for a level and register the ones to scan
    probe auc       R1: the local detectors on v0 paragraphs against human paragraphs
    probe scan      score the registered probes: GPTZero (official API), the local detectors, or both
    probe audit     run the content audit on a registered text that came from outside the levels
    probe relabel   correct the method, generator and note of a probe; text and scores stay, the
                    earlier labels and the reason are kept in the record
    probe best      R7: the prompt and model combinations ranked by detector score
    probe table     write probe.csv and probe.md

Nothing here reads ``eval/tasks/heldout``. GPTZero is reached through its official API only.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO


def _streams(out: TextIO | None, err: TextIO | None) -> tuple[TextIO, TextIO]:
    return out or sys.stdout, err or sys.stderr


def _ids(value: str | None) -> list[str] | None:
    return [part.strip() for part in value.split(",") if part.strip()] if value else None


def run_probe_init(sets: Sequence[str], *, reason: str | None = None, out: TextIO | None = None) -> int:
    from papertrail import probe

    out, _ = _streams(out, None)
    chosen: dict[str, tuple[str, str]] = {}
    for item in sets:
        paragraph_id, sep, where = item.partition("=")
        run_id, sep2, block_id = where.partition(":")
        if not (sep and sep2 and paragraph_id.strip() and run_id.strip() and block_id.strip()):
            raise probe.ProbeError(f"--set {item!r}: expected <P-A|P-B|P-C>=<run id>:<block id>")
        chosen[paragraph_id.strip()] = (run_id.strip(), block_id.strip())
    known = probe.set_paragraphs(chosen, reason=reason)
    for paragraph in known.values():
        cards = "no claim cards" if paragraph.cards is None else f"{len(paragraph.cards)} claim cards"
        print(
            f"{paragraph.id}: {paragraph.task_id} run {paragraph.run_id} {paragraph.block_id}, "
            f"{paragraph.words} words, D {paragraph.density:.2f}, FK grade {paragraph.fk_grade:.1f}, {cards}",
            file=out,
        )
    print(f"Fixed in {probe.results_dir() / probe.PARAGRAPHS_FILE}", file=out)
    return 0


def run_probe_add(
    *, method: str, source: str, file: str, generator: str, note: str = "", out: TextIO | None = None
) -> int:
    from papertrail import probe

    out, _ = _streams(out, None)
    path = Path(file)
    if not path.is_file():
        raise probe.ProbeError(f"{path} does not exist")
    text = path.read_bytes().decode("utf-8-sig")
    record = probe.add_probe(
        method=method, source=probe.paragraph(source), text=text, generator=generator, note=note
    )
    checks = record["checks"]
    print(
        f"Registered {record['id']} ({method}, {source}): {record['words']} words (source "
        f"{record['source_words']}), D {record['density']:.2f}, FK grade {record['fk_grade']:.1f} (source "
        f"{record['source_fk_grade']:.1f})",
        file=out,
    )
    if not checks["applicable"]:
        print("  checks: not applicable (the source paragraph itself)", file=out)
    elif checks["passed"]:
        print("  checks: all passed (quality guard, citation checks, copy check)", file=out)
    else:
        print(f"  checks: FAILED ({', '.join(checks['failed'])})", file=out)
        for message in checks["messages"]:
            print(f"    - {message}", file=out)
    return 0


def _local_scorer(names: Sequence[str] | None = None) -> Any:
    from papertrail.tools import local_detector

    def score(texts: Sequence[str]) -> dict[str, list[float]]:
        return local_detector.score_all(texts, names)

    return score


def run_probe_auc(*, out: TextIO | None = None) -> int:
    from papertrail import probe_local

    out, _ = _streams(out, None)
    result = probe_local.run_auc(_local_scorer())
    print(probe_local.auc_markdown(result), file=out)
    return 0


def run_probe_generate(
    *,
    level: str,
    paragraphs: str | None = None,
    rank: str = "auto",
    candidates: int | None = None,
    select: str = "first",
    models: str | None = None,
    prompts: str | None = None,
    keep: bool = False,
    budget: float | None = None,
    retry_failed: bool = False,
    out: TextIO | None = None,
) -> int:
    from papertrail import config, probe, probe_controlled, probe_generate, probe_judged, probe_local
    from papertrail.llm import LLMGateway
    from papertrail.tools import base_model

    out, _ = _streams(out, None)
    wanted = _ids(paragraphs) or list(probe.read_paragraphs())
    if not wanted:
        raise probe.ProbeError("no probe paragraph is fixed yet: run `papertrail probe init` first")
    rank_by = None
    if level == "B1" and rank in ("auto", "local"):
        auc = probe_local.read_auc()
        rank_by = auc["rank_by"] if auc else None
        if rank == "local" and rank_by is None:
            raise probe.ProbeError(
                "--rank local: no local detector qualified in `probe auc` (or it was not run)"
            )
    scorer = _local_scorer() if rank_by else None
    gateway = LLMGateway(node=f"probe/{level}")
    if level not in ("R3", "R7"):
        print(f"Level {level} with {gateway.model_for(base_model.ROLE)} at {config.ollama_host()}", file=out)

    def say(line: str) -> None:
        print(line, file=out)

    if level == "R7":
        from papertrail import probe_api

        if not models or not prompts:
            raise probe.ProbeError("level R7 needs --models and --prompts")
        specs = probe_api.parse_models(models)
        keys = probe_api.parse_prompts(prompts)
        limit = config.PROBE_R7_STEP_BUDGET_USD if budget is None else budget
        records = probe.read_probes()
        first = [r for r in probe_api.chat_samples(records) if r["id"].startswith("RC-")]
        needed = config.PROBE_R7_CHAT_SAMPLES_FIRST
        if len(first) < needed:
            raise probe.ProbeError(
                f"the user's order is to scan the {needed} further chat-interface samples first; "
                f"{len(first)} scanned chat_rewrite probe(s) with an RC- id so far. Register them (`probe "
                "add --method chat_rewrite`), audit and scan them, then run R7"
            )
        all_ai = all(r["gptzero"]["ai"] >= config.PROBE_R7_ALL_AI_FROM for r in first)
        if all_ai and (keep or keys != ["user"] or len(specs) != 1):
            raise probe.ProbeError(
                f"all {len(first)} chat-interface samples scan as AI 1.000, so by the user's rule R7 runs "
                "only the user's prompt with the closest model on the three paragraphs and then stops: "
                "give --prompts user, one --models entry and no --keep"
            )
        print(
            f"Level R7, {'second step (keep lines)' if keep else 'first step'}: prompts {', '.join(keys)}; "
            f"models {'; '.join(s.label for s in specs)}; step budget ${limit:.2f}, of which "
            f"${probe_api.step_spent_usd():.4f} is spent (ledger)",
            file=out,
        )
        record = probe_api.generate_r7(
            gateway,
            [probe.paragraph(paragraph_id) for paragraph_id in wanted],
            models=specs,
            prompts=keys,
            keep=keep,
            budget_usd=limit,
            retry_failed=retry_failed,
            progress=say,
        )
        print(
            f"Registered {', '.join(record['registered']) or 'nothing'}; {len(record['failed'])} failed; "
            f"{len(record['skipped'])} cell(s) skipped; ${record['spent_usd']:.4f} spent by this command, "
            f"${record['step_spent_usd']:.4f} by the step so far",
            file=out,
        )
        if record["flagged"]:
            print(
                f"FLAGGED, read before scanning: {', '.join(record['flagged'])} (the reply was not taken as "
                "returned; see each probe's note and generation/R7)",
                file=out,
            )
        return 0
    with base_model.OllamaClient() as client:
        for paragraph_id in wanted:
            source = probe.paragraph(paragraph_id)
            if level == "B1":
                record = probe_generate.generate_b1(
                    gateway, client, source, scorer=scorer, rank_by=rank_by, progress=say
                )
                usable = sum(1 for s in record["samples"] if s["usable"])
                summary = f"{usable} usable of {len(record['samples'])} sample(s)"
            elif level == "B2":
                record = probe_controlled.generate_b2(gateway, client, source, progress=say)
                summary = (
                    f"{record['usable']} usable of {len(record['samples'])} sample(s); "
                    f"{record['passed_checks']} passed the checks, {record['passed_audit']} of the audited "
                    f"ones passed the audit (audit cost ${record['audit_cost_usd']:.4f})"
                )
            elif level == "R3":
                from papertrail import probe_instruct

                record = probe_instruct.generate_r3(gateway, source, progress=say)
                summary = (
                    f"{len(record['samples'])} candidate(s) from {record['model']} at temperature "
                    f"{record['temperature']:g}; {record['passed_checks']} passed the checks "
                    f"(cost ${record['cost_usd']:.4f})"
                )
            elif level == "B4":
                record = probe_judged.generate_b4(gateway, client, source, progress=say)
                if record.get("failed"):
                    summary = record["failed"]
                else:
                    checks = record["checks"]
                    outcome = "passed" if checks["passed"] else "FAILED: " + ", ".join(checks["failed"])
                    audit = (record["audit"] or {}).get("status", "not run")
                    summary = (
                        f"{record['base_sentences']} of {record['sentences']} sentence(s) by the base model; "
                        f"checks {outcome}; audit {audit} (cost ${record['cost_usd']:.4f})"
                    )
            else:
                record = probe_controlled.generate_b3(
                    gateway, client, source, candidates=candidates, select=select, progress=say
                )
                if record.get("failed"):
                    summary = record["failed"]
                else:
                    checks = record["checks"]
                    outcome = "passed" if checks["passed"] else "FAILED: " + ", ".join(checks["failed"])
                    audit = (record["audit"] or {}).get("status", "not run")
                    summary = (
                        f"{record['base_sentences']} of {record['sentences']} sentence(s) by the base model; "
                        f"checks {outcome}; audit {audit} (cost ${record['cost_usd']:.4f})"
                    )
            print(
                f"{paragraph_id}: {summary}; registered {', '.join(record['registered']) or 'nothing'}",
                file=out,
            )
    return 0


def run_probe_scan(
    *,
    which: str = "gptzero",
    probes: str | None = None,
    max_words: int | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    client: Any = None,
) -> int:
    from papertrail import config, probe, probe_local
    from papertrail.tools.detector import DetectorError, GPTZeroClient

    out, err = _streams(out, err)
    if which in ("local", "all"):
        scored = probe_local.score_probes(_local_scorer())
        print(
            f"Local detectors: scored {len(scored)} probe(s){': ' + ', '.join(scored) if scored else ''}",
            file=out,
        )
    if which in ("gptzero", "all"):
        key = config.gptzero_api_key()
        if client is None and key is None:
            print(f"error: probe scan: {config.GPTZERO_KEY_VAR} is not set (official API only)", file=err)
            return 2
        own = client is None
        api = client if client is not None else GPTZeroClient(str(key))
        try:
            probe.scan_gptzero(
                api,
                _ids(probes),
                max_words=config.GPTZERO_API_MAX_WORDS if max_words is None else max_words,
                progress=lambda line: print(line, file=out),
            )
        except DetectorError as exc:
            print(f"error: probe scan: {exc}", file=err)
            return 1
        finally:
            if own:
                api.close()
        print(
            f"GPTZero words used by probes so far: {probe.words_sent():,} of the stop line "
            f"{config.PROBE_GPTZERO_WORD_LIMIT:,}",
            file=out,
        )
    return 0


def run_probe_audit(*, probes: str, out: TextIO | None = None) -> int:
    """The content audit (``reauthor_audit``) of registered probes that came from outside the generating
    levels, e.g. a person's rewrite. The verdict is stored in the probe; a probe is audited once."""
    from papertrail import probe, probe_controlled
    from papertrail.llm import LLMGateway

    out, _ = _streams(out, None)
    known = {record["id"]: record for record in probe.read_probes()}
    wanted = _ids(probes) or []
    missing = [probe_id for probe_id in wanted if probe_id not in known]
    if missing or not wanted:
        raise probe.ProbeError(f"unknown probe(s): {', '.join(missing) or '(none given)'}")
    gateway = LLMGateway(node="probe/audit")
    for probe_id in wanted:
        record = known[probe_id]
        if record["method"] == "v0_original":
            raise probe.ProbeError(f"{probe_id} is the control; there is nothing to audit")
        if record["audit"]["status"] != probe.AUDIT_NOT_RUN:
            print(f"{probe_id}: already audited ({record['audit']['status']})", file=out)
            continue
        result = probe_controlled.audit_text(
            gateway,
            probe.paragraph(record["source"]),
            probe.probe_text(record),
            soft_flags=(record["checks"].get("quality_guard") or {}).get("soft", []),
        )
        probe.update_probe(
            probe_id,
            audit={"status": result["status"], "record": result["record"]},
            cost_usd=round(float(record.get("cost_usd") or 0.0) + result["cost_usd"], 6),
        )
        print(
            f"{probe_id}: audit {result['status']}"
            + (f" ({', '.join(result['failed'])})" if result["failed"] else ""),
            file=out,
        )
        for issue in (result["record"] or {}).get("issues", []):
            print(f"    - {issue}", file=out)
    return 0


def run_probe_relabel(
    *, probe_id: str, method: str, generator: str, note: str, reason: str, out: TextIO | None = None
) -> int:
    """Correct the labels of a registered probe (its text and scores are not touched)."""
    from papertrail import probe

    out, _ = _streams(out, None)
    record = probe.relabel_probe(probe_id, method=method, generator=generator, note=note, reason=reason)
    before = record["corrections"][-1]["before"]
    print(
        f"{probe_id}: method {before['method']} -> {record['method']} (level {before['level']} -> "
        f"{record['level']}); generator {before['generator']!r} -> {record['generator']!r}",
        file=out,
    )
    print("  The text, its hash, the checks, the audit and the scores are unchanged.", file=out)
    return 0


def run_probe_best(*, out: TextIO | None = None) -> int:
    """The first-step R7 combinations, best first, and the second-step ones when there are any."""
    from papertrail import probe, probe_api

    out, _ = _streams(out, None)
    records = probe.read_probes()
    for keep in (False, True):
        rows = probe_api.combinations(records, keep=keep)
        if not rows:
            continue
        print(f"R7, {'second step (keep lines added)' if keep else 'first step'}:", file=out)
        for row in rows:
            scores = ", ".join(f"{p} {'n/a' if v is None else f'{v:.3f}'}" for p, v in row["ai"].items())
            mean = "incomplete" if row["mean"] is None else f"mean ai {row['mean']:.3f}"
            moved = ", ".join(row["paragraphs_moved"]) or "none"
            print(
                f"  {row['prompt_key']} x {row['model']} (effort {row['reasoning_effort'] or 'default'}): "
                f"{mean}; {scores}; not classed ai {row['not_ai']}; checks passed {row['checks_passed']}; "
                f"audit passed {row['audit_passed']}; paragraphs that moved by section 4: {moved} "
                f"(combination moved: {'yes' if row['moved'] else 'no'})",
                file=out,
            )
    try:
        best = probe_api.best_combination(records)
    except probe.ProbeError as exc:
        print(f"No best combination yet: {exc}", file=out)
        return 0
    print(f"Lowest mean ai: --prompts {best['prompt_key']} --models {best['argument']}", file=out)
    return 0


def run_probe_table(*, out: TextIO | None = None) -> int:
    from papertrail import probe

    out, _ = _streams(out, None)
    csv_path, md_path = probe.write_table()
    print(md_path.read_text(encoding="utf-8"), file=out)
    print(f"Written: {csv_path} and {md_path}", file=out)
    return 0


def _dispatch(args: argparse.Namespace) -> int:
    from papertrail import config, probe
    from papertrail.llm import LLMError
    from papertrail.tools.base_model import BaseModelError
    from papertrail.tools.local_detector import LocalDetectorError

    config.load_env()  # GPTZERO_API_KEY, the model names and HF_HOME may come from .env
    action = args.probe_action
    try:
        if action == "init":
            return run_probe_init(args.set, reason=args.reason)
        if action == "add":
            return run_probe_add(
                method=args.method,
                source=args.source,
                file=args.file,
                generator=args.generator,
                note=args.note,
            )
        if action == "generate":
            return run_probe_generate(
                level=args.level,
                paragraphs=args.paragraphs,
                rank=args.rank,
                candidates=args.candidates,
                select=args.select,
                models=args.models,
                prompts=args.prompts,
                keep=args.keep,
                budget=args.budget,
                retry_failed=args.retry_failed,
            )
        if action == "best":
            return run_probe_best()
        if action == "auc":
            return run_probe_auc()
        if action == "relabel":
            return run_probe_relabel(
                probe_id=args.probe,
                method=args.method,
                generator=args.generator,
                note=args.note,
                reason=args.reason,
            )
        if action == "audit":
            return run_probe_audit(probes=args.probes)
        if action == "scan":
            return run_probe_scan(which=args.detector, probes=args.probes, max_words=args.max_words)
        return run_probe_table()
    except (probe.ProbeError, BaseModelError, LocalDetectorError, LLMError) as exc:
        print(f"error: probe {action}: {exc}", file=sys.stderr)
        return 2


def _no_action(parser: argparse.ArgumentParser) -> Any:
    def handler(_: argparse.Namespace) -> int:
        parser.print_help(sys.stderr)
        return 2

    return handler


def add_probe_parser(sub: Any) -> argparse.ArgumentParser:
    """Register ``probe`` and its actions on the ``papertrail`` sub-command parser."""
    from papertrail import probe as probe_module

    parser = sub.add_parser(
        "probe",
        help="detector probes: fixed paragraphs, texts by method, GPTZero and local scores, the table",
        description="Paragraph-level detector probes (build step 09D). GPTZero through the official API "
        "only; "
        "a text is scored once.",
    )
    parser.set_defaults(func=_no_action(parser))
    actions = parser.add_subparsers(dest="probe_action", metavar="<action>")

    init = actions.add_parser("init", help="fix the probe paragraphs (v0 paragraphs of dev-set runs)")
    init.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="P-A=<run id>:<block id>",
        help="one paragraph; repeatable",
    )
    init.add_argument(
        "--reason", help="why an already fixed paragraph is replaced (kept in the file's history)"
    )
    init.set_defaults(func=_dispatch)

    add = actions.add_parser("add", help="register a text written in place of a probe paragraph")
    add.add_argument("--method", required=True, choices=sorted(probe_module.METHODS))
    add.add_argument("--source", required=True, choices=probe_module.PARAGRAPH_IDS)
    add.add_argument("--file", required=True, help="UTF-8 text file with the paragraph")
    add.add_argument("--generator", required=True, help="who or what wrote it, e.g. 'person' or a model name")
    add.add_argument("--note", default="")
    add.set_defaults(func=_dispatch)

    generate = actions.add_parser(
        "generate", help="base-model samples for a level; registers the ones to scan"
    )
    generate.add_argument("--level", required=True, choices=["B1", "B2", "B3", "B4", "R3", "R7"])
    generate.add_argument("--models", help="R7: provider:model[@reasoning effort], separated by commas")
    generate.add_argument("--prompts", help="R7: user, generic or both, separated by commas")
    generate.add_argument("--keep", action="store_true", help="R7: the second step (keep lines added)")
    generate.add_argument(
        "--budget", type=float, help="R7: the step's limit in USD (default: the limit agreed with the user)"
    )
    generate.add_argument(
        "--retry-failed", action="store_true", help="R7: send again the cells whose earlier sample failed"
    )
    generate.add_argument("--candidates", type=int, help="B3: one-sentence samples per sentence (default 8)")
    generate.add_argument(
        "--select",
        choices=["first", "coverage"],
        default="first",
        help="B3: which passing candidate is taken: the first, or the one covering most of the note",
    )
    generate.add_argument("--paragraphs", help="comma-separated paragraph ids (default: all fixed ones)")
    generate.add_argument(
        "--rank",
        choices=["auto", "local", "random"],
        default="auto",
        help="auto: the local detector that qualified in `probe auc`, else at random",
    )
    generate.set_defaults(func=_dispatch)

    auc = actions.add_parser("auc", help="R1: local detectors on v0 paragraphs against human paragraphs")
    auc.set_defaults(func=_dispatch)

    scan = actions.add_parser("scan", help="score the registered probes that have no score yet")
    scan.add_argument("--detector", choices=["gptzero", "local", "all"], default="gptzero")
    scan.add_argument("--probes", help="comma-separated probe ids (default: every probe without a score)")
    scan.add_argument("--max-words", type=int, help="refuse to send more words than this in one command")
    scan.set_defaults(func=_dispatch)

    audit = actions.add_parser(
        "audit", help="run the content audit on registered probes (e.g. a person's text)"
    )
    audit.add_argument("--probes", required=True, help="comma-separated probe ids")
    audit.set_defaults(func=_dispatch)

    relabel = actions.add_parser(
        "relabel", help="correct the method, generator and note of a registered probe (text and scores stay)"
    )
    relabel.add_argument("--probe", required=True, help="the probe id")
    relabel.add_argument("--method", required=True, choices=sorted(probe_module.METHODS))
    relabel.add_argument("--generator", required=True)
    relabel.add_argument("--note", required=True)
    relabel.add_argument("--reason", required=True, help="why the labels were wrong; kept in the record")
    relabel.set_defaults(func=_dispatch)

    best = actions.add_parser("best", help="R7: the prompt and model combinations by detector score")
    best.set_defaults(func=_dispatch)

    table = actions.add_parser("table", help="write probe.csv and probe.md")
    table.set_defaults(func=_dispatch)
    return parser


__all__ = [
    "add_probe_parser",
    "run_probe_add",
    "run_probe_auc",
    "run_probe_audit",
    "run_probe_best",
    "run_probe_generate",
    "run_probe_init",
    "run_probe_relabel",
    "run_probe_scan",
    "run_probe_table",
]
