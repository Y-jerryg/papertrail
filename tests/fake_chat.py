"""ScriptedChatModel: a LangChain chat model that answers agent turns from a script. Test code only
(CLAUDE.md red line 3).

``langchain_core``'s fake chat models do not implement ``bind_tools``, which ``create_agent`` calls on
every turn, so the agent tests use this small ``BaseChatModel`` instead. Each turn takes the next step of
the script (the last step repeats):

- ``("search_arxiv", {"query": ...})``: a reply that calls that tool once;
- ``("text", "...")``: a plain reply without a tool call (the agent loop ends);
- ``("raise", exc)``: the model call raises ``exc``;
- a callable receiving the messages and returning one of the above.

Tool-call ids are ``call_<turn>``: deterministic, so a second agent run with the same script sends the
same requests (which the cache tests rely on). Every reply carries a fixed ``usage_metadata``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import ConfigDict, Field

USAGE = {
    "input_tokens": 1200,
    "output_tokens": 150,
    "total_tokens": 1350,
    "input_token_details": {"cache_read": 400},
    "output_token_details": {"reasoning": 64},
}


class ScriptedChatModel(BaseChatModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    script: list[Any] = Field(default_factory=list)
    seen: list[list[BaseMessage]] = Field(default_factory=list)
    bind_calls: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-test-model"

    @property
    def calls(self) -> int:
        return len(self.seen)

    def bind_tools(self, tools: Sequence[Any], *, tool_choice: Any = None, **kwargs: Any) -> Any:
        names = [getattr(t, "name", None) or t.get("function", {}).get("name") for t in tools]
        self.bind_calls.append({"tools": names, "tool_choice": tool_choice, **kwargs})
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.seen.append(list(messages))
        turn = len(self.seen)
        if not self.script:
            raise AssertionError("ScriptedChatModel was called but has no script")
        step = self.script[min(turn - 1, len(self.script) - 1)]
        if callable(step) and not isinstance(step, tuple):
            step = step(messages)
        kind, payload = step
        if kind == "raise":
            raise payload
        if kind == "text":
            message = AIMessage(
                content=payload,
                usage_metadata=dict(USAGE),
                response_metadata={"finish_reason": "stop", "model_name": "scripted"},
            )
        else:
            message = AIMessage(
                content="",
                tool_calls=[{"name": kind, "args": payload, "id": f"call_{turn}", "type": "tool_call"}],
                usage_metadata=dict(USAGE),
                response_metadata={"finish_reason": "tool_calls", "model_name": "scripted"},
            )
        return ChatResult(generations=[ChatGeneration(message=message)])


Step = tuple[str, Any] | Callable[[list[BaseMessage]], tuple[str, Any]]
