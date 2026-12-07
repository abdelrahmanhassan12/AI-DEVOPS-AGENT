"""Google Gemini via the Gemini API (has a free tier).

Get a key at https://aistudio.google.com/apikey and set GEMINI_API_KEY in
your shell. We use Google's official SDK (`google-genai`), which also takes
care of Gemini's "thought signatures" as long as we send the model's replies
back unchanged.

Docs: https://ai.google.dev/gemini-api/docs/function-calling
"""

from __future__ import annotations

import os

from .base import ToolCall, ToolResult, Turn

DEFAULT_MODEL = "gemini-3.8-flash"


class GeminiProvider:
    name = "gemini"

    def __init__(self, model: str | None = None, client=None):
        from google import genai  # imported here so other providers don't need it

        if client is None and not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            raise RuntimeError("Set GEMINI_API_KEY to use the Gemini provider.")
        self.client = client or genai.Client()  # reads GEMINI_API_KEY
        self.model = model or os.environ.get("DEVOPS_AGENT_MODEL") or DEFAULT_MODEL

    def start(self, system: str, task: str, tools: list[dict]) -> "GeminiConversation":
        return GeminiConversation(self, system, task, tools)


class GeminiConversation:
    def __init__(self, provider: GeminiProvider, system: str, task: str, tools: list[dict]):
        from google.genai import types

        self.p, self.types = provider, types
        # Translate our neutral tool schema into Gemini's "function declarations".
        declarations = [
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters_json_schema=t["input_schema"],
            )
            for t in tools
        ]
        self.config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)],
            # The SDK can run Python functions for us automatically. We turn
            # that off: our own loop runs tools, so we stay in control
            # (and can add an approval step later).
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        self.contents = [types.Content(role="user", parts=[types.Part.from_text(text=task)])]

    def send(self) -> Turn:
        response = self.p.client.models.generate_content(
            model=self.p.model, contents=self.contents, config=self.config
        )
        if not response.candidates:
            return Turn(text="", stop="refusal")  # the prompt itself was blocked
        candidate = response.candidates[0]
        if candidate.content:
            # Send the reply back unchanged next time: it can carry hidden
            # "thought signatures" Gemini needs to continue its reasoning.
            self.contents.append(candidate.content)

        calls = [
            ToolCall(id=fc.id or f"call_{i}", name=fc.name, input=dict(fc.args or {}))
            for i, fc in enumerate(response.function_calls or [])
        ]
        reason = getattr(candidate.finish_reason, "name", "STOP")
        if calls:
            stop = "tool_use"
        elif reason == "MAX_TOKENS":
            stop = "max_tokens"
        elif reason in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
            stop = "refusal"
        else:
            stop = "end"
        text = "\n".join(
            p.text for p in (candidate.content.parts if candidate.content else []) or []
            if p.text and not p.thought
        ).strip()
        return Turn(text=text, tool_calls=calls, stop=stop)

    def add_tool_results(self, results: list[ToolResult]) -> None:
        types = self.types
        parts = [
            types.Part.from_function_response(
                name=r.call.name,
                # Gemini wants the result as a JSON object, not a bare string.
                response={"error": r.content} if r.is_error else {"result": r.content},
                # Only pass an id if Gemini gave us one.
                id=r.call.id if not r.call.id.startswith("call_") else None,
            )
            for r in results
        ]
        # The Gemini API only accepts roles "user" and "model"; function
        # responses go back under "user".
        self.contents.append(types.Content(role="user", parts=parts))
