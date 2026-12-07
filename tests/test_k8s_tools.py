"""Tests for the Kubernetes tools. A fake runner records the kubectl
arguments instead of running them, so no cluster is needed."""

import pytest

from devops_agent.tools.k8s_tools import KubeTools, handlers_for


def make(context=None):
    calls = []
    kube = KubeTools("demo", context=context, runner=lambda args: calls.append(args) or "ok")
    return kube, calls


def test_get_pods_is_namespaced():
    kube, calls = make()
    kube.get_resources("pods")
    assert calls == [["--namespace", "demo", "get", "pods", "-o", "wide"]]


def test_context_is_passed_and_nodes_are_not_namespaced():
    kube, calls = make(context="kind-devops-lab")
    kube.get_resources("nodes")
    assert calls == [["--context", "kind-devops-lab", "get", "nodes", "-o", "wide"]]


def test_previous_logs():
    kube, calls = make()
    kube.pod_logs("api-123", previous=True, tail_lines=50)
    assert calls == [["--namespace", "demo", "logs", "api-123", "--tail=50", "--previous"]]


@pytest.mark.parametrize("bad", ["--all-namespaces", "web; rm -rf /", "Web", "", "a b"])
def test_names_that_look_like_flags_or_commands_are_rejected(bad):
    kube, calls = make()
    with pytest.raises(ValueError):
        kube.describe("pods", bad)
    assert calls == []  # kubectl was never called


def test_secrets_are_not_allowed():
    kube, calls = make()
    with pytest.raises(ValueError):
        kube.get_resources("secrets")
    assert calls == []


def test_context_cannot_be_a_flag():
    with pytest.raises(ValueError):
        KubeTools("demo", context="--kubeconfig=/tmp/x")


def test_every_tool_has_a_handler():
    from devops_agent.tools.k8s_tools import TOOLS

    kube, _ = make()
    assert {t["name"] for t in TOOLS} == set(handlers_for(kube))
