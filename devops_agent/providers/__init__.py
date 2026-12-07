"""Pick a model provider by name.

    ollama  free, local (default)
    claude  Anthropic API, paid, strongest
"""

from __future__ import annotations

import os

from .base import Conversation, Provider, ToolCall, ToolResult, Turn

PROVIDERS = ("ollama", "claude")


def get_provider(name: str | None = None, model: str | None = None) -> Provider:
    name = (name or os.environ.get("DEVOPS_AGENT_PROVIDER") or "ollama").lower()
    if name == "ollama":
        from .ollama import OllamaProvider

        return OllamaProvider(model=model)
    if name == "claude":
        from .claude import ClaudeProvider

        return ClaudeProvider(model=model)
    raise ValueError(f"Unknown provider '{name}'. Choose one of: {', '.join(PROVIDERS)}")


__all__ = ["Conversation", "Provider", "ToolCall", "ToolResult", "Turn", "get_provider", "PROVIDERS"]
