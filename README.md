# Data Science AI Agent

A disciplined, evaluation-driven Data Science AI Agent built with the **OpenAI Agents SDK**, **self-hosted Langfuse** (OpenTelemetry via OpenInference), **OpenRouter** models, and **`uv` + Python 3.12**, hill-climbed one knob at a time in Jupyter notebooks over the **Olist Brazilian E-Commerce** dataset (9 messy relational CSVs).

See [NOTES.md](NOTES.md) for the PR log, mental models, and pre-implementation hypotheses.

## Stack

- **Environment & CLI:** `uv` + Python `3.12` (`pyproject.toml`, `uv.lock`), `typer` + `rich` (`uv run ds-agent`)
- **Agent SDK:** `openai-agents` (`OpenAIChatCompletionsModel` via OpenRouter)
- **Student LLM:** `nvidia/nemotron-3-super-120b-a12b` via OpenRouter
- **Judge LLM (cross-family):** `deepseek/deepseek-v4.1-flash-1214` via OpenRouter
- **Tracing:** Self-hosted **Langfuse** (`docker-compose.yml`, `http://localhost:3000`) + `openinference-instrumentation-openai-agents`
- **Data Science Runtime:** `pandas`, `duckdb`, `scipy`, `statsmodels`, `scikit-learn`, `matplotlib`, `seaborn`

## Quickstart

```bash
uv sync
cp .env.example .env            # add your OPENROUTER_API_KEY
docker compose up -d            # starts local Langfuse UI at http://localhost:3000
uv run ds-agent doctor          # verify env, Langfuse health, and dataset files
```

`data/raw/` and `storage/` are gitignored and regenerated locally.

## Progress & Notebooks

- [x] PR #1 — `uv` + Python `3.12` workspace, `src/ds_agent/` config & CLI skeleton, self-hosted Langfuse `docker-compose.yml`
- [ ] PR #2 — Reproducible Olist 9-table downloader (`scripts/fetch_olist.py`)
- [ ] PR #3 — Stratified 15–20 task Olist evaluation suite (`data/eval_tasks.json`)
- [ ] PR #4 — `notebooks/01_basic_ds_agent.ipynb` (`baseline_v1` single `run_python` tool)
- [ ] PR #5 — `notebooks/02a_judge_calibration.ipynb` (cross-family DS methodology/groundedness judge calibration)
- [ ] PR #6 — `notebooks/02b_langfuse_tracing_smoke.ipynb` (OpenInference → Langfuse trace & score smoke test)
- [ ] PR #7 — `notebooks/02c_baseline_eval.ipynb` (full `baseline_v1` eval → `results/baseline_v1.json`)
- [ ] PR #8+ — Single-knob hill-climbing (`03` stateful kernel + schema profiler, `04` invariant/leakage guardrails, `05` DuckDB + Python hybrid, `06` multi-agent Planner/Coder/Critic, `07` prompt/model ablations)

## Evaluation Leaderboard (`data/eval_tasks.json`)

| Version | Pass Rate (Det.) | Groundedness | Methodology | Coverage | Avg Turns | Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| *Pending PR #7 (`baseline_v1`)* | — | — | — | — | — | — |
