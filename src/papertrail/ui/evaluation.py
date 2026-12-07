"""Evaluation page (build step 12; SPEC §10, §12): the GPTZero before/after table of two versions (full text
and the six sections, with words, source mode, scan date and detector version; "pending" and "rescan
needed" where a score is missing or belongs to an older text), the units still to scan with the text to copy,
and the form that imports one manual scan (:func:`papertrail.scans.import_manual_score`, screenshot saved
under the unit's name). The style linter's density is never shown here and never called an "AI
probability"."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import streamlit as st

from papertrail import scans
from papertrail.store import RunStore, atomic_write_bytes
from papertrail.tools import detector
from papertrail.ui import common, data, live_view, state, strip, wording

BEFORE_KEY = "eval_before"
AFTER_KEY = "eval_after"
UNIT_KEY = "eval_unit"
FLASH_KEY = "_eval_flash"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"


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


def pick_versions(store: RunStore, catalog: data.VersionCatalog) -> tuple[str, str]:
    ids = catalog.ids()
    after_default, how = default_after(store, catalog)
    if st.session_state.get(BEFORE_KEY) not in ids:
        st.session_state[BEFORE_KEY] = "v0" if "v0" in ids else ids[0]
    if st.session_state.get(AFTER_KEY) not in ids:
        st.session_state[AFTER_KEY] = after_default if after_default in ids else ids[-1]
    left, right = st.columns(2)
    before = left.selectbox("Before", ids, key=BEFORE_KEY)
    after = right.selectbox("After", ids, key=AFTER_KEY)
    st.caption(f"Default 'after' version: {after_default} ({how}).")
    return str(before), str(after)


# =========================================================================== the table
def score_table(store: RunStore, before: str, after: str) -> list[scans.UnitStatus]:
    requested = [before] if before == after else [before, after]
    report = scans.scan_report(store, requested)
    rows = scans.report_rows(report)
    st.dataframe(
        [dict(zip(scans.REPORT_HEADERS, row, strict=True)) for row in rows],
        hide_index=True,
        width="stretch",
    )
    st.markdown(f"**{scans.primary_metric(report)}**")
    counts = report.counts()
    st.caption(
        f"{len(report.statuses)} units: {counts['scanned']} scanned, {counts['pending']} pending, "
        f"{counts['rescan_needed']} rescan needed. AI / Human / Mixed are GPTZero's class probabilities "
        f"for the exact text of each unit (rule {detector.SCAN_TEXT_RULE}: prose only, no headings or "
        "citation markers). Short sections give unstable scores: read the word count next to each score."
    )
    return list(report.statuses)


# =========================================================================== units to scan
def export_state(index: scans.ExportIndex | None, unit: scans.ScanUnit) -> str:
    entry = index.units.get(unit.unit_id) if index is not None else None
    if entry is None:
        return "not exported"
    return "exported" if entry.text_sha256 == unit.text_sha256 else "text changed, export again"


def pending_section(ref: data.RunRef, store: RunStore, before: str, after: str) -> None:
    requested = [before] if before == after else [before, after]
    pending = scans.pending_units(store, requested)
    st.markdown("#### Units to scan")
    if not pending:
        st.success("Every unit of these versions has a GPTZero score of its current text.")
        return
    index = scans.read_export_index(store)
    to_export = [status.unit for status in pending if export_state(index, status.unit) != "exported"]
    st.caption(
        f"{len(pending)} unit(s) still need a scan ({sum(s.unit.words for s in pending)} words). Copy a "
        "text with the button at the top right of its box, paste it into gptzero.me by hand, then enter "
        "the three probabilities below with a screenshot. Units with the same text as another unit are "
        "listed once."
    )
    if to_export:
        if ref.read_only:
            st.info("This example run is read-only, so its units cannot be exported here.")
        elif st.button(f"Export the text of {len(to_export)} unit(s) for scanning", key="export_units"):
            with common.guarded("Exporting the units", "Check the run folder is writable, then try again."):
                result = scans.export_units(store, to_export)
                state.invalidate(ref)
                folder = scans.project_relative(result.screenshot_folder)
                st.success(
                    f"Exported {len(result.units)} unit(s) to scans/units/ and updated scans/todo.md. "
                    f"Save each screenshot in {folder}/ or upload it below."
                )
                index = scans.read_export_index(store)
    for status in pending:
        unit = status.unit
        label = (
            f"{unit.label}: {unit.words} words, {status.state.replace('_', ' ')}, {export_state(index, unit)}"
        )
        with st.expander(label):
            st.code(unit.text, language=None, wrap_lines=True)
            st.caption(f"Screenshot name: {scans.project_relative(unit.screenshot)}")


# =========================================================================== import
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


def import_form(ref: data.RunRef, store: RunStore, statuses: list[scans.UnitStatus]) -> None:
    st.markdown("#### Enter a manual scan")
    if ref.read_only:
        st.info("This example run is read-only: scores are entered on runs in runs/.")
        return
    index = scans.read_export_index(store)
    exported = [s.unit for s in statuses if export_state(index, s.unit) == "exported"]
    if not exported:
        st.info("Export the units first (button above); a score can only be entered for an exported text.")
        return
    labels = [unit.label for unit in exported]
    pending_labels = [s.unit.label for s in statuses if s.state != "scanned" and s.unit.label in labels]
    if st.session_state.get(UNIT_KEY) not in labels:
        st.session_state[UNIT_KEY] = pending_labels[0] if pending_labels else labels[0]
    with st.form("gptzero_import", clear_on_submit=False):
        unit_label = st.selectbox("Unit", labels, key=UNIT_KEY)
        ai_col, human_col, mixed_col = st.columns(3)
        ai = ai_col.text_input("AI", placeholder="e.g. 98 or 98%", key="eval_ai")
        human = human_col.text_input("Human", placeholder="e.g. 1", key="eval_human")
        mixed = mixed_col.text_input("Mixed", placeholder="e.g. 1", key="eval_mixed")
        klass_col, day_col, version_col = st.columns(3)
        klass = klass_col.selectbox("Predicted class", list(detector.CLASSES), key="eval_class")
        day = day_col.date_input("Scan date", value=date.today(), max_value=date.today(), key="eval_day")
        detector_version = version_col.text_input("Detector version (optional)", key="eval_detector")
        upload = st.file_uploader(
            "Screenshot of the scan (PNG or JPEG)", type=["png", "jpg", "jpeg"], key="eval_screenshot"
        )
        replace = st.checkbox(
            "Replace an existing score of this text (the old record is kept in scores/gptzero/replaced/)",
            key="eval_replace",
        )
        submitted = st.form_submit_button("Import the score", type="primary")
    if not submitted:
        return
    version_id, scope = scans.parse_unit_ref(store.run_id, str(unit_label))
    try:
        detector.parse_entered_probabilities(ai, human, mixed)
        detector.parse_predicted_class(str(klass))
        content = _uploaded_bytes(upload)
        saved = save_screenshot(store.run_id, version_id, scope, content) if content is not None else None
        result = scans.import_manual_score(
            store,
            str(unit_label),
            ai=ai,
            human=human,
            mixed=mixed,
            predicted_class=str(klass),
            scanned_on=day.isoformat() if isinstance(day, date) else str(day),
            detector_version=detector_version or None,
            replace=bool(replace),
        )
    except (scans.ScanInputError, detector.ScoreInputError, ScreenshotError) as exc:
        state.invalidate(ref)
        reason = str(exc)
        for option, label in (("--ai ", "AI "), ("--human ", "Human "), ("--mixed ", "Mixed ")):
            reason = reason.replace(option, label)
        common.failure(
            f"Importing the GPTZero score of {unit_label}",
            reason,
            "Fix the values or the screenshot and import again; no score was saved.",
        )
        return
    state.invalidate(ref)
    if result.unchanged:
        message = f"{unit_label}: the same values were imported before; nothing changed."
    else:
        where = scans.project_relative(saved) if saved is not None else result.record.screenshot_path
        message = (
            f"Saved the GPTZero score of {unit_label} (ai {result.record.values.get('ai')}); screenshot: "
            f"{where}."
        )
        if result.replaced:
            message += f" The previous record was moved to {scans.project_relative(result.replaced)}."
    # Rerun so that the table above shows the new score; the message is shown after the rerun.
    st.session_state[FLASH_KEY] = (message, list(result.warnings))
    st.rerun()


def show_flash() -> None:
    flash = st.session_state.pop(FLASH_KEY, None)
    if flash:
        message, warnings = flash
        st.success(message, icon=":material/check:")
        for warning in warnings:
            st.warning(warning)


# =========================================================================== the page
def render() -> None:
    """The page (``ui/pages/evaluation.py`` calls this)."""
    st.title(wording.PAGE_EVALUATION)
    st.caption(
        "Does the revision read less like LLM output to a detector? GPTZero scores of the first draft and "
        "the final version, for the full text and each section, entered from manual scans (or the "
        "official API)."
    )
    ref = state.current_ref()
    live_view.notice(ref)
    if ref is None:
        common.no_run_selected("its GPTZero scores")
        return
    strip.header(ref, page="evaluation")
    catalog: data.VersionCatalog | None = None
    with common.guarded("Reading the run's versions", "Check versions/ and chains/ of the run folder."):
        catalog = state.catalog(ref)
    if catalog is None:
        return
    if not catalog.versions:
        st.info(f"Run {ref.run_id} has no draft yet, so there is nothing to scan.")
        return
    store = ref.store()
    before, after = pick_versions(store, catalog)
    st.markdown("#### GPTZero before and after")
    show_flash()
    statuses: list[scans.UnitStatus] = []
    with common.guarded("Building the GPTZero table", "Check scores/gptzero/ and scans/ of the run folder."):
        statuses = score_table(store, before, after)
    with common.guarded("Listing the units to scan", "Check scans/exported.json of the run folder."):
        pending_section(ref, store, before, after)
    with common.guarded("Preparing the import form", "Reload the page."):
        import_form(ref, store, statuses)
    st.markdown("#### Baseline comparison")
    st.info(
        "Not available yet: the baseline B0 (the same model, given only the brief, in one call) and the "
        "comparison with it arrive with build step 13. Nothing is compared here until then.",
        icon=":material/hourglass_empty:",
    )


__all__ = ["ScreenshotError", "render", "save_screenshot"]
