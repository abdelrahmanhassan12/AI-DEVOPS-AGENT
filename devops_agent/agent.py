"""The agent loop: the heart of the project.

How it works, in plain terms:
  1. We send the model the task, a system prompt, and the list of tools.
  2. The model replies. If it wants information, its reply contains one or
     more tool calls ("call get_job_logs with job_id=42").
  3. We run those tools ourselves and send the results back.
  4. Repeat until the model stops asking for tools and writes its answer.

The loop doesn't know or care which model it talks to. It only uses the
small `Turn` / `ToolCall` types from `providers/base.py`, so Claude and a
local Ollama model are interchangeable.

We write this loop by hand on purpose: in Milestone 3 we will add a human
approval step before any write action, and owning the loop makes that easy.
"""

from __future__ import annotations

from typing import Callable

from .providers import Provider, ToolResult

MAX_TURNS = 25  # safety net so a confused agent can't loop forever


def run_agent(
    task: str,
    system: str,
    tools: list[dict],
    handlers: dict[str, Callable[..., str]],
    provider: Provider,
    on_tool_call: Callable[[str, dict], None] | None = None,
) -> str:
    convo = provider.start(system, task, tools)

    for _ in range(MAX_TURNS):
        turn = convo.send()

        if turn.stop == "refusal":
            return "The model declined this request."
        if turn.stop == "max_tokens":
            return turn.text + "\n\n[answer was cut off: hit the output limit]"
        if turn.stop != "tool_use":
            return turn.text  # final answer

        # The model asked for tools. Run every one, then send all results
        # back together.
        results = []
        for call in turn.tool_calls:
            if on_tool_call:
                on_tool_call(call.name, call.input)
            results.append(_execute(call, handlers))
        convo.add_tool_results(results)

    return "Stopped: the agent used too many steps without finishing."


def _execute(call, handlers: dict[str, Callable[..., str]]) -> ToolResult:
    handler = handlers.get(call.name)
    try:
        if handler is None:
            raise ValueError(f"Unknown tool {call.name}")
        return ToolResult(call, handler(**call.input))
    except Exception as exc:  # report errors to the model so it can adapt
        return ToolResult(call, f"Error: {exc}", is_error=True)
