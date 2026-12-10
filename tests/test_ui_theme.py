"""The look of the web interface (``papertrail.ui.theme``): presentation only, so the tests check that the
stylesheet and the Start page's five-step picture stay in step with the names the pages use."""

from __future__ import annotations

import re
from pathlib import Path

from papertrail.ui import theme, wording

ROOT = Path(__file__).resolve().parents[1]


def test_the_stylesheet_names_every_container_the_pages_key() -> None:
    for key in (
        theme.STEPS_KEY,
        theme.HEAD_KEY,
        theme.NEXT_KEY,
        theme.MANUSCRIPT_KEY,
        theme.WELCOME_KEY,
        theme.EXAMPLES_KEY,
    ):
        assert f".st-key-{key}" in theme.CSS, key
    assert theme.CSS.count("{") == theme.CSS.count("}")
    assert theme.CSS.strip().startswith("<style>") and theme.CSS.strip().endswith("</style>")


def test_every_step_state_gets_a_container_key_the_stylesheet_can_match() -> None:
    for state in wording.STEP_STATES:
        key = theme.step_key(3, state)
        assert key == f"pt_step_3_{state}"
        assert re.fullmatch(r"[A-Za-z0-9_]+", key)  # a valid container key and CSS class suffix
    for state in (wording.STATE_DONE, wording.STATE_ACTIVE, wording.STATE_WAITING, wording.STATE_FAILED):
        assert f'[class*="_{state}"]' in theme.CSS, state


def test_the_five_step_picture_uses_the_step_names_in_order_and_escapes_its_text() -> None:
    html = theme.trail_html()
    titles = [title for title, _ in theme.STEP_EXPLANATIONS]
    assert [title.split(" ", 1)[0] for title in titles] == ["1", "2", "3", "4", "5"]
    positions = [html.index(title.replace("&", "&amp;")) for title in titles]
    assert positions == sorted(positions)
    assert theme.trail_html((("1 <b>", "a & b"),)).count("&lt;b&gt;") == 1
    assert "a &amp; b" in theme.trail_html((("1 <b>", "a & b"),))


def test_the_fonts_the_theme_names_are_shipped_with_their_licences() -> None:
    config = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    files = re.findall(r'url = "app/static/(fonts/[^"]+)"', config)
    assert len(files) == 8
    for name in files:
        assert (ROOT / "static" / name).is_file(), name
    for licence in ("LICENSE-IBM-Plex-Sans.txt", "LICENSE-IBM-Plex-Mono.txt", "LICENSE-Literata.txt"):
        assert "SIL Open Font License" in (ROOT / "static" / "fonts" / licence).read_text(encoding="utf-8")
