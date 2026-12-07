# AI DevOps Agent

A learning project: an AI agent that reads logs, explains CI/CD failures,
diagnoses Kubernetes problems, suggests fixes, and (later) opens a pull
request only after you review and approve it.

## Roadmap

| Milestone | What the agent can do | Can it change things? |
|---|---|---|
| **1. CI explainer** (this) | Find a failed GitHub Actions run, read its logs and files, explain the root cause, suggest a fix | No, read-only |
| 2. Kubernetes doctor | Run read-only `kubectl` (get, describe, logs, events) on a local `kind` cluster and diagnose broken pods | No, read-only |
| 3. Approved PRs | Turn a suggested fix into a branch and PR, only after you type "yes" | Yes, behind an approval gate |

## How it works

```
 you ──► CLI ──► agent loop ◄──► Claude (Anthropic API)
                     │
                     ▼
              tools (Python functions)
              └─ GitHub: list_failed_runs, get_run_jobs, get_job_logs, read_file
```

An **agent** is just a loop around a model that can call tools:

1. We send Claude the task, a system prompt, and a list of tool *schemas*.
2. Claude answers with either text (done) or `tool_use` blocks
   ("call `get_job_logs` with `job_id=42`").
3. Our code runs the tool and sends back a `tool_result`.
4. Repeat until Claude writes its final report.

Claude decides *what* to look at. Our code decides *what is allowed*. That
split is the main safety idea of the whole project.

## Code tour

| File | What it does |
|---|---|
| `devops_agent/agent.py` | The agent loop (read this first) |
| `devops_agent/tools/github_tools.py` | GitHub tools: schemas Claude sees + the Python that runs them |
| `devops_agent/prompts.py` | System prompt: the agent's job and report format |
| `devops_agent/cli.py` | The `devops-agent` command |
| `demo/` + `.github/workflows/demo-tests.yml` | A deliberately buggy app whose CI fails, so the agent has something to diagnose |
| `tests/` | Tests for the loop using a fake Claude (free, no API calls) |

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Anthropic credentials: browser sign-in (no key to manage)...
ant auth login
# ...or an API key from https://console.anthropic.com
export ANTHROPIC_API_KEY=...

# GitHub: a fine-grained token with read access to "Actions" and "Contents"
# on this repo (https://github.com/settings/personal-access-tokens/new)
export GITHUB_TOKEN=...
```

## Try it

The demo workflow fails on every push (on purpose). After pushing:

```bash
devops-agent ci <owner>/ai-devops-agent
```

You will see each tool call as it happens, then a report with the root cause
and a suggested diff.

Run the offline tests with `pytest tests`.

## Settings

- Model: `claude-opus-5-5` by default. Override with `DEVOPS_AGENT_MODEL`,
  e.g. `claude-sonnet-5-5` for lower cost.
