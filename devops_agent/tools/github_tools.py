"""GitHub tools the agent can call.

Each tool has two halves:
  1. A *schema* (TOOLS list below) that we send to Claude, so it knows the
     tool exists, what it does, and what arguments it takes.
  2. A *Python function* that actually does the work when Claude asks for it.

Claude never touches GitHub directly. It only says "please call get_job_logs
with job_id=123", and our code decides whether and how to do that. Every tool
here is READ-ONLY, so the agent cannot change anything in Milestone 1.
"""

from __future__ import annotations

import os

import requests

API = "https://api.github.com"


class GitHubClient:
    """A tiny wrapper around the GitHub REST API for one repository."""

    def __init__(self, repo: str, token: str | None = None):
        self.repo = repo  # "owner/name"
        token = token or os.environ.get("GITHUB_TOKEN")
        if not token:
            raise RuntimeError("Set GITHUB_TOKEN so the agent can read your workflow runs.")
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )

    def _get(self, path: str, **kwargs) -> requests.Response:
        resp = self.session.get(f"{API}/repos/{self.repo}/{path}", timeout=30, **kwargs)
        resp.raise_for_status()
        return resp

    # ---- the actual tools -------------------------------------------------

    def list_failed_runs(self, limit: int = 5) -> str:
        runs = self._get(
            "actions/runs", params={"status": "failure", "per_page": limit}
        ).json()["workflow_runs"]
        if not runs:
            return "No failed workflow runs found."
        lines = [
            f"run_id={r['id']} workflow='{r['name']}' branch={r['head_branch']} "
            f"commit={r['head_sha'][:7]} created={r['created_at']}"
            for r in runs
        ]
        return "\n".join(lines)

    def get_run_jobs(self, run_id: int) -> str:
        jobs = self._get(f"actions/runs/{run_id}/jobs").json()["jobs"]
        out = []
        for job in jobs:
            out.append(f"job_id={job['id']} name='{job['name']}' conclusion={job['conclusion']}")
            for step in job.get("steps", []):
                out.append(f"    step {step['number']}: '{step['name']}' -> {step['conclusion']}")
        return "\n".join(out) or "This run has no jobs."

    def get_job_logs(self, job_id: int, tail_lines: int = 200) -> str:
        # Logs can be tens of thousands of lines. The error is almost always
        # near the end, so we return the tail and tell Claude how much it
        # is seeing. It can ask again with a bigger tail_lines if needed.
        text = self._get(f"actions/jobs/{job_id}/logs").text
        lines = text.splitlines()
        shown = lines[-tail_lines:]
        header = f"[showing last {len(shown)} of {len(lines)} log lines]\n"
        return header + "\n".join(shown)

    def read_file(self, path: str, ref: str | None = None) -> str:
        params = {"ref": ref} if ref else {}
        resp = self._get(
            f"contents/{path}",
            params=params,
            headers={"Accept": "application/vnd.github.raw+json"},
        )
        return resp.text


# The schemas Claude sees. Good descriptions matter: they are how Claude
# decides which tool to use and when.
TOOLS = [
    {
        "name": "list_failed_runs",
        "description": "List the most recent failed GitHub Actions workflow runs in the repository.",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "How many runs to list (default 5)."}
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_run_jobs",
        "description": "List the jobs and steps of one workflow run, with which ones failed.",
        "input_schema": {
            "type": "object",
            "properties": {"run_id": {"type": "integer"}},
            "required": ["run_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_job_logs",
        "description": (
            "Fetch the end of a job's log output. Start with the default tail; "
            "ask for more lines only if the error's cause is not visible."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "integer"},
                "tail_lines": {"type": "integer", "description": "Lines from the end (default 200)."},
            },
            "required": ["job_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_file",
        "description": (
            "Read a file from the repository, e.g. a workflow YAML, a test, or source code "
            "mentioned in the logs. Use ref to read it at the failing commit."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path from the repo root."},
                "ref": {"type": "string", "description": "Branch, tag or commit SHA."},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
]
