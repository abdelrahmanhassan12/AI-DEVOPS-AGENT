"""Open models running locally with Ollama (free, runs on your computer).

Ollama is a program that downloads open models (Qwen, Llama, ...) and serves
them on http://localhost:11434. Nothing leaves your machine and there is no
bill, but small local models are less reliable than Claude at long,
multi-step investigations.

API docs: https://docs.ollama.com/capabilities/tool-calling
"""

from __future__ import annotations

import os

import requests

from .base import ToolCall, ToolResult, Turn

DEFAULT_MODEL = "qwen3:8b"
DEFAULT_HOST = "http://localhost:11434"


class OllamaProvider:
    name = "ollama"

    def __init__(self, model: str | None = None, host: str | None = None, session=None):
        self.model = model or os.environ.get("DEVOPS_AGENT_MODEL") or DEFAULT_MODEL
        self.host = (host or os.environ.get("OLLAMA_HOST") or DEFAULT_HOST).rstrip("/")
        if not self.host.startswith("http"):
            self.host = "http://" + self.host
        self.http = session or requests.Session()

    def start(self, system: str, task: str, tools: list[dict]) -> "OllamaConversation":
        return OllamaConversation(self, system, task, tools)


def to_ollama_tool(tool: dict) -> dict:
    """Translate our neutral tool schema into Ollama's ("OpenAI-style") format.
    Same information, different wrapping."""
    return {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["input_schema"],
        },
    }


class OllamaConversation:
    def __init__(self, provider: OllamaProvider, system: str, task: str, tools: list[dict]):
        self.p = provider
        self.tools = [to_ollama_tool(t) for t in tools]
        # Ollama has no separate "system" field: it is the first message.
        self.messages: list[dict] = [
            {"role": "system", "content": system},
            {"role": "user", "content": task},
        ]
        self._counter = 0

    def send(self) -> Turn:
        try:
            resp = self.p.http.post(
                f"{self.p.host}/api/chat",
                json={
                    "model": self.p.model,
                    "messages": self.messages,
                    "tools": self.tools,
                    "stream": False,
                    # The context window is how much text the model can "see"
                    # at once. Ollama's default is small; logs need more room.
                    "options": {"num_ctx": 16384},
                },
                timeout=600,  # local models on a laptop can be slow
            )
        except requests.ConnectionError as exc:
            raise RuntimeError(
                f"Can't reach Ollama at {self.p.host}. Is it installed and running?"
            ) from exc
        if resp.status_code == 404:
            raise RuntimeError(
                f"Ollama doesn't have model '{self.p.model}'. Run: ollama pull {self.p.model}"
            )
        resp.raise_for_status()
        data = resp.json()
        message = data["message"]
        self.messages.append(message)  # keep the reply in the history

        calls = []
        for tc in message.get("tool_calls") or []:
            fn = tc["function"]
            # Ollama doesn't give calls an id, so we make one up locally.
            self._counter += 1
            calls.append(
                ToolCall(id=f"call_{self._counter}", name=fn["name"], input=fn.get("arguments") or {})
            )

        if calls:
            stop = "tool_use"
        elif data.get("done_reason") == "length":
            stop = "max_tokens"
        else:
            stop = "end"
        return Turn(text=(message.get("content") or "").strip(), tool_calls=calls, stop=stop)

    def add_tool_results(self, results: list[ToolResult]) -> None:
        # Ollama matches results to calls by tool name, one message each.
        for r in results:
            content = f"Error: {r.content}" if r.is_error and not r.content.startswith("Error") else r.content
            self.messages.append({"role": "tool", "tool_name": r.call.name, "content": content})
