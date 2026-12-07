"""Tests for the agent loop and the providers. No real model is called:
fakes stand in for Claude and Ollama, so tests are free and fast."""

from types import SimpleNamespace as NS

from devops_agent.agent import run_agent
from devops_agent.providers import ToolCall, Turn
from devops_agent.providers.claude import ClaudeProvider
from devops_agent.providers.ollama import OllamaProvider, to_ollama_tool


# ---- the loop, with a provider-neutral fake ------------------------------

class ScriptedProvider:
    """Replays a list of Turns and records the tool results it receives."""

    name, model = "fake", "fake"

    def __init__(self, turns):
        self.turns, self.results = list(turns), []

    def start(self, system, task, tools):
        return self

    def send(self):
        return self.turns.pop(0)

    def add_tool_results(self, results):
        self.results.append(results)


def test_loop_runs_tool_then_returns_answer():
    p = ScriptedProvider([
        Turn("", [ToolCall("1", "get_run_jobs", {"run_id": 7})], stop="tool_use"),
        Turn("## Root cause\nbad math"),
    ])
    seen = []
    answer = run_agent(
        "why?", "sys", [], {"get_run_jobs": lambda run_id: f"jobs for {run_id}"}, p,
        on_tool_call=lambda n, a: seen.append(n),
    )
    assert answer == "## Root cause\nbad math"
    assert seen == ["get_run_jobs"]
    assert p.results[0][0].content == "jobs for 7"


def test_tool_errors_are_reported_not_raised():
    def boom(**_):
        raise RuntimeError("404 Not Found")

    p = ScriptedProvider([
        Turn("", [ToolCall("1", "read_file", {"path": "x"})], stop="tool_use"),
        Turn("done"),
    ])
    run_agent("q", "sys", [], {"read_file": boom}, p)
    result = p.results[0][0]
    assert result.is_error and "404" in result.content


# ---- Ollama translation, with a fake HTTP session -------------------------

class FakeHTTP:
    def __init__(self, replies):
        self.replies, self.sent = list(replies), []

    def post(self, url, json, timeout):
        self.sent.append({**json, "messages": list(json["messages"])})
        return NS(status_code=200, raise_for_status=lambda: None, json=lambda r=self.replies.pop(0): r)


TOOL = {"name": "get_run_jobs", "description": "d", "input_schema": {"type": "object"}}


def test_ollama_round_trip():
    http = FakeHTTP([
        {"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "get_run_jobs", "arguments": {"run_id": 7}}}]}, "done_reason": "stop"},
        {"message": {"role": "assistant", "content": "final"}, "done_reason": "stop"},
    ])
    p = OllamaProvider(model="qwen3:8b", host="localhost:11434", session=http)
    answer = run_agent("why?", "sys", [TOOL], {"get_run_jobs": lambda run_id: "jobs!"}, p)
    assert answer == "final"
    first = http.sent[0]
    assert first["messages"][0] == {"role": "system", "content": "sys"}
    assert first["tools"] == [to_ollama_tool(TOOL)]
    # The second request carries the tool result back, matched by tool name.
    assert http.sent[1]["messages"][-1] == {"role": "tool", "tool_name": "get_run_jobs", "content": "jobs!"}


# ---- Claude translation, with a fake Anthropic client ---------------------

def test_claude_round_trip():
    replies = [
        NS(stop_reason="tool_use", content=[NS(type="tool_use", id="t1", name="get_run_jobs", input={"run_id": 7})]),
        NS(stop_reason="end_turn", content=[NS(type="text", text="final")]),
    ]
    sent = []

    def create(**kw):
        sent.append(list(kw["messages"]))
        return replies.pop(0)

    client = NS(beta=NS(messages=NS(create=create)))
    p = ClaudeProvider(model="claude-opus-5-5", client=client)
    answer = run_agent("why?", "sys", [TOOL], {"get_run_jobs": lambda run_id: "jobs!"}, p)
    assert answer == "final"
    result = sent[1][-1]["content"][0]
    assert result["tool_use_id"] == "t1" and result["content"] == "jobs!"


# ---- Gemini translation, with a fake google-genai client ------------------

def test_gemini_round_trip():
    from google.genai import types

    from devops_agent.providers.gemini import GeminiProvider

    def reply(parts):
        content = types.Content(role="model", parts=parts)
        return types.GenerateContentResponse(
            candidates=[types.Candidate(content=content, finish_reason=types.FinishReason.STOP)]
        )

    replies = [
        reply([types.Part(function_call=types.FunctionCall(name="get_run_jobs", args={"run_id": 7}))]),
        reply([types.Part.from_text(text="final")]),
    ]
    sent = []

    def generate_content(model, contents, config):
        sent.append(list(contents))
        return replies.pop(0)

    client = NS(models=NS(generate_content=generate_content))
    p = GeminiProvider(model="gemini-3.8-flash", client=client)
    answer = run_agent("why?", "sys", [TOOL], {"get_run_jobs": lambda run_id: "jobs!"}, p)
    assert answer == "final"
    last = sent[1][-1]
    assert last.role == "user"  # Gemini rejects role "tool"
    fr = last.parts[0].function_response
    assert fr.name == "get_run_jobs" and fr.response == {"result": "jobs!"}
    # The model's own tool-call turn must be sent back unchanged.
    assert sent[1][1].parts[0].function_call.name == "get_run_jobs"
