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
cp .env.example .env                      # add your OPENROUTER_API_KEY
uv run python scripts/fetch_olist.py      # downloads & verifies all 9 Olist CSVs into data/raw/
docker compose up -d                      # starts local Langfuse UI at http://localhost:3000
uv run ds-agent doctor                    # verify env, Langfuse health, and dataset files
```

`data/raw/` and `storage/` are gitignored and regenerated locally.

## Evaluation Leaderboard (`data/eval_tasks.json`)

| Version | Pass Rate (Det.) | Groundedness | Methodology | Coverage | Avg Turns | Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| *Pending baseline eval* | — | — | — | — | — | — |
