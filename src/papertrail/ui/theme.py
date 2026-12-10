"""PaperTrail's look: one stylesheet, the sidebar wordmark and the five-step picture of the Start page.

Presentation only: nothing here reads or changes a paper. Colours, fonts and corner radius are set in
``.streamlit/config.toml``; this module adds what the theme options cannot say. The selectors are the
``data-testid`` attributes of the pinned Streamlit version and the ``st-key-pt_*`` classes of the containers
that :mod:`papertrail.ui.strip`, :mod:`papertrail.ui.research` and :mod:`papertrail.ui.draft_revise` name.

The picture: a manuscript on a desk. The paper's own text is set as a page (serif, on a white sheet); marks on
it keep their meaning (yellow = the selected sentence, green underline = added, red strike = removed); the
five steps of a paper are a trail of stations, and the next thing to do is highlighted.
"""

from __future__ import annotations

import html

import streamlit as st

INK = "#15233B"
PEN = "#1B3F96"
HIGHLIGHT = "#FFD45E"
RULE = "#C6CFDB"
MUTED = "#4E5D78"

#: Key of the container around the five steps (strip.py) and of each step: ``pt_step_<number>_<state>``.
STEPS_KEY = "pt_steps"
HEAD_KEY = "pt_head"
NEXT_KEY = "pt_next"
MANUSCRIPT_KEY = "pt_manuscript"
WELCOME_KEY = "pt_welcome"
EXAMPLES_KEY = "pt_examples"


def step_key(number: int, state: str) -> str:
    return f"pt_step_{number}_{state}"


CSS = f"""
<style>
/* ------------------------------------------------------------------ page */
[data-testid="stMainBlockContainer"] {{ max-width: 76rem; padding-top: 2.75rem; padding-bottom: 5rem; }}
[data-testid="stHeader"] {{ background: transparent; }}
h1 {{ letter-spacing: -0.012em; }}
h2, h3 {{ letter-spacing: -0.008em; }}
[data-testid="stCaptionContainer"] {{ opacity: 1; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color: {MUTED}; }}

/* ------------------------------------------------------------------ the manuscript */
/* The paper's text, the comparisons and the quotes are set as a page. */
[data-testid="stHtml"] p, [data-testid="stHtml"] td {{
  font-family: Literata, Georgia, "Times New Roman", serif;
  font-size: 1.03rem;
  line-height: 1.7 !important;
}}
[data-testid="stHtml"] sup {{
  font-family: "IBM Plex Sans", "Segoe UI", sans-serif; font-size: .68em; color: {PEN}; opacity: 1 !important;
}}
[data-testid="stHtml"] th {{ font-size: .86rem; font-weight: 600; color: {MUTED}; padding-bottom: .2rem; }}
.st-key-{MANUSCRIPT_KEY} {{
  background: #fff;
  box-shadow: 0 1px 2px rgba(21, 35, 59, .07), 0 16px 32px -24px rgba(21, 35, 59, .5);
}}
.st-key-{MANUSCRIPT_KEY} h3, .st-key-{MANUSCRIPT_KEY} h4 {{ margin-top: .4rem; }}
[data-testid="stMarkdownContainer"] blockquote {{
  border-left: 3px solid {HIGHLIGHT}; padding: .1rem 0 .1rem .9rem; margin: .8rem 0; color: {INK};
}}
[data-testid="stMarkdownContainer"] blockquote p {{
  font-family: Literata, Georgia, "Times New Roman", serif; color: {INK}; line-height: 1.6;
}}

/* ------------------------------------------------------------------ sidebar: name, paper, pages */
[data-testid="stSidebarContent"] {{ display: flex; flex-direction: column; }}
[data-testid="stSidebarHeader"] {{ order: 0; }}
[data-testid="stSidebarUserContent"] {{ order: 1; padding-top: 0; padding-bottom: .5rem; }}
[data-testid="stSidebarNav"] {{
  order: 2; border-top: 1px solid {RULE}; margin: .4rem 0 0; padding-top: .9rem;
}}
[data-testid="stSidebarNavItems"] {{ padding-left: 0; padding-right: 0; }}
[data-testid="stSidebarNavSeparator"] {{ display: none; }}
[data-testid="stSidebarNavLink"] {{ border-radius: .4rem; padding-top: .4rem; padding-bottom: .4rem; }}
[data-testid="stSidebarNavLink"][aria-current="page"] {{ background: #fff; box-shadow: inset 3px 0 0 {PEN}; }}
[data-testid="stSidebarNavLink"][aria-current="page"] span {{ color: {INK}; font-weight: 600; }}
.pt-brand {{
  font-family: Literata, Georgia, "Times New Roman", serif; font-weight: 600; font-size: 1.6rem;
  line-height: 1.2; letter-spacing: -0.012em; color: {INK}; margin: 0 0 .15rem;
}}
.pt-brand span {{
  background: linear-gradient(transparent 60%, {HIGHLIGHT} 60%, {HIGHLIGHT} 91%, transparent 91%);
  padding: 0 .14em; margin-left: -.14em;
}}

/* ------------------------------------------------------------------ head of a paper */
.st-key-{HEAD_KEY} h3 {{
  font-size: 1.6rem; line-height: 1.22; letter-spacing: -0.014em; padding-bottom: .35rem;
}}
.st-key-{HEAD_KEY} [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) {{
  display: none;
}}
.st-key-{HEAD_KEY} [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {{
  flex: 1 1 100%; width: 100%;
}}

/* ------------------------------------------------------------------ the trail: five steps */
.st-key-{STEPS_KEY} {{ margin: .35rem 0 .1rem; }}
.st-key-{STEPS_KEY} [data-testid="stHorizontalBlock"] {{ gap: 0; }}
.st-key-{STEPS_KEY} [data-testid="stColumn"] {{ position: relative; padding: 1.45rem .8rem 0 0; }}
.st-key-{STEPS_KEY} [data-testid="stColumn"]::before {{
  content: ""; position: absolute; top: .42rem; left: 0; right: 0; height: 2px; background: {RULE};
}}
.st-key-{STEPS_KEY} [data-testid="stColumn"]:has([class*="_done"])::before {{ background: {INK}; }}
.st-key-{STEPS_KEY} [data-testid="stColumn"]:last-child::before {{ right: auto; width: .9rem; }}
[class*="st-key-pt_step_"] {{ position: relative; gap: .2rem; }}
[class*="st-key-pt_step_"] [data-testid="stElementContainer"] {{ margin: 0; }}
[class*="st-key-pt_step_"]::before {{
  content: ""; position: absolute; top: -1.45rem; left: 0; width: .92rem; height: .92rem; z-index: 1;
  box-sizing: border-box; border-radius: 50%; border: 2px solid {RULE}; background: #fff;
}}
[class*="st-key-pt_step_"][class*="_done"]::before {{ background: {INK}; border-color: {INK}; }}
[class*="st-key-pt_step_"][class*="_active"]::before,
[class*="st-key-pt_step_"][class*="_waiting"]::before {{
  background: {HIGHLIGHT}; border-color: {INK}; box-shadow: 0 0 0 4px rgba(255, 212, 94, .5);
}}
[class*="st-key-pt_step_"][class*="_failed"]::before {{ background: #B3261E; border-color: #B3261E; }}
.st-key-{STEPS_KEY} [data-testid="stPageLink-NavLink"] {{
  padding: 0; min-height: 0; background: transparent;
}}
.st-key-{STEPS_KEY} [data-testid="stPageLink-NavLink"] p,
.st-key-{STEPS_KEY} [data-testid="stMarkdownContainer"] p {{
  font-size: .98rem; font-weight: 500; color: {INK}; margin: 0; line-height: 1.35;
}}
.st-key-{STEPS_KEY} [data-testid="stMarkdownContainer"] {{ margin-bottom: 0 !important; }}
.st-key-{STEPS_KEY} [data-testid="stMarkdownContainer"] strong {{ font-weight: 600; }}
.st-key-{STEPS_KEY} [data-testid="stPageLink-NavLink"]:hover p {{ color: {PEN}; text-decoration: underline; }}
.st-key-{STEPS_KEY} [data-testid="stCaptionContainer"] {{ margin: 0; }}
.st-key-{STEPS_KEY} [data-testid="stCaptionContainer"] p {{
  font-size: .84rem; font-weight: 400; color: {MUTED};
}}

/* ------------------------------------------------------------------ what comes next */
.st-key-{NEXT_KEY} {{
  background: #FFF8DF; border: 1px solid #F0DC98; border-left: 4px solid {HIGHLIGHT};
  border-radius: .4rem; padding: .7rem 1rem; margin: .5rem 0 .4rem;
}}
.st-key-{NEXT_KEY} [data-testid="stMarkdownContainer"] {{ margin-bottom: 0 !important; }}
.st-key-{NEXT_KEY} [data-testid="stMarkdownContainer"] p {{ font-weight: 500; margin: 0; }}

/* ------------------------------------------------------------------ start page */
.st-key-{WELCOME_KEY} {{
  border: 1px solid #D3DAE3; border-radius: .4rem; padding: .85rem 1rem; margin: .2rem 0 .6rem;
  background: #fff;
}}
.st-key-{WELCOME_KEY} [data-testid="stMarkdownContainer"] {{ margin-bottom: 0 !important; }}
.st-key-{WELCOME_KEY} [data-testid="stMarkdownContainer"] p {{ margin: 0; }}
.st-key-{EXAMPLES_KEY} [data-testid="stCaptionContainer"] p {{
  font-size: .95rem; font-weight: 500; color: {INK};
}}
.pt-trail {{
  display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); list-style: none;
  margin: .9rem 0 1.4rem; padding: 0;
}}
.pt-trail > div {{ position: relative; padding: 1.45rem 1rem 0 0; margin: 0; }}
.pt-trail > div::before {{
  content: ""; position: absolute; top: .42rem; left: 0; right: 0; height: 2px; background: {RULE};
}}
.pt-trail > div:last-child::before {{ right: auto; width: .9rem; }}
.pt-trail > div::after {{
  content: ""; position: absolute; top: 0; left: 0; width: .92rem; height: .92rem; box-sizing: border-box;
  border-radius: 50%; border: 2px solid {INK}; background: #fff;
}}
.pt-trail b {{ display: block; font-size: .98rem; font-weight: 600; color: {INK}; line-height: 1.35; }}
.pt-trail span {{ display: block; font-size: .86rem; line-height: 1.45; color: {MUTED}; margin-top: .15rem; }}
@media (max-width: 720px) {{
  .pt-trail {{ grid-template-columns: 1fr; }}
  .pt-trail > div {{ padding: 0 0 .9rem 1.6rem; }}
  .pt-trail > div::before {{ top: .9rem; bottom: 0; left: .42rem; right: auto; width: 2px; height: auto; }}
  .pt-trail > div:last-child::before {{ display: none; }}
  .pt-trail > div::after {{ top: .2rem; }}
}}

/* ------------------------------------------------------------------ form fields */
[data-testid="stMain"] [data-testid="stTextAreaRootElement"],
[data-testid="stMain"] [data-testid="stTextInputRootElement"],
[data-testid="stMain"] [data-baseweb="select"] > div {{ background: #fff; border-color: {RULE}; }}
[data-testid="stMain"] [data-testid="stTextAreaRootElement"] textarea,
[data-testid="stMain"] [data-testid="stTextInputRootElement"] input {{ background: #fff; }}
[data-testid="stMain"] [data-testid="stTextAreaRootElement"]:focus-within,
[data-testid="stMain"] [data-testid="stTextInputRootElement"]:focus-within,
[data-testid="stMain"] [data-baseweb="select"] > div:focus-within {{ border-color: {PEN}; }}

/* ------------------------------------------------------------------ the paper list (six columns) */
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(6)) button {{
  padding-left: .55rem; padding-right: .55rem;
}}
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(6)) button p {{
  font-size: .92rem;
}}

/* ------------------------------------------------------------------ small things */
[data-testid="stTab"] {{ padding: .55rem .1rem; margin-right: 1.2rem; }}
[data-testid="stTab"] p {{ font-size: 1rem; font-weight: 500; }}
[data-testid="stBaseButton-primary"] p {{ font-weight: 600; }}
[data-testid="stExpander"] summary p {{ font-weight: 500; }}
:focus-visible {{ outline-offset: 2px; }}
</style>
"""

BRAND_HTML = '<div class="pt-brand"><span>PaperTrail</span></div>'

#: The five steps as the Start page explains them before a paper exists: (title, what happens).
STEP_EXPLANATIONS: tuple[tuple[str, str], ...] = (
    ("1 Brief", "You give a research area. One sentence is enough."),
    (
        "2 Papers & idea",
        "PaperTrail finds real papers and proposes three ideas, each checked against existing work.",
    ),
    ("3 First draft", "Six sections. Every cited sentence is checked against the source it cites."),
    (
        "4 Revision",
        "Phrases that read like machine writing are rewritten. Each edit is kept or rejected, with a reason.",
    ),
    ("5 Evaluation & export", "Scan the texts with an outside detector, compare, and download the paper."),
)


def inject() -> None:
    """Add the stylesheet to the page (call once per run, right after ``st.set_page_config``)."""
    st.html(CSS)


def brand() -> None:
    """The wordmark at the top of the sidebar."""
    st.html(BRAND_HTML)


def trail_html(steps: tuple[tuple[str, str], ...] = STEP_EXPLANATIONS) -> str:
    items = "".join(
        f'<div role="listitem"><b>{html.escape(title)}</b><span>{html.escape(text)}</span></div>'
        for title, text in steps
    )
    return f'<div class="pt-trail" role="list" aria-label="The five steps of a paper">{items}</div>'


def trail() -> None:
    """The five steps of a paper, drawn like the progress strip of a selected paper."""
    st.html(trail_html())


__all__ = [
    "BRAND_HTML",
    "CSS",
    "EXAMPLES_KEY",
    "HEAD_KEY",
    "MANUSCRIPT_KEY",
    "NEXT_KEY",
    "STEPS_KEY",
    "STEP_EXPLANATIONS",
    "WELCOME_KEY",
    "brand",
    "inject",
    "step_key",
    "trail",
    "trail_html",
]
