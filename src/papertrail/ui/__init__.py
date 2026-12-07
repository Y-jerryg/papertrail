"""The Streamlit interface (build steps 12 and 12B; SPEC §12): ``uv run streamlit run app.py``.

- :mod:`papertrail.ui.wording`: every word the pages show for a code-level term (step 12B, part A);
- :mod:`papertrail.ui.data`: what the pages show, read from the run archives (no Streamlit; tested directly);
- :mod:`papertrail.ui.progress`: the five steps of a paper and what comes next, computed from its archive
  (no Streamlit; step 12B, part B); :mod:`papertrail.ui.strip` draws them at the head of every page;
- :mod:`papertrail.ui.state`: the current paper (session state and URL), cached archive reads, keys, passcode;
- :mod:`papertrail.ui.common`: shared Streamlit pieces (failure boxes, empty states, HTML text);
- :mod:`papertrail.ui.live` and :mod:`papertrail.ui.live_view`: papers written from the app through the
  LangGraph graph, and the in-progress view (step 12 part B);
- :mod:`papertrail.ui.shell`: the app frame (page config, passcode, paper picker, navigation, no-key banner);
- the four pages: Start (:mod:`~papertrail.ui.research`), Draft & Revise
  (:mod:`~papertrail.ui.draft_revise`), Evaluation (:mod:`~papertrail.ui.evaluation`) and History & export
  (:mod:`~papertrail.ui.runs_export`); their entry scripts are in ``ui/pages/``.
"""
