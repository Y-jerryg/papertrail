"""``uv run papertrail scan plan|export|import|api|report --run-id <id> ...`` (SPEC §10, §11; build step 10).

- ``plan``: the units of the requested versions (default ``v0,final``; ``--tier lite`` = only the ``full``
  unit of each version), their words and hashes, and how ``final`` was resolved; writes ``scans/plan.json``.
- ``export``: writes each unit's text to ``runs/<id>/scans/units/<version>__<scope>.txt`` and the to-do list
  ``scans/todo.md`` / ``todo.csv`` (unit, words, text file, the screenshot file name to save under
  ``eval/gptzero/<run_id>/``).
- ``import``: records the values a person read off a manual scan on the website (non-interactive flags, or a
  filled-in ``todo.csv`` with ``--from-csv``); refuses a changed text, probabilities that do not sum to 1,
  a missing screenshot.
- ``api``: scores units through the official API when ``GPTZERO_API_KEY`` is set; without it, says how to
  use the manual route.
- ``report``: the before/after table (full + six sections) with words, source, scan date and detector
  version; unscanned units show "pending", scores of an older text "rescan needed"; saved to
  ``scans/report.md``.

The website is never automated (GPTZero's terms forbid scripts and bots; CLAUDE.md red line 6). Exit codes:
0 done; 1 a failure of the GPTZero API or of the archive (the message says what to do); 2 unusable input
(unknown run, version or unit, invalid values, a changed text, no API key).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from typing import Any, TextIO

DEFAULT_VERSIONS_ARG = "v0,final"


def _streams(out: TextIO | None, err: TextIO | None) -> tuple[TextIO, TextIO]:
    return (sys.stdout if out is None else out), (sys.stderr if err is None else err)


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]], right: Sequence[int] = ()) -> list[str]:
    widths = [max([len(header), *(len(row[i]) for row in rows)]) for i, header in enumerate(headers)]

    def line(cells: Sequence[str]) -> str:
        parts = [
            cell.rjust(widths[i]) if i in right else cell.ljust(widths[i]) for i, cell in enumerate(cells)
        ]
        return "  " + "  ".join(parts).rstrip()

    return [line(headers), line(["-" * width for width in widths]), *(line(row) for row in rows)]


def _open(run_id: str, action: str, err: TextIO) -> Any:
    from papertrail.store import ArchiveError, RunStore

    try:
        return RunStore.open(run_id)
    except ArchiveError as exc:
        print(f"error: scan {action}: {exc}", file=err)
        return None


def _header(store: Any) -> str:
    manifest = store.read_manifest()
    return f"Run {store.run_id} (task {manifest.brief.task_id or '-'})"


def _print_versions(selection: Any, out: TextIO) -> None:
    from papertrail import scans

    print("Versions:", file=out)
    for line in scans.resolution_lines(selection):
        print(f"  {line}", file=out)


def _next_flags(versions: str, tier: str, chain: str | None) -> str:
    flags = f" --versions {versions}"
    if tier != "full":
        flags += f" --tier {tier}"
    if chain:
        flags += f" --chain {chain}"
    return flags


def _rule_line() -> str:
    from papertrail.tools.detector import SCAN_TEXT_RULE

    return (
        f"Scan text: rule {SCAN_TEXT_RULE} - prose only (no headings, title or reference list), citation "
        "markers and Markdown removed; the full unit is the six sections joined."
    )


def _run(action: str, err: TextIO, body: Any) -> int:
    """Run ``body()`` and turn the expected errors into messages and exit codes."""
    from papertrail.scans import ScanInputError
    from papertrail.schemas import ContractViolation
    from papertrail.store import ArchiveError
    from papertrail.tools.detector import DetectorError

    try:
        return int(body())
    except ScanInputError as exc:
        print(f"error: scan {action}: {exc}", file=err)
        return 2
    except DetectorError as exc:
        print(f"error: scan {action}: {exc}", file=err)
        print(
            "Units scored before the failure keep their records; running the same command again skips them.",
            file=err,
        )
        return 1
    except (ContractViolation, ArchiveError) as exc:
        print(f"error: scan {action}: {exc}", file=err)
        return 1


# =========================================================================== plan
def run_scan_plan(
    run_id: str,
    *,
    versions: str = DEFAULT_VERSIONS_ARG,
    tier: str = "full",
    chain: str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out, err = _streams(out, err)
    store = _open(run_id, "plan", err)
    if store is None:
        return 2

    def body() -> int:
        from papertrail import scans

        selection = scans.select_units(store, versions, tier=tier, chain=chain)
        path = scans.write_plan(store, selection)
        per_version = (
            "only the full unit of each version" if selection.tier == "lite" else "7 units per version"
        )
        print(f"{_header(store)}: GPTZero scan plan, tier {selection.tier} ({per_version})", file=out)
        _print_versions(selection, out)
        labels = {unit.unit_id: unit.label for unit in selection.units}
        rows = [
            [
                str(number),
                unit.label,
                str(unit.words),
                unit.text_sha256[:12],
                labels.get(selection.same_text.get(unit.unit_id, ""), ""),
            ]
            for number, unit in enumerate(selection.units, start=1)
        ]
        print("Units:", file=out)
        for line in _table(["#", "Unit", "Words", "Text SHA-256", "Same text as"], rows, right=(0, 2)):
            print(line, file=out)
        repeated = len(selection.units) - len(selection.units_to_scan)
        print(
            f"Total: {len(selection.units)} units, {selection.words_total:,} words. To scan: "
            f"{len(selection.units_to_scan)} units, {selection.words_to_scan:,} words"
            + (
                f" ({repeated} unit(s) have exactly the same text as an earlier unit and share its score)."
                if repeated
                else "."
            ),
            file=out,
        )
        print(_rule_line(), file=out)
        print(f"Plan: {path}", file=out)
        print(
            "Next: uv run papertrail scan export --run-id "
            f"{store.run_id}{_next_flags(versions, tier, chain)}",
            file=out,
        )
        return 0

    return _run("plan", err, body)


# =========================================================================== export
def run_scan_export(
    run_id: str,
    *,
    versions: str = DEFAULT_VERSIONS_ARG,
    tier: str = "full",
    chain: str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out, err = _streams(out, err)
    store = _open(run_id, "export", err)
    if store is None:
        return 2

    def body() -> int:
        from papertrail import scans

        selection = scans.select_units(store, versions, tier=tier, chain=chain)
        scans.write_plan(store, selection)
        result = scans.export_units(store, list(selection.units))
        statuses = {status.unit.unit_id: status for status in scans.unit_statuses(store, selection.units)}
        labels = {unit.unit_id: unit.label for unit in selection.units}
        print(f"{_header(store)}: exported {len(result.files)} unit text(s), tier {selection.tier}", file=out)
        _print_versions(selection, out)
        rows = []
        for number, unit in enumerate(selection.units, start=1):
            status = statuses[unit.unit_id]
            same = selection.same_text.get(unit.unit_id)
            if status.state == "scanned" and status.record is not None:
                state = f"scanned {scans.scan_day(status.record)}"
                if status.via:
                    state += f" (same text as {labels.get(status.via, status.via)})"
            elif same:
                state = f"same text as {labels.get(same, same)}: no separate scan"
            else:
                state = status.state.replace("_", " ")
            rows.append(
                [
                    str(number),
                    unit.label,
                    str(unit.words),
                    scans.project_relative(store.path(unit.text_file)),
                    scans.project_relative(unit.screenshot),
                    state,
                ]
            )
        for line in _table(
            ["#", "Unit", "Words", "Text file", "Screenshot to save as", "Status"], rows, right=(0, 2)
        ):
            print(line, file=out)
        print(
            f"To scan: {len(selection.units_to_scan)} units, {selection.words_to_scan:,} words.",
            file=out,
        )
        print(_rule_line(), file=out)
        print(f"To-do list: {result.todo_md} (and {result.todo_csv.name} to fill in)", file=out)
        print(f"Save the screenshots in: {result.screenshot_folder}", file=out)
        print(
            "Next: scan each unit by hand on the GPTZero website, signed in with your own account (never "
            "with a script or browser automation); save the screenshot under the name above; then record it "
            "with",
            file=out,
        )
        print(
            f"  uv run papertrail scan import --run-id {store.run_id} --unit <unit> --ai <AI %> --human "
            "<human %> --mixed <mixed %> --predicted-class <ai|human|mixed> --scanned-on <YYYY-MM-DD>",
            file=out,
        )
        return 0

    return _run("export", err, body)


# =========================================================================== import
def _print_import(result: Any, out: TextIO, err: TextIO) -> None:
    from papertrail import scans

    record = result.record
    values = record.values
    precision = values.get("precision")
    label = record.unit_id.split("/", 1)[1]
    numbers = ", ".join(
        f"{name} {scans.format_probability(values.get(name), precision)}" for name in ("ai", "human", "mixed")
    )
    if result.unchanged:
        print(f"{label}: the same values were imported before; nothing changed ({result.path})", file=out)
        return
    print(
        f"{label}: {record.source_mode} scan of {scans.scan_day(record)}: {numbers}, predicted class "
        f"{values.get('predicted_class')}; {record.words} words; screenshot {record.screenshot_path}",
        file=out,
    )
    print(f"  saved {result.path}", file=out)
    if result.replaced is not None:
        print(f"  the previous record was moved to {result.replaced}", file=out)
    for warning in result.warnings:
        print(f"warning: {label}: {warning}", file=err)


def run_scan_import(
    run_id: str,
    *,
    unit: str | None = None,
    ai: str | None = None,
    human: str | None = None,
    mixed: str | None = None,
    predicted_class: str | None = None,
    scanned_on: str | None = None,
    screenshot: str | None = None,
    detector_version: str | None = None,
    from_csv: str | None = None,
    replace: bool = False,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out, err = _streams(out, err)
    store = _open(run_id, "import", err)
    if store is None:
        return 2
    single = {"--unit": unit, "--ai": ai, "--human": human, "--mixed": mixed}
    single |= {"--predicted-class": predicted_class, "--scanned-on": scanned_on}
    if from_csv and any(value is not None for value in single.values()):
        print("error: scan import: give either --from-csv or the values of one unit, not both", file=err)
        return 2
    if not from_csv:
        missing = [flag for flag, value in single.items() if value is None or not str(value).strip()]
        if missing:
            print(
                f"error: scan import: missing {', '.join(missing)} (or use --from-csv with a filled-in "
                f"runs/{run_id}/scans/todo.csv); the command never asks interactively",
                file=err,
            )
            return 2

    def body() -> int:
        from papertrail import scans

        print(f"{_header(store)}: importing GPTZero scores", file=out)
        if from_csv:
            results = scans.import_from_csv(store, from_csv, replace=replace)
        else:
            results = [
                scans.import_manual_score(
                    store,
                    str(unit),
                    ai=str(ai),
                    human=str(human),
                    mixed=str(mixed),
                    predicted_class=str(predicted_class),
                    scanned_on=str(scanned_on),
                    screenshot=screenshot,
                    detector_version=detector_version,
                    replace=replace,
                )
            ]
        for result in results:
            _print_import(result, out, err)
        todo_md, _todo_csv = scans.write_todo(store)
        written = sum(not result.unchanged for result in results)
        print(f"Recorded {written} score(s). To-do list updated: {todo_md}", file=out)
        print(f"Next: uv run papertrail scan report --run-id {store.run_id}", file=out)
        return 0

    return _run("import", err, body)


# =========================================================================== api
def run_scan_api(
    run_id: str,
    *,
    units: str | None = None,
    versions: str | None = None,
    tier: str = "full",
    chain: str | None = None,
    replace: bool = False,
    max_words: int | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    client: Any = None,
) -> int:
    """``client`` replaces the real GPTZero client (tests pass one built on ``httpx.MockTransport``)."""
    from papertrail import config

    out, err = _streams(out, err)
    store = _open(run_id, "api", err)
    if store is None:
        return 2
    if units and versions:
        print("error: scan api: give either --units or --versions, not both", file=err)
        return 2
    key = config.gptzero_api_key()
    if client is None and key is None:
        print(
            f"error: scan api: {config.GPTZERO_KEY_VAR} is not set, so there is no API route. Use the manual "
            f"route: `uv run papertrail scan export --run-id {run_id}`, scan each exported text by hand on "
            "the GPTZero website with your own account, save the screenshot, then "
            f"`uv run papertrail scan import --run-id {run_id} ...`",
            file=err,
        )
        return 2

    def body() -> int:
        from papertrail import scans
        from papertrail.tools.detector import GPTZeroClient

        print(f"{_header(store)}: GPTZero API scan", file=out)
        if units:
            selected = scans.units_from_refs(store, units)
        else:
            selection = scans.select_units(store, versions or DEFAULT_VERSIONS_ARG, tier=tier, chain=chain)
            _print_versions(selection, out)
            selected = list(selection.units)
        limit = config.GPTZERO_API_MAX_WORDS if max_words is None else max_words
        send, _skipped = scans.api_work(store, selected, replace=replace)
        print(
            f"Sending {len(send)} request(s), {sum(unit.words for unit in send):,} words (limit {limit:,}); "
            f"{len(selected) - len(send)} unit(s) need no request.",
            file=out,
        )

        def progress(item: Any) -> None:
            if item.result is None:
                print(f"  {item.unit.label}: skipped, {item.skipped}", file=out)
                return
            record = item.result.record
            values = record.values
            print(
                f"  {item.unit.label}: ai {scans.format_probability(values.get('ai'), None)}, human "
                f"{scans.format_probability(values.get('human'), None)}, mixed "
                f"{scans.format_probability(values.get('mixed'), None)}, predicted class "
                f"{values.get('predicted_class')}; model version {record.detector_version}; raw answer "
                f"{record.raw_path}",
                file=out,
            )

        own_client = client is None
        api_client = client if client is not None else GPTZeroClient(str(key))
        try:
            scans.scan_with_api(
                store, selected, api_client, replace=replace, max_words=limit, progress=progress
            )
        finally:
            if own_client:
                api_client.close()
        print(f"Next: uv run papertrail scan report --run-id {store.run_id}", file=out)
        return 0

    return _run("api", err, body)


# =========================================================================== calibration (human paragraphs)
def run_scan_calibration(
    *,
    ids: str | None = None,
    max_words: int | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    client: Any = None,
    refs_dir: Any = None,
    folder: Any = None,
) -> int:
    """GPTZero calibration scan of the study paragraphs of eval/human_refs (PROTOCOL section 5, item 4).
    Returns 0, 2 without a key or with unusable ids, 1 when the API or its answer fails."""
    from papertrail import calibration_scan as calibration
    from papertrail import config
    from papertrail.tools.detector import DetectorError, GPTZeroClient

    out, err = _streams(out, err)
    key = config.gptzero_api_key()
    if client is None and key is None:
        print(
            f"error: scan calibration: {config.GPTZERO_KEY_VAR} is not set. Calibration scans go through the "
            "official API only; by hand, scan the paragraphs on the GPTZero website with your own account "
            "and note the three numbers.",
            file=err,
        )
        return 2
    try:
        items = calibration.select_items(refs_dir, [i.strip() for i in ids.split(",")] if ids else None)
    except calibration.CalibrationError as exc:
        print(f"error: scan calibration: {exc}", file=err)
        return 2
    target = folder or calibration.calibration_dir()
    print(
        f"GPTZero calibration scan of {len(items)} human study paragraph(s) (text rule "
        f"{calibration.TEXT_RULE}); records in {target}",
        file=out,
    )
    own_client = client is None
    api_client = client if client is not None else GPTZeroClient(str(key))
    try:
        calibration.run_calibration(
            api_client,
            items,
            max_words=calibration.DEFAULT_MAX_WORDS if max_words is None else max_words,
            folder=target,
            progress=lambda line: print(line, file=out),
        )
    except calibration.CalibrationError as exc:
        print(f"error: scan calibration: {exc}", file=err)
        return 2
    except DetectorError as exc:
        print(f"error: scan calibration: {exc}", file=err)
        return 1
    finally:
        if own_client:
            api_client.close()
    print(f"Summary: {target / 'summary.md'}", file=out)
    return 0


# =========================================================================== report
def run_scan_report(
    run_id: str,
    *,
    versions: str = DEFAULT_VERSIONS_ARG,
    chain: str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out, err = _streams(out, err)
    store = _open(run_id, "report", err)
    if store is None:
        return 2

    def body() -> int:
        from papertrail import scans

        report = scans.scan_report(store, versions, chain=chain)
        text = scans.render_report_markdown(report)
        path = scans.write_report(store, report)
        print(f"{_header(store)}: GPTZero report", file=out)
        print(text, file=out, end="")
        print(f"Saved: {path}", file=out)
        return 0

    return _run("report", err, body)


# =========================================================================== argparse
def _add_run_id(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--run-id", required=True, help="a run with a frozen v0 (`papertrail draft`)")


def _add_selection(
    parser: argparse.ArgumentParser, *, versions_default: str | None = DEFAULT_VERSIONS_ARG
) -> None:
    parser.add_argument(
        "--versions",
        default=versions_default,
        help="comma-separated versions: v0, a chain version such as O-v2, or final (default: v0,final)",
    )
    parser.add_argument(
        "--tier",
        choices=("full", "lite"),
        default="full",
        help="full: 7 units per version (full text + six sections); lite: only the full text",
    )
    parser.add_argument(
        "--chain",
        default=None,
        help="take 'final' from this revision chain (default: report.json, else the chain of "
        "PAPERTRAIL_STYLE_STRATEGY, else the only chain)",
    )


def _dispatch(args: argparse.Namespace) -> int:
    from papertrail import config

    config.load_env()  # GPTZERO_API_KEY and PAPERTRAIL_STYLE_STRATEGY come from .env
    action = args.scan_action
    if action == "calibration":
        return run_scan_calibration(ids=args.ids, max_words=args.max_words)
    if action == "plan":
        return run_scan_plan(args.run_id, versions=args.versions, tier=args.tier, chain=args.chain)
    if action == "export":
        return run_scan_export(args.run_id, versions=args.versions, tier=args.tier, chain=args.chain)
    if action == "import":
        return run_scan_import(
            args.run_id,
            unit=args.unit,
            ai=args.ai,
            human=args.human,
            mixed=args.mixed,
            predicted_class=args.predicted_class,
            scanned_on=args.scanned_on,
            screenshot=args.screenshot,
            detector_version=args.detector_version,
            from_csv=args.from_csv,
            replace=args.replace,
        )
    if action == "api":
        return run_scan_api(
            args.run_id,
            units=args.units,
            versions=args.versions,
            tier=args.tier,
            chain=args.chain,
            replace=args.replace,
            max_words=args.max_words,
        )
    return run_scan_report(args.run_id, versions=args.versions, chain=args.chain)


def _no_action(parser: argparse.ArgumentParser) -> Any:
    def handler(_: argparse.Namespace) -> int:
        parser.print_help(sys.stderr)
        return 2

    return handler


def add_scan_parser(sub: Any) -> argparse.ArgumentParser:
    """Register ``scan`` and its five actions on the ``papertrail`` sub-command parser."""
    scan = sub.add_parser(
        "scan",
        help="GPTZero scores: plan, export the texts, import manual scans, API scans, before/after report",
        description="GPTZero scan units (full text + six sections per version). The GPTZero website is never "
        "automated: manual scans are done by a person and imported with `scan import`.",
    )
    scan.set_defaults(func=_no_action(scan))
    actions = scan.add_subparsers(dest="scan_action", metavar="<action>")

    plan = actions.add_parser(
        "plan", help="units, words and hashes of the requested versions; scans/plan.json"
    )
    _add_run_id(plan)
    _add_selection(plan)
    plan.set_defaults(func=_dispatch)

    export = actions.add_parser(
        "export",
        help="write each unit's text to runs/<id>/scans/units/ and the to-do list (todo.md, todo.csv)",
    )
    _add_run_id(export)
    _add_selection(export)
    export.set_defaults(func=_dispatch)

    record = actions.add_parser(
        "import",
        help="record the values of a manual scan (flags, or a filled-in todo.csv with --from-csv)",
        description="Record what GPTZero showed for one exported unit. Percentages (98) or decimals "
        "(0.98); the three must sum to 100 %%. The screenshot must be saved as "
        "eval/gptzero/<run_id>/<version>__<scope>.png.",
    )
    _add_run_id(record)
    record.add_argument(
        "--unit", help="v0/full, O-v2/abstract, ... (or the full id <run_id>/<version>/<scope>)"
    )
    record.add_argument("--ai", help="AI probability as shown (98, 98%% or 0.98)")
    record.add_argument("--human", help="human probability as shown")
    record.add_argument("--mixed", help="mixed probability as shown")
    record.add_argument("--predicted-class", help="ai, human or mixed, as GPTZero classified the text")
    record.add_argument("--scanned-on", help="date of the scan, YYYY-MM-DD")
    record.add_argument(
        "--screenshot",
        help="path of the screenshot (default: eval/gptzero/<run_id>/<version>__<scope>.png or .jpg)",
    )
    record.add_argument("--detector-version", help="the model version GPTZero showed, if it showed one")
    record.add_argument(
        "--from-csv", help="import every filled-in row of a to-do CSV, e.g. runs/<id>/scans/todo.csv"
    )
    record.add_argument(
        "--replace",
        action="store_true",
        help="replace an existing score of the same text (the old record is kept under "
        "scores/gptzero/replaced/)",
    )
    record.set_defaults(func=_dispatch)

    api = actions.add_parser(
        "api", help="score units through the official GPTZero API (needs GPTZERO_API_KEY; billed per word)"
    )
    _add_run_id(api)
    api.add_argument("--units", help="comma-separated units, e.g. v0/full,O-v2/full (instead of --versions)")
    _add_selection(api, versions_default=None)
    api.add_argument("--replace", action="store_true", help="score units that already have a score again")
    api.add_argument(
        "--max-words",
        type=int,
        default=None,
        help="refuse to send more words than this in one command (default 5,000)",
    )
    api.set_defaults(func=_dispatch)

    calibration = actions.add_parser(
        "calibration",
        help="score human reference paragraphs (eval/human_refs/study) through the GPTZero API: what the "
        "detector says about human text on the same subject",
    )
    calibration.add_argument("--ids", help="comma-separated paragraph ids, e.g. H101,H102 (default: all)")
    calibration.add_argument(
        "--max-words", type=int, default=None, help="refuse to send more words than this (default 1,500)"
    )
    calibration.set_defaults(func=_dispatch)

    report = actions.add_parser(
        "report", help="before/after table (full + six sections); pending and rescan-needed units are shown"
    )
    _add_run_id(report)
    report.add_argument(
        "--versions", default=DEFAULT_VERSIONS_ARG, help="versions to compare, in order (default: v0,final)"
    )
    report.add_argument("--chain", default=None, help="take 'final' from this revision chain")
    report.set_defaults(func=_dispatch)
    return scan


__all__ = [
    "add_scan_parser",
    "run_scan_api",
    "run_scan_calibration",
    "run_scan_export",
    "run_scan_import",
    "run_scan_plan",
    "run_scan_report",
]
