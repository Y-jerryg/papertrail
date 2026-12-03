"""Tool-calling agents (SPEC §2): the scout agent (step 05) and, later, strategy H's rewrite agent (09B).

``booking`` holds the middleware that sends every model turn of a LangChain ``create_agent`` loop through
the LLM gateway; ``scout`` holds the scout's session, tools, selection checks and both scout variants.
"""
