"""Kubernetes tools the agent can call.

Each tool runs a `kubectl` command on YOUR computer, against whichever
cluster your kubeconfig points at (for us: a local `kind` cluster).

Safety is enforced here, in our code, not by trusting the model:
  * Only read-only verbs are possible: get, describe, logs. The verb is
    fixed by each tool; the model only fills in names.
  * Names are checked against a strict pattern, so the model can't sneak
    extra flags (like `--all-namespaces` or `-o go-template=...`) in.
  * We call kubectl with an argument list, never through a shell, so
    characters like `;` or `|` can't start other commands.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Callable

# Kubernetes names: lowercase letters, digits, '-' and '.', max 253 chars.
NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")
# Resource kinds we allow the agent to look at. Secrets are left out on
# purpose: the agent has no reason to read passwords.
ALLOWED_KINDS = {
    "pods", "deployments", "replicasets", "statefulsets", "daemonsets",
    "services", "endpoints", "ingresses", "configmaps", "nodes",
    "persistentvolumeclaims", "persistentvolumes", "jobs", "cronjobs",
    "namespaces", "events",
}
# kubeconfig context names are freer (e.g. "kind-devops-lab", cloud ARNs),
# but must never start with "-" so they can't be read as a flag.
CONTEXT_RE = re.compile(r"^[A-Za-z0-9_.:@/][A-Za-z0-9_.:@/-]*$")
MAX_OUTPUT_CHARS = 20_000  # keep tool results a reasonable size for the model


def _check_name(value: str, what: str) -> str:
    if not NAME_RE.match(value or ""):
        raise ValueError(f"Invalid {what} '{value}'")
    return value


def _check_kind(kind: str) -> str:
    kind = (kind or "").lower()
    if kind not in ALLOWED_KINDS:
        raise ValueError(f"Kind '{kind}' is not allowed. Allowed: {', '.join(sorted(ALLOWED_KINDS))}")
    return kind


def run_kubectl(args: list[str]) -> str:
    """Run kubectl and return its output (stdout, or stderr on failure)."""
    if shutil.which("kubectl") is None:
        raise RuntimeError("kubectl is not installed or not on your PATH.")
    proc = subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=60)
    out = proc.stdout if proc.returncode == 0 else f"kubectl error: {proc.stderr.strip()}"
    if len(out) > MAX_OUTPUT_CHARS:
        out = out[:MAX_OUTPUT_CHARS] + f"\n[output truncated at {MAX_OUTPUT_CHARS} characters]"
    return out or "(no output)"


class KubeTools:
    def __init__(self, namespace: str, context: str | None = None, runner: Callable[[list[str]], str] = run_kubectl):
        self.namespace = _check_name(namespace, "namespace")
        if context and not CONTEXT_RE.match(context):
            raise ValueError(f"Invalid context '{context}'")
        self.context = context
        self.run = runner  # swappable so tests don't need a real cluster

    def _kubectl(self, *args: str, namespaced: bool = True) -> str:
        base = ["--context", self.context] if self.context else []
        if namespaced:
            base += ["--namespace", self.namespace]
        return self.run([*base, *args])

    # ---- the actual tools -------------------------------------------------

    def get_resources(self, kind: str, name: str | None = None) -> str:
        args = ["get", _check_kind(kind)]
        if name:
            args.append(_check_name(name, "name"))
        args += ["-o", "wide"]
        return self._kubectl(*args, namespaced=kind.lower() not in {"nodes", "namespaces", "persistentvolumes"})

    def describe(self, kind: str, name: str) -> str:
        kind = _check_kind(kind)
        return self._kubectl("describe", kind, _check_name(name, "name"),
                             namespaced=kind not in {"nodes", "namespaces", "persistentvolumes"})

    def pod_logs(self, pod: str, container: str | None = None, previous: bool = False, tail_lines: int = 100) -> str:
        args = ["logs", _check_name(pod, "pod"), f"--tail={max(1, min(int(tail_lines), 2000))}"]
        if container:
            args += ["--container", _check_name(container, "container")]
        if previous:
            args.append("--previous")  # logs of the last crashed run
        return self._kubectl(*args)

    def get_events(self) -> str:
        return self._kubectl("get", "events", "--sort-by=.lastTimestamp")


def _schema(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOLS = [
    {
        "name": "get_resources",
        "description": (
            "Run `kubectl get <kind> [name] -o wide` in the target namespace. Use it first to "
            "see what exists and its status (e.g. pods, deployments, services, endpoints)."
        ),
        "input_schema": _schema(
            {
                "kind": {"type": "string", "enum": sorted(ALLOWED_KINDS)},
                "name": {"type": "string", "description": "Optional: one resource's name."},
            },
            ["kind"],
        ),
    },
    {
        "name": "describe",
        "description": (
            "Run `kubectl describe <kind> <name>`. Shows configuration, conditions and recent "
            "events for one resource: the best place to see WHY a pod isn't running."
        ),
        "input_schema": _schema(
            {"kind": {"type": "string", "enum": sorted(ALLOWED_KINDS)}, "name": {"type": "string"}},
            ["kind", "name"],
        ),
    },
    {
        "name": "pod_logs",
        "description": (
            "Get a pod's container logs. For a pod in CrashLoopBackOff, set previous=true to "
            "see the output of the run that crashed."
        ),
        "input_schema": _schema(
            {
                "pod": {"type": "string"},
                "container": {"type": "string", "description": "Only needed for multi-container pods."},
                "previous": {"type": "boolean"},
                "tail_lines": {"type": "integer", "description": "Lines from the end (default 100)."},
            },
            ["pod"],
        ),
    },
    {
        "name": "get_events",
        "description": "List recent events in the namespace, oldest first (scheduling, image pulls, crashes, kills).",
        "input_schema": _schema({}, []),
    },
]


def handlers_for(kube: KubeTools) -> dict[str, Callable[..., str]]:
    return {
        "get_resources": kube.get_resources,
        "describe": kube.describe,
        "pod_logs": kube.pod_logs,
        "get_events": kube.get_events,
    }
