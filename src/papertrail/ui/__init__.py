"""The Streamlit interface (build step 12; SPEC §12): ``uv run streamlit run app.py``.

- :mod:`papertrail.ui.data`: what the pages show, read from the run archives (no Streamlit; tested directly);
- :mod:`papertrail.ui.state`: the current run (session state and URL), cached archive reads, keys, passcode;
- :mod:`papertrail.ui.common`: shared Streamlit pieces (error boxes, progress lists, HTML text);
- :mod:`papertrail.ui.live`: the seam for live runs through the LangGraph graph (step 12 part B);
- :mod:`papertrail.ui.shell`: the app frame (page config, passcode, no-key banner, run picker, navigation);
- the four pages: :mod:`~papertrail.ui.research`, :mod:`~papertrail.ui.draft_revise`,
  :mod:`~papertrail.ui.evaluation`, :mod:`~papertrail.ui.runs_export` (entry scripts in ``ui/pages/``).
"""
