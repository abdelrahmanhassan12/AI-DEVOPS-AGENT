"""The agent loop: the heart of the project.

How it works, in plain terms:
  1. We send Claude the task, a system prompt, and the list of tools.
  2. Claude replies. If it wants information, its reply contains one or more
     `tool_use` blocks ("call get_job_logs with job_id=42").
  3. We run those tools ourselves and send the results back as `tool_result`.
  4. Repeat until Claude stops asking for tools and writes its final answer.

We write this loop by hand (instead of using the SDK's automatic tool runner)
on purpose: in Milestone 3 we will add a human approval step before any
write action, and owning the loop makes that easy and visible.
"""

from __future__ import annotations

import os
from typing import Callable

import anthropic

DEFAULT_MODEL = "claude-opus-5-5"
MAX_TURNS = 25  # safety net so a confused agent can't loop forever


def run_agent(
    task: str,
    system: str,
    tools: list[dict],
    handlers: dict[str, Callable[..., str]],
    on_tool_call: Callable[[str, dict], None] | None = None,
    client: anthropic.Anthropic | None = None,
) -> str:
    client = client or anthropic.Anthropic()  # reads ANTHROPIC_API_KEY or `ant auth login`
    model = os.environ.get("DEVOPS_AGENT_MODEL") or DEFAULT_MODEL
    messages: list[dict] = [{"role": "user", "content": task}]

    for _ in range(MAX_TURNS):
        response = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=system,
            tools=tools,
            messages=messages,
            # Effort controls how hard Claude thinks. "medium" is a good
            # balance for log reading; try "high" for tricky failures.
            output_config={"effort": "medium"},
            # If a safety filter declines (it can misfire on security-looking
            # logs), the API retries on a fallback model instead of failing.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

        # Always keep Claude's full reply in the history, tool calls included.
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "refusal":
            return "The model declined this request."
        if response.stop_reason == "max_tokens":
            return _text(response) + "\n\n[answer was cut off: hit max_tokens]"
        if response.stop_reason != "tool_use":
            return _text(response)  # end_turn: this is the final answer

        # Claude asked for tools. Run every one, then send all results back
        # together in a single user message.
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            if on_tool_call:
                on_tool_call(block.name, block.input)
            results.append(_execute(block, handlers))
        messages.append({"role": "user", "content": results})

    return "Stopped: the agent used too many steps without finishing."


def _execute(block, handlers: dict[str, Callable[..., str]]) -> dict:
    handler = handlers.get(block.name)
    try:
        if handler is None:
            raise ValueError(f"Unknown tool {block.name}")
        content, is_error = handler(**block.input), False
    except Exception as exc:  # report errors to Claude so it can adapt
        content, is_error = f"Error: {exc}", True
    return {
        "type": "tool_result",
        "tool_use_id": block.id,
        "content": content,
        "is_error": is_error,
    }


def _text(response) -> str:
    return "\n".join(b.text for b in response.content if b.type == "text").strip()
