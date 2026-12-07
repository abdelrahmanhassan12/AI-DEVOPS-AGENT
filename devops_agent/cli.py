"""Command-line entry point.

Usage:
    devops-agent ci owner/repo                     # latest failed run, local Ollama model
    devops-agent ci owner/repo --run 12345         # a specific run
    devops-agent ci owner/repo --provider claude   # use Claude instead
"""

from __future__ import annotations

import argparse
import sys

from .agent import run_agent
from .providers import PROVIDERS, get_provider
from .prompts import CI_SYSTEM
from .tools.github_tools import TOOLS, GitHubClient


def _show_tool_call(name: str, args: dict) -> None:
    # Printing each tool call lets you watch the agent "think out loud".
    pretty = ", ".join(f"{k}={v}" for k, v in args.items())
    print(f"  -> {name}({pretty})", file=sys.stderr)


def cmd_ci(args: argparse.Namespace) -> None:
    gh = GitHubClient(args.repo)
    handlers = {
        "list_failed_runs": gh.list_failed_runs,
        "get_run_jobs": gh.get_run_jobs,
        "get_job_logs": gh.get_job_logs,
        "read_file": gh.read_file,
    }
    if args.run:
        task = f"Explain why workflow run {args.run} in {args.repo} failed."
    else:
        task = f"Find the most recent failed workflow run in {args.repo} and explain why it failed."

    provider = get_provider(args.provider, args.model)
    print(f"Investigating {args.repo} with {provider.name} ({provider.model})...", file=sys.stderr)
    report = run_agent(task, CI_SYSTEM, TOOLS, handlers, provider, on_tool_call=_show_tool_call)
    print("\n" + report)


def main() -> None:
    parser = argparse.ArgumentParser(prog="devops-agent")
    sub = parser.add_subparsers(dest="command", required=True)

    ci = sub.add_parser("ci", help="Explain a failed GitHub Actions run")
    ci.add_argument("repo", help="owner/name of the GitHub repository")
    ci.add_argument("--run", type=int, help="Workflow run id (default: latest failure)")
    ci.add_argument(
        "--provider", choices=PROVIDERS,
        help="Model provider (default: $DEVOPS_AGENT_PROVIDER or ollama)",
    )
    ci.add_argument("--model", help="Model name (default depends on the provider)")
    ci.set_defaults(func=cmd_ci)

    args = parser.parse_args()
    try:
        args.func(args)
    except RuntimeError as exc:  # friendly message for setup problems
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
