"""Command-line interface for the Data Science AI Agent."""

from __future__ import annotations

import os

import httpx
import typer
from rich.console import Console
from rich.table import Table

from ds_agent import __version__
from ds_agent.config import (
    DATA_RAW_DIR,
    EVAL_TASKS_DIR,
    get_agent_model_slug,
    get_judge_model_slug,
    get_langfuse_config,
    load_env,
)
from ds_agent.eval_tasks import load_eval_tasks

app = typer.Typer(
    name="ds-agent",
    help="CLI for the Olist Data Science AI Agent and evaluation workspace.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def version() -> None:
    """Print the ds-agent package version."""
    console.print(f"ds-agent {__version__}")


@app.command()
def doctor() -> None:
    """Check local environment, OpenRouter config, Langfuse health, and dataset files."""
    env_file = load_env()
    langfuse_cfg = get_langfuse_config()
    openrouter_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    openrouter_ok = bool(openrouter_key and openrouter_key != "sk-or-replace-me")

    langfuse_status = "unreachable (run `docker compose up -d`)"
    health_url = f"{langfuse_cfg['base_url'].rstrip('/')}/api/public/health"
    try:
        resp = httpx.get(health_url, timeout=2.0)
        if resp.status_code == 200:
            langfuse_status = f"healthy ({langfuse_cfg['base_url']})"
        else:
            langfuse_status = f"HTTP {resp.status_code} ({health_url})"
    except httpx.HTTPError:
        pass

    csv_count = len(list(DATA_RAW_DIR.glob("*.csv"))) if DATA_RAW_DIR.exists() else 0
    eval_tasks = load_eval_tasks(EVAL_TASKS_DIR)
    eval_summary = (
        f"{len(eval_tasks)} loaded"
        if eval_tasks
        else "0 tasks (add under data/eval_tasks/)"
    )

    table = Table(title="ds-agent doctor", show_header=True)
    table.add_column("Check", style="bold")
    table.add_column("Status")

    table.add_row(".env file", str(env_file) if env_file else "missing (copy .env.example -> .env)")
    table.add_row("OPENROUTER_API_KEY", "configured" if openrouter_ok else "missing / placeholder")
    table.add_row("Student model", get_agent_model_slug())
    table.add_row("Judge model", get_judge_model_slug())
    table.add_row("Langfuse URL", langfuse_status)
    table.add_row(
        "Langfuse keys",
        "configured"
        if (langfuse_cfg["public_key"] and langfuse_cfg["secret_key"])
        else "missing",
    )
    table.add_row("Olist CSVs (data/raw)", f"{csv_count}/9 present")
    table.add_row("Eval tasks (data/eval_tasks)", eval_summary)

    console.print(table)


@app.command()
def ask(
    question: str = typer.Argument(..., help="Data science question to run against the Olist dataset."),
) -> None:
    """Run the Data Science Agent from the CLI."""
    console.print(
        f"[yellow]Agent execution is not implemented yet.[/yellow]\n"
        f"Received question: {question}"
    )
    raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
