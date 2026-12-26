# Project Notes

Brief log of each PR, mental models, and pre-implementation hypotheses. Updated with every PR.

## PR #1 — `chore/uv-and-langfuse-setup`
- Initialized `uv` + Python `3.12` project (`pyproject.toml`, `.python-version`, `.gitignore`, `.env.example`) with an editable `src/ds_agent/` layout so Jupyter notebooks and the `ds-agent` CLI import the exact same agent/eval code with zero path hacks.
- Pinned OpenRouter defaults matching our RAG repo discipline: `nvidia/nemotron-3-super-120b-a12b` (student agent) and `deepseek/deepseek-v4.1-flash-1214` (cross-family judge).
- Added a localhost-bound self-hosted **Langfuse v4** `docker-compose.yml` (`langfuse-web`, `langfuse-worker`, `postgres`, `clickhouse`, `redis`, `minio`) with headless `LANGFUSE_INIT_*` bootstrap env vars in `.env.example` so local project keys work out of the box on first boot.
- Added `src/ds_agent/config.py` (zero import-time side effects, `load_dotenv(..., override=True)`, `OpenAIChatCompletionsModel` backed by OpenRouter, and idempotent `OpenAIAgentsInstrumentor` → Langfuse wiring) plus `ds-agent doctor` CLI diagnostics.
- **Mental model (OpenAI Agents SDK + OpenRouter + Local Langfuse):**
  - **OpenAI Agents SDK** defaults to OpenAI's Responses API and OpenAI's cloud tracing processor (`OPENAI_API_KEY`). When using OpenRouter, we wrap `AsyncOpenAI(base_url="https://openrouter.ai/api/v1")` inside `OpenAIChatCompletionsModel`.
  - **Subtle tracing pitfall verified in `openai-agents==0.30.0`:** Calling `set_tracing_disabled(True)` shuts off *all* trace processors globally—including OpenInference! Instead, when Langfuse is off we clear processors via `set_trace_processors([])`, and when Langfuse is enabled we call `set_tracing_disabled(False)` + `OpenAIAgentsInstrumentor().instrument(exclusive_processor=True)` which *replaces* OpenAI's default cloud exporter so 100% of spans route solely to local Langfuse.
  - **OpenInference (`OpenAIAgentsInstrumentor`) + Langfuse** attaches at the OpenTelemetry layer, capturing nested agent turns, tool calls, code inputs/outputs, handoffs, token counts, and latency directly to `http://localhost:3000` (local ClickHouse + Postgres + MinIO).
  - **Flight recorder vs. git-tracked leaderboard:** Langfuse holds full interactive multi-turn traces for debugging; `results/<version>.json` stores compact, deterministic eval snapshots committed to git for side-by-side comparison across PRs.
