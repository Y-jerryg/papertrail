"""Evaluation page (build steps 12 and 12B; SPEC §10, §12): conclusions first, then what there is to do.

1. **What an outside detector says**: GPTZero's AI probability of the whole paper, first draft against the
   revised version, with the scan date, how the score was entered and whether its screenshot is there; then
   the six sections before and after as bars, with their word counts. Nothing is coloured as good or bad: a
   score that did not fall is shown as it is. The full table (every text, all three probabilities, source,
   date, detector version) is under Details.
2. **Scan the texts**: how many texts have a score, and the scan wizard. The wizard takes one text at a time:
   copy the text, paste it into GPTZero by hand, type the three numbers, drop the screenshot. It stores the
   screenshot under the text's name in ``eval/gptzero/<run_id>/`` and records the score with
   :func:`papertrail.scans.import_manual_score`: the same validation as ``papertrail scan import`` (the sum of
   the three numbers, the date, the hash of the exported text), no other way of scoring, and nothing here
   contacts gptzero.me. A text identical to another text is not scanned twice; the page says which.
3. **Compared with a plain model (baseline)** and **What readers said**: the results of the evaluation tooling
   (``eval/results/<split>/metrics.json``, ``eval/study/score.json``) when they exist; otherwise what they
   are and that they have not been run.

The AI-style score of the style linter is never shown here and never called an "AI probability".
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import streamlit as st

from papertrail import config, scans
from papertrail.evalkit import report as eval_report
from papertrail.evalkit import study as eval_study
from papertrail.schemas import SECTION_NAMES
from papertrail.store import RunStore, atomic_write_bytes
from papertrail.tools import detector
from papertrail.ui import common, data, live_view, state, strip, wording

BEFORE_KEY = "eval_before"
AFTER_KEY = "eval_after"
UNIT_KEY = "eval_unit"
FLASH_KEY = "_eval_flash"
WIZARD_KEY = "_scan_wizard_open"
SKIPPED_KEY = "_scan_wizard_skipped"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"
READ_ONLY_SCANS = "This example paper is read-only: scans are entered on papers of your own."
BASELINE_NOT_RUN = (
    "Not run yet. The baseline is the same model, given only the brief, in one call: no retrieved papers, "
    "no source check, no revision. Next to it, the numbers of PaperTrail's drafts show what the pipeline "
    "adds. The table appears here once the evaluation has been run (`uv run papertrail eval run`, then "
    "`uv run papertrail eval report`)."
)
READERS_NOT_RUN = (
    "Not run yet. In the reader study, people read single paragraphs (human-written, first draft, "
    "revised) without knowing which is which and say whether a person or a model wrote each one. The "
    "result appears here once the sheets are scored (`uv run papertrail study score`)."
)


class ScreenshotError(ValueError):
    """The uploaded screenshot cannot be saved as the unit's evidence."""


# =========================================================================== versions to compare
def default_after(store: RunStore, catalog: data.VersionCatalog) -> tuple[str | None, str]:
    try:
        resolved = scans.resolve_final(store)
    except scans.ScanError as exc:
        final, how = data.final_version_id(store, catalog)
        return final, f"{how} ('final' for the scan commands: {exc})"
    return resolved.version_id, resolved.resolution


def chosen_versions(store: RunStore, catalog: data.VersionCatalog) -> tuple[str, str, str | None, str]:
    """(before, after, the default "after", how that default was decided). The two pickers are drawn later,
    under Details; their values live in the session state."""
    ids = catalog.ids()
    after_default, how = default_after(store, catalog)
    if st.session_state.get(BEFORE_KEY) not in ids:
        st.session_state[BEFORE_KEY] = "v0" if "v0" in ids else ids[0]
    if st.session_state.get(AFTER_KEY) not in ids:
        st.session_state[AFTER_KEY] = after_default if after_default in ids else ids[-1]
    return str(st.session_state[BEFORE_KEY]), str(st.session_state[AFTER_KEY]), after_default, how


def requested(before: str, after: str) -> list[str]:
    return [before] if before == after else [before, after]


def text_label(catalog: data.VersionCatalog, unit: scans.ScanUnit) -> str:
    """One text in words: "First draft · Introduction"."""
    return wording.unit_label(catalog.short_label(unit.version_id), unit.scope)


# =========================================================================== 1. what the detector says
def scan_day_text(record: Any) -> str:
    day = scans.scan_day(record)
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        return day
    return f"{parsed.day} {parsed:%b %Y}"


def score_note(status: scans.UnitStatus | None, labels: dict[str, str]) -> str:
    """Under a score: when it was scanned, how it was entered and whether its screenshot is there."""
    if status is None:
        return "this version cannot be scanned"
    if status.state == "rescan_needed":
        return "the text changed after its scan: scan it again"
    record = status.record
    if status.state != "scanned" or record is None:
        return "no scan of this text is on record"
    parts = [f"scanned {scan_day_text(record)}", wording.scan_source(record.source_mode)]
    if record.source_mode == "manual":
        shot = record.screenshot_path
        present = bool(shot) and (config.project_root() / str(shot)).is_file()
        parts.append("screenshot ✓" if present else "screenshot file missing")
    if status.via:
        parts.append(f"same text as {labels.get(status.via, 'another text')}")
    return " · ".join(parts)


def ai_value(status: scans.UnitStatus | None) -> float | None:
    if status is None or status.state != "scanned" or status.record is None:
        return None
    value = status.record.values.get("ai")
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def headline(report: scans.ScanReport, catalog: data.VersionCatalog, before: str, after: str) -> None:
    """GPTZero's AI probability of the whole paper, before and after, in plain figures (no colour says
    whether a change is good)."""
    labels = {s.unit.unit_id: text_label(catalog, s.unit) for s in report.statuses}
    st.markdown(f"**{wording.MAIN_RESULT}**")
    versions = requested(before, after)
    columns = st.columns(len(versions) + 1)
    values: list[float | None] = []
    for column, version_id, role in zip(columns, versions, ("First", "Then"), strict=False):
        status = report.status(version_id, wording.FULL_SCOPE)
        value = ai_value(status)
        values.append(value)
        name = catalog.short_label(version_id)
        shown = f"{wording.percent(value)} AI" if value is not None else "not scanned yet"
        with column:
            st.metric(f"{'Before' if role == 'First' else 'After'}: {name}", shown)
            st.caption(score_note(status, labels))
    with columns[-1]:
        if len(versions) == 1:
            st.caption("Only one version is chosen, so there is no before and after.")
        elif None not in values:
            change = 100 * (values[1] - values[0])  # type: ignore[operator]
            words = "no change" if abs(change) < 0.5 else f"{change:+.0f} percentage points"
            st.metric("Change", words)
        else:
            st.caption("The change appears once both versions of the whole paper are scanned.")


def section_chart(report: scans.ScanReport, catalog: data.VersionCatalog, before: str, after: str) -> None:
    """The six sections before and after as bars (AI probability in percent), with their word counts."""
    versions = requested(before, after)
    rows: dict[str, list[Any]] = {"Section": []}
    names = {
        version_id: f"{'Before' if index == 0 else 'After'}: {catalog.short_label(version_id)}"
        for index, version_id in enumerate(versions)
    }
    for name in names.values():
        rows[name] = []
    missing: list[str] = []
    for scope in SECTION_NAMES:
        statuses = [report.status(version_id, scope) for version_id in versions]
        words = " → ".join(str(s.unit.words) if s is not None else "?" for s in statuses)
        rows["Section"].append(f"{wording.scope_label(scope)} ({words} words)")
        for version_id, status in zip(versions, statuses, strict=True):
            value = ai_value(status)
            rows[names[version_id]].append(round(100 * value, 1) if value is not None else None)
            if value is None and status is not None:
                missing.append(text_label(catalog, status.unit))
    scanned = sum(1 for name in names.values() for value in rows[name] if value is not None)
    st.markdown("**Section by section** (GPTZero's AI probability, in percent)")
    if not scanned:
        st.info("No section has a score yet. The bars appear here as the texts are scanned below.")
    else:
        st.bar_chart(
            rows,
            x="Section",
            y=list(names.values()),
            stack=False,
            sort=False,
            y_label="AI probability (%)",
            height=300,
        )
        if missing:
            st.caption(f"Not scanned yet, so without a bar: {', '.join(missing)}.")
    st.caption(wording.DETECTOR_CAUTION)


def details(
    store: RunStore,
    report: scans.ScanReport,
    catalog: data.VersionCatalog,
    after_default: str | None,
    how: str,
) -> None:
    """Under Details: the two version pickers and the full table as the scan commands print it."""
    with st.expander(f"{wording.DETAILS}: every score in a table, and other versions to compare"):
        ids = catalog.ids()
        left, right = st.columns(2)
        left.selectbox("Before", ids, key=BEFORE_KEY, format_func=catalog.label)
        right.selectbox("After", ids, key=AFTER_KEY, format_func=catalog.label)
        st.caption(
            f"The page starts with the first draft and the paper's final version (`{after_default}`: "
            f"{common.md_escape(how)})."
        )
        rows = scans.report_rows(report)
        st.dataframe(
            [dict(zip(scans.REPORT_HEADERS, row, strict=True)) for row in rows],
            hide_index=True,
            width="stretch",
        )
        st.markdown(scans.primary_metric(report))
        counts = report.counts()
        st.caption(
            f"{len(report.statuses)} texts: {counts['scanned']} scanned, {counts['pending']} pending, "
            f"{counts['rescan_needed']} to scan again. AI / Human / Mixed are GPTZero's class "
            f"probabilities for the exact text (rule {detector.SCAN_TEXT_RULE}: prose only, no headings "
            "or citation markers). Version and scope are shown as the archive names them."
        )


# =========================================================================== 2. scan the texts
def export_state(index: scans.ExportIndex | None, unit: scans.ScanUnit) -> str:
    entry = index.units.get(unit.unit_id) if index is not None else None
    if entry is None:
        return "not exported"
    return "exported" if entry.text_sha256 == unit.text_sha256 else "text changed, export again"


def _uploaded_bytes(upload: Any) -> bytes | None:
    return upload.getvalue() if upload is not None else None


def save_screenshot(run_id: str, version_id: str, scope: str, content: bytes) -> Path:
    """Save an uploaded screenshot where the import looks for it (``eval/gptzero/<run_id>/<unit>.png|.jpg``).
    An existing, different screenshot of the unit is never overwritten: it is the evidence of an earlier
    scan."""
    if content.startswith(PNG_SIGNATURE):
        suffix = ".png"
    elif content.startswith(JPEG_SIGNATURE):
        suffix = ".jpg"
    else:
        raise ScreenshotError("the uploaded file is not a PNG or JPEG image")
    existing = [
        path
        for path in (scans.screenshot_path(run_id, version_id, scope, s) for s in scans.SCREENSHOT_SUFFIXES)
        if path.is_file()
    ]
    for path in existing:
        if path.read_bytes() == content:
            return path
    if existing:
        names = ", ".join(scans.project_relative(path) for path in existing)
        raise ScreenshotError(
            f"another screenshot of this unit is already saved ({names}); it is the evidence of an "
            "earlier scan and is not overwritten. Move it to a safe place first if this is a new scan, "
            "then import again"
        )
    target = scans.screenshot_path(run_id, version_id, scope, suffix)
    atomic_write_bytes(target, content)
    return target


def import_one(
    store: RunStore,
    unit_label: str,
    *,
    ai: str,
    human: str,
    mixed: str,
    klass: str,
    day: Any,
    upload: Any,
    detector_version: str | None = None,
    replace: bool = False,
) -> tuple[scans.ImportResult, Path | None]:
    """One manual scan, for the wizard and for the form under Details alike: check the numbers and the class,
    store the uploaded screenshot under the text's name, then record the score with the shared import
    (:func:`papertrail.scans.import_manual_score`, which checks everything else). Raises ``ScanInputError``,
    ``ScoreInputError`` or :class:`ScreenshotError`; nothing is recorded then."""
    version_id, scope = scans.parse_unit_ref(store.run_id, unit_label)
    detector.parse_entered_probabilities(ai, human, mixed)
    detector.parse_predicted_class(klass)
    content = _uploaded_bytes(upload)
    saved = save_screenshot(store.run_id, version_id, scope, content) if content is not None else None
    result = scans.import_manual_score(
        store,
        unit_label,
        ai=ai,
        human=human,
        mixed=mixed,
        predicted_class=klass,
        scanned_on=day.isoformat() if isinstance(day, date) else str(day),
        detector_version=detector_version or None,
        replace=replace,
    )
    return result, saved


def open_wizard() -> None:
    st.session_state[WIZARD_KEY] = True
    st.session_state[SKIPPED_KEY] = []


def close_wizard() -> None:
    st.session_state[WIZARD_KEY] = False


def skip_text(unit_id: str) -> None:
    st.session_state[SKIPPED_KEY] = [*st.session_state.get(SKIPPED_KEY, []), unit_id]


def same_text_note(selection: scans.Selection, catalog: data.VersionCatalog) -> None:
    """Texts that repeat another text exactly are not scanned twice: say which, and whose score they take."""
    by_id = {unit.unit_id: unit for unit in selection.units}
    pairs = [
        f"{text_label(catalog, by_id[unit_id])} = {text_label(catalog, by_id[first])}"
        for unit_id, first in selection.same_text.items()
        if unit_id in by_id and first in by_id
    ]
    if pairs:
        st.caption(
            f"{wording.plural(len(pairs), 'text')} skipped because the text is exactly the same as another "
            f"one (the revision did not change it); it takes that text's score: {'; '.join(pairs)}."
        )


def prepare_texts(ref: data.RunRef, store: RunStore, pending: list[scans.UnitStatus]) -> None:
    """Write the texts that still need a scan to the paper's folder and note their hashes (what ``papertrail
    scan export`` does): a score is only accepted for a text that was exported unchanged."""
    index = scans.read_export_index(store)
    stale = [status.unit for status in pending if export_state(index, status.unit) != "exported"]
    if stale:
        scans.export_units(store, stale)
        state.invalidate(ref)


def wizard(
    ref: data.RunRef,
    store: RunStore,
    catalog: data.VersionCatalog,
    selection: scans.Selection,
    statuses: list[scans.UnitStatus],
) -> None:
    """One text at a time: its place in the list, the text to copy, the three numbers, the screenshot."""
    pending = [status for status in statuses if status.state != "scanned"]
    skipped = set(st.session_state.get(SKIPPED_KEY, []))
    waiting = [status for status in pending if status.unit.unit_id not in skipped]
    if not pending:
        st.success("Every text has a score of its current text. Nothing is left to scan.")
        st.button("Close the scan wizard", key="wizard_close", on_click=close_wizard)
        return
    if not waiting:
        st.info(
            f"You skipped {wording.plural(len(pending), 'text')}; they still need a scan. Start again to "
            "go through them."
        )
        st.button("Go through the skipped texts", key="wizard_restart", on_click=open_wizard, type="primary")
        return
    with common.guarded("Preparing the texts", "Check that the paper's folder can be written, then retry."):
        prepare_texts(ref, store, pending)
    current = waiting[0]
    unit = current.unit
    order = [status.unit.unit_id for status in statuses]
    position = order.index(unit.unit_id) + 1
    with st.container(border=True):
        st.markdown(
            f"**Text {position} of {len(order)}** · {text_label(catalog, unit)} · {unit.words:,} words"
        )
        if current.state == "rescan_needed":
            st.caption("This text changed after its last scan, so that score no longer counts.")
        st.caption(wording.SCAN_STEPS)
        st.code(unit.text, language=None, wrap_lines=True, height=220)
        st.caption("Copy text: use the copy button at the top right of the box above.")
        stem = unit.stem
        with st.form(f"scan_wizard_{stem}", clear_on_submit=False, border=False):
            ai_col, mixed_col, human_col, class_col = st.columns([1, 1, 1, 2])
            ai = ai_col.text_input("AI %", placeholder="e.g. 98", key=f"wiz_ai_{stem}")
            mixed = mixed_col.text_input("Mixed %", placeholder="e.g. 1", key=f"wiz_mixed_{stem}")
            human = human_col.text_input("Human %", placeholder="e.g. 1", key=f"wiz_human_{stem}")
            klass = class_col.radio(
                "GPTZero's verdict",
                list(detector.CLASSES),
                index=None,
                key=f"wiz_class_{stem}",
                horizontal=True,
                format_func=wording.detector_class,
                help="What GPTZero calls the text, as written on its result page.",
            )
            shot_col, day_col = st.columns([3, 1])
            upload = shot_col.file_uploader(
                "Screenshot of the result (PNG or JPEG): drag and drop it here",
                type=["png", "jpg", "jpeg"],
                key=f"wiz_shot_{stem}",
            )
            day = day_col.date_input(
                "Scan date", value=date.today(), max_value=date.today(), key=f"wiz_day_{stem}"
            )
            save_col, skip_col = st.columns([1, 3])
            saved = save_col.form_submit_button(
                wording.SCAN_SAVE_NEXT, type="primary", key=f"wiz_save_{stem}"
            )
            skipped_now = skip_col.form_submit_button(wording.SCAN_SKIP, key=f"wiz_skip_{stem}")
    if skipped_now:
        skip_text(unit.unit_id)
        st.rerun()
    if not saved:
        return
    label = text_label(catalog, unit)
    if klass is None:
        common.failure(
            f"Saving the scan of “{label}”",
            "GPTZero's verdict is not chosen",
            "Choose AI, Mixed or Human as GPTZero's result page says, then save again; nothing was saved.",
        )
        return
    if upload is None:
        common.failure(
            f"Saving the scan of “{label}”",
            "there is no screenshot",
            "Drop the screenshot of GPTZero's result into the box, then save again; nothing was saved. "
            "Every score needs its screenshot as evidence.",
        )
        return
    try:
        result, shot = import_one(
            store, unit.label, ai=ai, human=human, mixed=mixed, klass=str(klass), day=day, upload=upload
        )
    except (scans.ScanInputError, detector.ScoreInputError, ScreenshotError) as exc:
        state.invalidate(ref)
        common.failure(
            f"Saving the scan of “{label}”",
            wording.form_error(str(exc)),
            "Correct the numbers, the date or the screenshot and save again; no score was saved.",
        )
        return
    state.invalidate(ref)
    value = wording.percent(result.record.values.get("ai"))
    where = scans.project_relative(shot) if shot is not None else result.record.screenshot_path
    message = f"Saved the scan of “{label}”: {value} AI. Screenshot stored as {where}."
    if result.unchanged:
        message = f"“{label}”: the same values were saved before; nothing changed."
    st.session_state[FLASH_KEY] = (message, list(result.warnings))
    st.rerun()  # the next text, and the figures above with the new score


def scan_section(
    ref: data.RunRef, store: RunStore, catalog: data.VersionCatalog, before: str, after: str
) -> list[scans.UnitStatus]:
    """How many texts have a score, the button that opens the wizard, and the wizard."""
    selection = scans.select_units(store, requested(before, after))
    statuses = scans.unit_statuses(store, selection.units_to_scan)
    done = sum(1 for status in statuses if status.state == "scanned")
    left, middle, right = st.columns([3, 2, 2], vertical_alignment="center")
    left.markdown(f"#### {wording.SCAN_HEADING}")
    middle.markdown(f"**{done} of {len(statuses)} done**")
    opened = bool(st.session_state.get(WIZARD_KEY))
    if ref.read_only:
        st.info(READ_ONLY_SCANS)
    elif done == len(statuses) and not opened:
        st.success("Every text of these two versions has a score of its current text.")
    elif not opened:
        right.button(
            wording.SCAN_CONTINUE if done else wording.SCAN_START,
            key="wizard_open",
            on_click=open_wizard,
            type="primary",
            width="stretch",
        )
        st.caption(
            f"{wording.TEXTS_TO_SCAN}: {len(statuses) - done}. The wizard shows one text at a time: you "
            "paste it into GPTZero in your own browser, then type its three numbers here and add the "
            "screenshot. Nothing is sent to GPTZero by this app."
        )
    same_text_note(selection, catalog)
    if opened and not ref.read_only:
        wizard(ref, store, catalog, selection, statuses)
    return statuses


def advanced_form(
    ref: data.RunRef, store: RunStore, catalog: data.VersionCatalog, statuses: list[scans.UnitStatus]
) -> None:
    """Under Details: enter or replace the scan of any exported text (what the wizard does not cover: a
    correction of a score that is already there, and the detector's version)."""
    if ref.read_only:
        return
    index = scans.read_export_index(store)
    exported = [s.unit for s in statuses if export_state(index, s.unit) == "exported"]
    with st.expander(f"{wording.DETAILS}: enter or replace the scan of any text"):
        if not exported:
            st.info(
                "No text is prepared for scanning yet. Press the scan button above: it prepares the texts."
            )
            return
        labels = [unit.label for unit in exported]
        names = {unit.label: text_label(catalog, unit) for unit in exported}
        pending_labels = [s.unit.label for s in statuses if s.state != "scanned" and s.unit.label in labels]
        if st.session_state.get(UNIT_KEY) not in labels:
            st.session_state[UNIT_KEY] = pending_labels[0] if pending_labels else labels[0]
        with st.form("gptzero_import", clear_on_submit=False):
            unit_label = st.selectbox(
                "Text", labels, key=UNIT_KEY, format_func=lambda label: names.get(label, label)
            )
            ai_col, human_col, mixed_col = st.columns(3)
            ai = ai_col.text_input("AI", placeholder="e.g. 98 or 98%", key="eval_ai")
            human = human_col.text_input("Human", placeholder="e.g. 1", key="eval_human")
            mixed = mixed_col.text_input("Mixed", placeholder="e.g. 1", key="eval_mixed")
            klass_col, day_col, version_col = st.columns(3)
            klass = klass_col.selectbox(
                "GPTZero's verdict",
                list(detector.CLASSES),
                key="eval_class",
                format_func=wording.detector_class,
            )
            day = day_col.date_input("Scan date", value=date.today(), max_value=date.today(), key="eval_day")
            detector_version = version_col.text_input("Detector version (optional)", key="eval_detector")
            upload = st.file_uploader(
                "Screenshot of the scan (PNG or JPEG)", type=["png", "jpg", "jpeg"], key="eval_screenshot"
            )
            replace = st.checkbox(
                "Replace the score this text already has (the old record is kept, not deleted)",
                key="eval_replace",
            )
            submitted = st.form_submit_button("Save this scan", type="primary", key="eval_submit")
    if not submitted:
        return
    name = names.get(str(unit_label), str(unit_label))
    try:
        result, saved = import_one(
            store,
            str(unit_label),
            ai=ai,
            human=human,
            mixed=mixed,
            klass=str(klass),
            day=day,
            upload=upload,
            detector_version=detector_version,
            replace=bool(replace),
        )
    except (scans.ScanInputError, detector.ScoreInputError, ScreenshotError) as exc:
        state.invalidate(ref)
        common.failure(
            f"Saving the scan of “{name}”",
            wording.form_error(str(exc)),
            "Correct the numbers, the date or the screenshot and save again; no score was saved.",
        )
        return
    state.invalidate(ref)
    if result.unchanged:
        message = f"“{name}”: the same values were saved before; nothing changed."
    else:
        where = scans.project_relative(saved) if saved is not None else result.record.screenshot_path
        value = wording.percent(result.record.values.get("ai"))
        message = f"Saved the scan of “{name}”: {value} AI. Screenshot stored as {where}."
        if result.replaced:
            message += f" The previous record was moved to {scans.project_relative(result.replaced)}."
    # Rerun so that the figures above show the new score; the message is shown after the rerun.
    st.session_state[FLASH_KEY] = (message, list(result.warnings))
    st.rerun()


def show_flash() -> None:
    flash = st.session_state.pop(FLASH_KEY, None)
    if flash:
        message, warnings = flash
        st.success(message, icon=":material/check:")
        for warning in warnings:
            st.warning(warning)


# =========================================================================== 3. baseline and readers
def read_metrics(split: str) -> dict[str, Any] | None:
    """``eval/results/<split>/metrics.json`` as the evaluation report wrote it, or None when it is not
    there."""
    path = config.eval_results_dir(split) / eval_report.METRICS_JSON
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) and isinstance(payload.get("rows"), list) else None


def metrics_rows(payload: dict[str, Any], run_id: str | None) -> tuple[list[dict[str, Any]], str | None]:
    """The evaluation's rows as a table (one row per task and draft), and the task of this paper when it is
    one of the evaluated ones. Every figure is the one in ``metrics.json``; an empty cell is a number that
    does not exist."""
    mine = next(
        (str(r.get("task_id")) for r in payload["rows"] if run_id and r.get("run_id") == run_id), None
    )
    table = []
    for row in payload["rows"]:
        gptzero = row.get("gptzero") if isinstance(row.get("gptzero"), dict) else {}
        full = gptzero.get(wording.FULL_SCOPE) if isinstance(gptzero, dict) else None
        ai = full.get("ai") if isinstance(full, dict) else None
        density = row.get("density")
        table.append(
            {
                "Task": str(row.get("task_id")) + (" (this paper)" if row.get("task_id") == mine else ""),
                "Draft": wording.arm_name(str(row.get("arm"))),
                "Finished": "yes" if row.get("status") == "done" else str(row.get("reason") or "no"),
                "Words": row.get("words_total"),
                wording.STYLE_SCORE_NAME: round(density, 2) if isinstance(density, int | float) else None,
                "GPTZero: whole paper AI": wording.percent(ai) if isinstance(ai, int | float) else "",
            }
        )
    return table, mine


def baseline_section(ref: data.RunRef) -> None:
    st.markdown(f"#### {wording.BASELINE_HEADING}")
    found = False
    for split in config.EVAL_SPLITS:
        payload = None
        with common.guarded("Reading the evaluation results", "Run `uv run papertrail eval report` again."):
            payload = read_metrics(split)
        if payload is None:
            continue
        found = True
        table, mine = metrics_rows(payload, ref.run_id)
        st.markdown(
            f"**{wording.split_name(split)}**: {wording.plural(len(payload.get('tasks', [])), 'task')}"
        )
        if mine:
            st.caption(f"This paper is the draft of task {mine}.")
        st.dataframe(table, hide_index=True, width="stretch")
        st.caption(
            "The plain model is the same model given only the brief, in one call. An empty cell is a number "
            "that does not exist yet (for example a text that was not scanned); nothing is filled in."
        )
    if not found:
        st.info(BASELINE_NOT_RUN, icon=":material/hourglass_empty:")


def readers_section() -> None:
    st.markdown(f"#### {wording.READERS_HEADING}")
    score = None
    with common.guarded("Reading the reader study", "Run `uv run papertrail study score` again."):
        score = eval_study.read_score()
    if not isinstance(score, dict) or "pooled" not in score:
        st.info(READERS_NOT_RUN, icon=":material/hourglass_empty:")
        return
    pooled = score["pooled"]
    judged = pooled.get("judged_human", {})
    st.markdown(
        f"{wording.plural(int(score.get('readers_scored', 0)), 'reader')} judged "
        f"{wording.plural(int(pooled.get('judgements', 0)), 'paragraph')}"
        + (" in a trial run, not the real study." if score.get("trial") else ".")
    )
    names = (("human", "Written by people"), ("A0", "First draft"), ("A1", "Revised"))
    st.dataframe(
        [
            {
                "Paragraphs": title,
                "Judged as written by a person": str((judged.get(key) or {}).get("text", "")),
            }
            for key, title in names
        ],
        hide_index=True,
        width="stretch",
    )
    difference = pooled.get("a1_minus_a0")
    if isinstance(difference, int | float):
        st.markdown(
            f"Revised against first draft: {100 * difference:+.1f} percentage points judged as written by a "
            "person (a description, not a significance claim)."
        )
    if not score.get("meets_minimum_readers", True):
        st.caption(f"Fewer readers than the protocol asks for ({config.STUDY_READERS}).")
    if score.get("limits"):
        st.caption(f"Limits: {score['limits']}.")


# =========================================================================== a person's edit
PERSON_EDIT_TAB = "First draft, revision and a person's edit"
#: One colour per moment, light to dark: first draft, automatic revision, the person's edit.
PERSON_EDIT_COLORS = ("#C9D1DE", "#7D93BD", "#1F3566")
SCAN_TOOLS_TAB = "Scan a text yourself"


def share_text(value: float) -> str:
    """A 0-1 probability as a percentage that keeps a small value visible: 1 -> "100%", 0.886 -> "88.6%",
    0.000272 -> "0.03%"."""
    percent = 100 * value
    if percent == round(percent):
        return f"{percent:.0f}%"
    return f"{percent:.2f}%" if percent < 0.1 else f"{percent:.1f}%"


def person_edit_section(edit: data.PersonEdit) -> None:
    """What GPTZero said about the paper at three moments: as first written, after the automatic revision,
    and after a person rewrote part of it. Figures only; no colour says whether a change is good."""
    st.markdown(
        f"A team member rewrote **{edit.sentences_changed} of the {edit.sentences_total} sentences** in a "
        "copy of the final draft, in their own words, starting from the places the style checker points to "
        "(*Edit it yourself* lists them). GPTZero scored the whole paper at each moment."
    )
    previous: float | None = None
    for column, (key, title) in zip(st.columns(3), data.PERSON_EDIT_STAGES, strict=True):
        score = edit.whole[key]
        change = None if previous is None else 100 * (score.ai - previous)
        delta = None if change is None or abs(change) < 0.05 else f"{change:+.1f} points"
        with column:
            st.metric(title, f"{share_text(score.ai)} AI", delta=delta, delta_color="off")
            words = f"{score.words:,} words · " if score.words is not None else ""
            st.caption(f"{words}mixed {share_text(score.mixed)} · human {share_text(score.human)}")
        previous = score.ai
    # Numbered names keep the three bars of a section in the order of the three moments.
    titles = [f"{number}. {title}" for number, (_, title) in enumerate(data.PERSON_EDIT_STAGES, start=1)]
    rows: dict[str, list[Any]] = {"Section": []}
    for title in titles:
        rows[title] = []
    table: list[dict[str, str]] = []
    last = data.PERSON_EDIT_STAGES[-1][0]
    for section, scores in edit.sections.items():
        name = wording.section_title(section)
        rows["Section"].append(name)
        line = {"Section": name}
        for name_of_bar, (key, title) in zip(titles, data.PERSON_EDIT_STAGES, strict=True):
            rows[name_of_bar].append(round(100 * scores[key].ai, 2))
            line[f"{title}: AI"] = share_text(scores[key].ai)
        line["After the edit: mixed"] = share_text(scores[last].mixed)
        line["After the edit: GPTZero's label"] = scores[last].label
        table.append(line)
    st.markdown("**Section by section** (GPTZero's AI probability, in percent)")
    st.bar_chart(
        rows,
        x="Section",
        y=titles,
        color=list(PERSON_EDIT_COLORS),
        stack=False,
        sort=False,
        y_label="AI probability (%)",
        height=300,
    )
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption(
        "GPTZero gives a text three probabilities: AI, mixed and human; its label is the largest of them. "
        + wording.DETECTOR_CAUTION
    )
    if edit.text:
        with st.expander("Read the paper as the person edited it"):
            st.markdown(edit.text)


# =========================================================================== the page
def render() -> None:
    """The page (``ui/pages/evaluation.py`` calls this)."""
    st.title(wording.PAGE_EVALUATION)
    st.caption(
        "Does the revised paper read less like machine writing to an outside detector, to a plain model's "
        "draft and to readers? Results first, then what is left to do."
    )
    ref = state.current_ref()
    live_view.notice(ref)
    if ref is None:
        common.no_run_selected("what an outside detector, a plain model and readers say about a paper")
        return
    strip.header(ref, page="evaluation")
    catalog: data.VersionCatalog | None = None
    with common.guarded("Reading the paper's versions", "Check versions/ and chains/ of the paper's folder."):
        catalog = state.catalog(ref)
    if catalog is None:
        return
    if not catalog.versions:
        st.info(
            "This paper has no draft yet, so there is nothing to scan. The first draft appears once it is "
            f"written and checked; the {wording.PAGE_START} page shows how far the paper is."
        )
        common.start_link("See how far the paper is")
        return
    store = ref.store()
    st.markdown(f"#### {wording.DETECTOR_HEADING}")
    edit = data.person_edit(ref.root)
    if edit is None:
        detector_tools(ref, store, catalog)
    else:  # the recorded result first; the tools to scan other texts stay one click away
        results, tools = st.tabs([PERSON_EDIT_TAB, SCAN_TOOLS_TAB])
        with (
            results,
            common.guarded("Showing the person's edit", "Check person_edit/ of the paper's folder."),
        ):
            person_edit_section(edit)
        with tools:
            detector_tools(ref, store, catalog)
    baseline_section(ref)
    readers_section()


def detector_tools(ref: data.RunRef, store: RunStore, catalog: data.VersionCatalog) -> None:
    """GPTZero's scores of two versions of the paper, and everything needed to scan and record them."""
    before, after, after_default, how = chosen_versions(store, catalog)
    show_flash()
    report: scans.ScanReport | None = None
    with common.guarded("Reading the detector scores", "Check scores/gptzero/ and scans/ of the paper."):
        report = scans.scan_report(store, requested(before, after))
    if report is not None:
        with common.guarded("Showing the detector scores", "Reload the page."):
            headline(report, catalog, before, after)
            section_chart(report, catalog, before, after)
        details(store, report, catalog, after_default, how)
    statuses: list[scans.UnitStatus] = []
    with common.guarded("Listing the texts to scan", "Check scans/exported.json of the paper's folder."):
        statuses = scan_section(ref, store, catalog, before, after)
    with common.guarded("Preparing the scan form", "Reload the page."):
        advanced_form(ref, store, catalog, list(report.statuses) if report is not None else statuses)


__all__ = ["ScreenshotError", "import_one", "render", "save_screenshot"]
