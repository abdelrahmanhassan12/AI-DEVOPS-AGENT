"""The common shape every model provider must have.

Different model APIs (Claude, Ollama, ...) speak slightly different formats.
Instead of letting those differences leak into the agent loop, each provider
translates its API into these small, shared types. The agent loop only ever
sees `Turn` and `ToolCall`, so swapping models never touches the loop.

This is the "adapter" pattern: one interface, many implementations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ToolCall:
    """The model asking us to run one tool."""

    id: str  # used to match the result back to the request
    name: str
    input: dict


@dataclass
class ToolResult:
    """What we send back after running a tool."""

    call: ToolCall
    content: str
    is_error: bool = False


@dataclass
class Turn:
    """One reply from the model."""

    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    # "tool_use": wants tools run | "end": final answer
    # "max_tokens": cut off      | "refusal": declined
    stop: str = "end"


class Conversation(Protocol):
    """A running chat with a model. Each provider keeps its own message
    history inside, in its own native format."""

    def send(self) -> Turn:
        """Send the history so far and return the model's next reply."""
        ...

    def add_tool_results(self, results: list[ToolResult]) -> None:
        """Append tool results so the next send() includes them."""
        ...


class Provider(Protocol):
    name: str

    def start(self, system: str, task: str, tools: list[dict]) -> Conversation:
        """Begin a new conversation. `tools` use our neutral schema format:
        {"name", "description", "input_schema"}."""
        ...
