"""Claude via the Anthropic API (paid, strongest results)."""

from __future__ import annotations

import os

from .base import ToolCall, ToolResult, Turn

DEFAULT_MODEL = "claude-opus-5-5"


class ClaudeProvider:
    name = "claude"

    def __init__(self, model: str | None = None, client=None):
        import anthropic  # imported here so Ollama users don't need an API key

        self.client = client or anthropic.Anthropic()  # ANTHROPIC_API_KEY or `ant auth login`
        self.model = model or os.environ.get("DEVOPS_AGENT_MODEL") or DEFAULT_MODEL

    def start(self, system: str, task: str, tools: list[dict]) -> "ClaudeConversation":
        return ClaudeConversation(self, system, task, tools)


class ClaudeConversation:
    def __init__(self, provider: ClaudeProvider, system: str, task: str, tools: list[dict]):
        self.p = provider
        self.system = system
        self.tools = tools  # our neutral format is already Claude's format
        self.messages: list[dict] = [{"role": "user", "content": task}]

    def send(self) -> Turn:
        response = self.p.client.beta.messages.create(
            model=self.p.model,
            max_tokens=16000,
            system=self.system,
            tools=self.tools,
            messages=self.messages,
            output_config={"effort": "medium"},
            # If a safety filter declines (it can misfire on security-looking
            # logs), the API retries on a fallback model instead of failing.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        # Keep Claude's full reply (including tool_use and thinking blocks)
        # unchanged in the history: the API expects it back as-is.
        self.messages.append({"role": "assistant", "content": response.content})

        text = "\n".join(b.text for b in response.content if b.type == "text").strip()
        calls = [
            ToolCall(id=b.id, name=b.name, input=b.input)
            for b in response.content
            if b.type == "tool_use"
        ]
        stop = {"tool_use": "tool_use", "max_tokens": "max_tokens", "refusal": "refusal"}.get(
            response.stop_reason, "end"
        )
        return Turn(text=text, tool_calls=calls, stop=stop)

    def add_tool_results(self, results: list[ToolResult]) -> None:
        # All results go back together in ONE user message.
        self.messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": r.call.id,
                        "content": r.content,
                        "is_error": r.is_error,
                    }
                    for r in results
                ],
            }
        )
