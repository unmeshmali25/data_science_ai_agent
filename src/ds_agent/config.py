"""Environment, OpenRouter model clients, and Langfuse OTEL tracing helpers.

Designed with zero import-time side effects so notebooks, CLI commands, and
eval harnesses can load configuration explicitly and deterministically.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from agents import OpenAIChatCompletionsModel, set_trace_processors, set_tracing_disabled
from dotenv import load_dotenv
from openai import AsyncOpenAI, OpenAI

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATA_RAW_DIR = DATA_DIR / "raw"
EVAL_TASKS_PATH = DATA_DIR / "eval_tasks.json"
RESULTS_DIR = PROJECT_ROOT / "results"
STORAGE_DIR = PROJECT_ROOT / "storage"

DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_AGENT_MODEL = "nvidia/nemotron-3-super-120b-a12b"
DEFAULT_JUDGE_MODEL = "deepseek/deepseek-v4.1-flash-1214"
DEFAULT_LANGFUSE_BASE_URL = "http://localhost:3000"

_INSTRUMENTED = False


def load_env(env_path: str | Path | None = None) -> Path | None:
    """Load environment variables strictly from this project's .env (or env_path).

    Does not walk up parent directories so sibling/parent .env files cannot leak in.
    """
    target = Path(env_path) if env_path is not None else PROJECT_ROOT / ".env"
    if target.exists():
        load_dotenv(target, override=True)
        return target
    return None


def get_openrouter_api_key() -> str:
    """Return OPENROUTER_API_KEY or raise a clear configuration error."""
    load_env()
    api_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    if not api_key or api_key == "sk-or-replace-me":
        raise RuntimeError(
            "OPENROUTER_API_KEY is missing or still set to the placeholder value. "
            "Copy .env.example to .env and add your OpenRouter key."
        )
    return api_key


def get_openrouter_base_url() -> str:
    """Return the OpenRouter OpenAI-compatible API base URL."""
    load_env()
    return (os.getenv("OPENROUTER_BASE_URL") or DEFAULT_OPENROUTER_BASE_URL).strip()


def get_agent_model_slug(model: str | None = None) -> str:
    """Resolve the configured student/agent model slug."""
    load_env()
    return (model or os.getenv("DS_AGENT_MODEL") or DEFAULT_AGENT_MODEL).strip()


def get_judge_model_slug(model: str | None = None) -> str:
    """Resolve the configured cross-family evaluator judge model slug."""
    load_env()
    return (model or os.getenv("DS_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL).strip()


def get_openrouter_async_client(timeout: float = 120.0) -> AsyncOpenAI:
    """Create an AsyncOpenAI client pointed at OpenRouter."""
    return AsyncOpenAI(
        api_key=get_openrouter_api_key(),
        base_url=get_openrouter_base_url(),
        timeout=timeout,
    )


def get_openrouter_sync_client(timeout: float = 120.0) -> OpenAI:
    """Create a sync OpenAI client pointed at OpenRouter (used by judges/scripts)."""
    return OpenAI(
        api_key=get_openrouter_api_key(),
        base_url=get_openrouter_base_url(),
        timeout=timeout,
    )


def get_agent_model(
    model: str | None = None,
    *,
    disable_openai_cloud_export: bool = True,
) -> OpenAIChatCompletionsModel:
    """Build an OpenAI Agents SDK ChatCompletions model backed by OpenRouter.

    When Langfuse instrumentation is not active yet, clears OpenAI's default cloud
    trace processor so runs don't attempt to export traces to OpenAI with an
    OpenRouter key. If Langfuse tracing is active, leaves the OpenInference
    exclusive processor intact.
    """
    if disable_openai_cloud_export and not _INSTRUMENTED:
        set_trace_processors([])
    return OpenAIChatCompletionsModel(
        model=get_agent_model_slug(model),
        openai_client=get_openrouter_async_client(),
    )


def get_langfuse_config() -> dict[str, str]:
    """Read Langfuse connection settings from the environment."""
    load_env()
    base_url = (
        os.getenv("LANGFUSE_BASE_URL")
        or os.getenv("LANGFUSE_HOST")
        or DEFAULT_LANGFUSE_BASE_URL
    ).strip()
    return {
        "base_url": base_url,
        "public_key": (os.getenv("LANGFUSE_PUBLIC_KEY") or "").strip(),
        "secret_key": (os.getenv("LANGFUSE_SECRET_KEY") or "").strip(),
    }


def configure_langfuse_tracing() -> Any:
    """Initialize the Langfuse client and attach OpenInference for OpenAI Agents SDK.

    Safe to call multiple times; OpenAIAgentsInstrumentor is attached once per process.
    """
    global _INSTRUMENTED

    cfg = get_langfuse_config()
    if not cfg["public_key"] or not cfg["secret_key"]:
        raise RuntimeError(
            "LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY must be set in .env "
            "before enabling Langfuse tracing."
        )

    # Ensure Langfuse SDK sees LANGFUSE_BASE_URL consistently.
    os.environ["LANGFUSE_BASE_URL"] = cfg["base_url"]
    os.environ["LANGFUSE_HOST"] = cfg["base_url"]

    from langfuse import get_client
    from openinference.instrumentation.openai_agents import OpenAIAgentsInstrumentor

    # Re-enable tracing if previously disabled; OpenAIAgentsInstrumentor's
    # exclusive_processor=True replaces OpenAI's default cloud exporter so spans
    # route exclusively through OTEL -> local Langfuse.
    set_tracing_disabled(False)
    client = get_client()

    if not _INSTRUMENTED:
        OpenAIAgentsInstrumentor().instrument(exclusive_processor=True)
        _INSTRUMENTED = True

    return client
