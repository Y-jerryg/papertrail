"""Pipeline stages (SPEC §8), one module each.

Every stage is a plain function ``run_<stage>(store, gateway, options)`` that reads its inputs from the run
archive, writes its artefacts through :class:`~papertrail.store.RunStore`, marks
``stage_started`` / ``stage_done`` with an input hash (prompt versions, options, models, upstream artefact
hashes) and logs readable events. A stage whose archived outputs match the same input hash is reused
instead of run again (``RunStore.check_reuse``), which is what lets step 11 wrap these functions as
LangGraph nodes and resume a run in another process.
"""
