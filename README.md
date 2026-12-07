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
 you ──► CLI ──► agent loop ◄──► provider ──► Ollama (free, local) | Gemini (free tier) | Claude (paid)
                     │
                     ▼
              tools (Python functions)
              └─ GitHub: list_failed_runs, get_run_jobs, get_job_logs, read_file
```

The loop talks to the model through a small **provider** interface
(`devops_agent/providers/base.py`). Each provider translates its API's format
into shared `Turn` / `ToolCall` types, so the model is a setting, not a rewrite.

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
| `devops_agent/providers/` | One adapter per model API: `ollama.py`, `gemini.py`, `claude.py`, and the shared shape in `base.py` |
| `devops_agent/tools/github_tools.py` | GitHub tools: schemas Claude sees + the Python that runs them |
| `devops_agent/prompts.py` | System prompt: the agent's job and report format |
| `devops_agent/cli.py` | The `devops-agent` command |
| `demo/` + `.github/workflows/demo-tests.yml` | A deliberately buggy app whose CI fails, so the agent has something to diagnose |
| `tests/` | Tests for the loop using a fake Claude (free, no API calls) |

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# GitHub: a fine-grained token with read access to "Actions" and "Contents"
# on this repo (https://github.com/settings/personal-access-tokens/new)
export GITHUB_TOKEN=...        # PowerShell: $env:GITHUB_TOKEN = "..."
```

### Pick a model

**Free: Ollama (default).** Install from https://ollama.com/download, then:

```bash
ollama pull qwen3:8b   # about 5 GB download; needs ~8 GB of free RAM
```

Ollama runs in the background on `http://localhost:11434`. Short on RAM?
Try `--model qwen3:4b`. Small local models are less reliable on long
investigations than Claude, so treat their answers as a first draft.

**Free tier: Gemini.** Create a key at https://aistudio.google.com/apikey,
then set it in your shell (never in a file you commit, never in a chat):

```powershell
$env:GEMINI_API_KEY = "..."      # this terminal only
```

and add `--provider gemini`. Free-tier rate limits apply; see Google's
rate limits page if you hit "429 Resource exhausted".

**Paid: Claude.** Strongest results. Sign in with `ant auth login` or set
`ANTHROPIC_API_KEY`, then add `--provider claude`.

## Try it

The demo workflow fails on every push (on purpose). After pushing:

```bash
devops-agent ci <owner>/ai-devops-agent                    # Ollama, free
devops-agent ci <owner>/ai-devops-agent --provider gemini  # Gemini free tier
devops-agent ci <owner>/ai-devops-agent --provider claude  # Claude
```

You will see each tool call as it happens, then a report with the root cause
and a suggested diff.

Run the offline tests with `pytest tests`.

## Settings

| Setting | Flag | Env var | Default |
|---|---|---|---|
| Provider | `--provider` | `DEVOPS_AGENT_PROVIDER` | `ollama` |
| Model | `--model` | `DEVOPS_AGENT_MODEL` | `qwen3:8b` (Ollama), `gemini-3.8-flash` (Gemini), `claude-opus-5-5` (Claude) |
| Ollama address | | `OLLAMA_HOST` | `http://localhost:11434` |
