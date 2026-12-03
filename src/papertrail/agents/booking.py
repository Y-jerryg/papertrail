"""Book every model turn of a LangChain agent through the LLM gateway (SPEC §6: all model calls go through
the gateway; step 05 FAQ: "agent calls missing from the ledger").

``create_agent`` (langchain 1.3.18) needs a chat model object and calls it itself. The model node of the
agent graph runs the ``wrap_model_call`` hooks of its middleware around each model call, so
:class:`GatewayBookingMiddleware` hands every turn to :meth:`papertrail.llm.LLMGateway.call_external`:

- the turn is checked against both spending caps before it is sent, retried on rate limits and server
  errors, and written to the run's ``calls.jsonl`` and the global ledger (one line per attempt);
- the reply messages are cached on disk, keyed by the model, its parameters, the agent's prompt (id,
  version, text hash) and the full request: system prompt, every message (type, content, tool calls and
  tool-call ids; not LangChain's random message ids) and the tool schemas. Re-running an agent whose tools
  return the same texts therefore replays the same trajectory at no cost (cache hits are booked with
  ``cache_hit=true``);
- parallel tool calls are switched off (``parallel_tool_calls=False``): with one tool call per turn the
  tools run in a fixed order, their answers (which may report a remaining budget) are reproducible, and so
  is the next request;
- ``stop_when`` ends the loop before a model turn without calling the model, e.g. once the agent has
  registered its result through a tool. The loop ends through LangGraph's ``jump_to`` state field, so no
  message is invented.

The middleware also keeps a record of the turns (``turns``) and the latest conversation
(``conversation``), which survive an exception such as ``GraphRecursionError`` for the failure log.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ExtendedModelResponse, ModelRequest, ModelResponse
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    SystemMessage,
    ToolMessage,
    message_to_dict,
    messages_from_dict,
)
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.types import Command

from papertrail.llm import ExternalReply, LLMGateway, TokenUsage, usage_from_message
from papertrail.schemas import CallRecord
from papertrail.store import canonical_json


@dataclass
class AgentTurn:
    """One model turn of an agent: its ledger line and what the model asked for."""

    number: int
    record: CallRecord
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # {"name", "args"}
    text: str = ""  # visible text of the reply (often empty when it calls a tool)


def canonical_message(message: BaseMessage) -> dict[str, Any]:
    """What identifies a message in a request: its type, content, name, tool calls (id, name, arguments)
    and tool-call id. LangChain's message ids are random per run and are never sent, so they are left out,
    as are usage and response metadata."""
    data: dict[str, Any] = {"type": message.type, "content": message.content}
    if message.name:
        data["name"] = message.name
    if isinstance(message, AIMessage):
        data["tool_calls"] = [
            {"id": call.get("id"), "name": call["name"], "args": call["args"]} for call in message.tool_calls
        ]
        if message.invalid_tool_calls:
            data["invalid_tool_calls"] = [
                {"id": call.get("id"), "name": call.get("name"), "args": call.get("args")}
                for call in message.invalid_tool_calls
            ]
    if isinstance(message, ToolMessage):
        data["tool_call_id"] = message.tool_call_id
        data["status"] = message.status
    return data


def request_material(request: ModelRequest[Any]) -> dict[str, Any]:
    """JSON-ready description of everything one model turn sends (the cache key's request part)."""
    if request.response_format is not None:
        raise ValueError("GatewayBookingMiddleware does not support agents with a response_format")
    system = request.system_message
    return {
        "system": None if system is None else system.content,
        "messages": [canonical_message(m) for m in request.messages],
        "tools": [t if isinstance(t, dict) else convert_to_openai_tool(t) for t in request.tools],
        "tool_choice": request.tool_choice,
        "model_settings": dict(request.model_settings),
    }


class GatewayBookingMiddleware(AgentMiddleware):
    """``wrap_model_call`` middleware that books each model turn through the gateway (module docstring).

    ``prompt_id`` is the agent's system prompt (the ledger shows it as ``<id>@<version>``); ``node`` the
    pipeline node the ledger attributes the turns to. ``on_turn`` is called after every booked turn (for
    progress events); ``stop_when`` is asked before every turn. ``tool_choice`` (e.g. ``"required"``), when
    given, is set on every turn: the strategy-H rewrite agent (step 09B) must call a tool in every turn, so
    its session can only end through ``submit_section``, its tool budget or the step limit (D-066). The
    default (None) leaves the request as LangChain builds it, as for the scout.
    """

    def __init__(
        self,
        gateway: LLMGateway,
        *,
        prompt_id: str,
        role: str = "agent",
        node: str | None = None,
        cache: bool = True,
        sequential_tools: bool = True,
        stop_when: Callable[[], bool] | None = None,
        on_turn: Callable[[AgentTurn], None] | None = None,
        tool_choice: Any | None = None,
    ) -> None:
        super().__init__()
        self.gateway = gateway
        self.prompt_id = prompt_id
        self.role = role
        self.node = node
        self.cache = cache
        self.sequential_tools = sequential_tools
        self.stop_when = stop_when
        self.on_turn = on_turn
        self.tool_choice = tool_choice
        self.turns: list[AgentTurn] = []
        self.system_message: SystemMessage | None = None
        self.conversation: list[BaseMessage] = []  # request messages of the latest turn plus its reply
        self.stopped = False

    def wrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], ModelResponse[Any]],
    ) -> ModelResponse[Any] | ExtendedModelResponse[Any]:
        if self.stop_when is not None and self.stop_when():
            self.stopped = True
            # No model call: the empty result leaves the messages as they are and jump_to ends the loop.
            return ExtendedModelResponse(
                model_response=ModelResponse(result=[]), command=Command(update={"jump_to": "end"})
            )
        if self.sequential_tools:
            request = request.override(
                model_settings={**request.model_settings, "parallel_tool_calls": False}
            )
        if self.tool_choice is not None:
            request = request.override(tool_choice=self.tool_choice)
        material = request_material(request)
        self.system_message = request.system_message

        def send() -> ExternalReply:
            response = handler(request)
            messages = list(response.result)
            reply = next((m for m in messages if isinstance(m, AIMessage)), None)
            if reply is None:
                return ExternalReply(output=[message_to_dict(m) for m in messages], usage=TokenUsage())
            metadata = reply.response_metadata or {}
            return ExternalReply(
                output=[message_to_dict(m) for m in messages],
                usage=usage_from_message(reply),
                finish_reason=metadata.get("finish_reason"),
                refusal=(reply.additional_kwargs or {}).get("refusal") or None,
                provider_model=metadata.get("model_name"),
            )

        output, record = self.gateway.call_external(
            role=self.role,
            prompt_id=self.prompt_id,
            request=material,
            send=send,
            input_chars=len(canonical_json(material)),
            cache=self.cache,
            node=self.node,
        )
        messages = messages_from_dict(output)
        reply = next((m for m in messages if isinstance(m, AIMessage)), None)
        turn = AgentTurn(
            number=len(self.turns) + 1,
            record=record,
            tool_calls=[{"name": c["name"], "args": c["args"]} for c in reply.tool_calls] if reply else [],
            text=reply.text if reply is not None else "",
        )
        self.turns.append(turn)
        self.conversation = [*request.messages, *messages]
        if self.on_turn is not None:
            self.on_turn(turn)
        return ModelResponse(result=messages)

    def transcript(self, final_messages: list[BaseMessage] | None = None) -> list[dict[str, Any]]:
        """The conversation as message dicts (system prompt first): ``final_messages`` when the agent
        finished, otherwise the latest conversation the middleware saw."""
        messages = list(final_messages) if final_messages is not None else list(self.conversation)
        if self.system_message is not None:
            messages = [self.system_message, *messages]
        return [message_to_dict(m) for m in messages]
