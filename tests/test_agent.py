"""Tests for the agent loop, using a fake Claude client so no API calls
(and no cost) are needed."""

from types import SimpleNamespace as NS

from devops_agent.agent import run_agent


class FakeClient:
    """Plays back a scripted list of responses, recording what it was sent."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kwargs):
        # Snapshot the history: the agent keeps appending to the same list.
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)


def tool_use(id, name, input):
    return NS(type="tool_use", id=id, name=name, input=input)


def text(t):
    return NS(type="text", text=t)


def test_loop_runs_tool_then_returns_answer():
    client = FakeClient([
        NS(stop_reason="tool_use", content=[tool_use("t1", "get_run_jobs", {"run_id": 7})]),
        NS(stop_reason="end_turn", content=[text("## Root cause\nbad math")]),
    ])
    seen = []
    answer = run_agent(
        "why?", "sys", tools=[], client=client,
        handlers={"get_run_jobs": lambda run_id: f"jobs for {run_id}"},
        on_tool_call=lambda n, a: seen.append(n),
    )
    assert answer == "## Root cause\nbad math"
    assert seen == ["get_run_jobs"]
    # The second request must carry the tool result back to Claude.
    result = client.calls[1]["messages"][-1]["content"][0]
    assert result["tool_use_id"] == "t1"
    assert result["content"] == "jobs for 7"
    assert result["is_error"] is False


def test_tool_errors_are_reported_not_raised():
    def boom(**_):
        raise RuntimeError("404 Not Found")

    client = FakeClient([
        NS(stop_reason="tool_use", content=[tool_use("t1", "read_file", {"path": "x"})]),
        NS(stop_reason="end_turn", content=[text("done")]),
    ])
    run_agent("q", "sys", tools=[], client=client, handlers={"read_file": boom})
    result = client.calls[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True
    assert "404" in result["content"]
