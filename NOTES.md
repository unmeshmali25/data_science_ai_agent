# Project Notes

Brief log of each PR, mental models, and pre-implementation hypotheses. Updated with every PR.

## Initial Setup (`main`) — `chore/uv-and-langfuse-setup`
- Initialized `uv` + Python `3.12` project (`pyproject.toml`, `.python-version`, `.gitignore`, `.env.example`) with an editable `src/ds_agent/` layout so Jupyter notebooks and the `ds-agent` CLI import the exact same agent/eval code with zero path hacks.
- Pinned OpenRouter defaults matching our RAG repo discipline: `nvidia/nemotron-3-super-120b-a12b` (student agent) and `deepseek/deepseek-v4.1-flash-1214` (cross-family judge).
- Added a localhost-bound self-hosted **Langfuse v4** `docker-compose.yml` (`langfuse-web`, `langfuse-worker`, `postgres`, `clickhouse`, `redis`, `minio`) with headless `LANGFUSE_INIT_*` bootstrap env vars in `.env.example` so local project keys work out of the box on first boot.
- Added `src/ds_agent/config.py` (zero import-time side effects, `load_dotenv(..., override=True)`, `OpenAIChatCompletionsModel` backed by OpenRouter, and idempotent `OpenAIAgentsInstrumentor` → Langfuse wiring) plus `ds-agent doctor` CLI diagnostics.
- **Mental model (OpenAI Agents SDK + OpenRouter + Local Langfuse):**
  - **OpenAI Agents SDK** defaults to OpenAI's Responses API and OpenAI's cloud tracing processor (`OPENAI_API_KEY`). When using OpenRouter, we wrap `AsyncOpenAI(base_url="https://openrouter.ai/api/v1")` inside `OpenAIChatCompletionsModel`.
  - **Subtle tracing pitfall verified in `openai-agents==0.30.0`:** Calling `set_tracing_disabled(True)` shuts off *all* trace processors globally—including OpenInference! Instead, when Langfuse is off we clear processors via `set_trace_processors([])`, and when Langfuse is enabled we call `set_tracing_disabled(False)` + `OpenAIAgentsInstrumentor().instrument(exclusive_processor=True)` which *replaces* OpenAI's default cloud exporter so 100% of spans route solely to local Langfuse.
  - **OpenInference (`OpenAIAgentsInstrumentor`) + Langfuse** attaches at the OpenTelemetry layer, capturing nested agent turns, tool calls, code inputs/outputs, handoffs, token counts, and latency directly to `http://localhost:3000` (local ClickHouse + Postgres + MinIO).
  - **Flight recorder vs. git-tracked leaderboard:** Langfuse holds full interactive multi-turn traces for debugging; `results/<version>.json` stores compact, deterministic eval snapshots committed to git for side-by-side comparison across PRs.

## PR #1 — `feat/fetch-olist-dataset`
- Added `scripts/fetch_olist.py` (`--force`, `--verify-only`, `--base-url`, atomic write via temp file + `os.replace`, CSV header & non-LFS/HTML checks, pinned SHA-256 checksums, commit-pinned official `olist/work-at-olist-data@d9e4980` source) downloading all 9 Olist CSVs (`1,550,922` rows, `~119.36 MB`) into gitignored `data/raw/`.
- **PR #1 follow-up hardening (`fix/olist-fetcher-mirror-and-validation`):** Pinned `olist/work-at-olist-data` to immutable commit SHA `d9e49802f3e92d09ee94ab9ccc5e457f207a8959` instead of mutable `master`, removed the byte-mismatched Hugging Face fallback (whose CSV quoting differed on 4+ tables and could never pass pinned SHA-256 validation), guarded `parse_header`/`is_valid_csv`/`download_table` against `UnicodeDecodeError`/`csv.Error`, made `--force` and `--verify-only` mutually exclusive, and added download-time checksum-mismatch & corrupt-UTF-8 fallback tests.
- **Verified Olist schema & real-world DS traps profiled via DuckDB:**
  - **Orders (`99,441` rows, `2016-09-04` to `2018-10-17`):** `96,478` delivered, `1,107` shipped, `625` canceled, `609` unavailable, `314` invoiced, `301` processing, `5` created, `2` approved.
  - **Customer identity trap:** `99,441` distinct `customer_id`s (1 per order) vs. **`96,096`** distinct `customer_unique_id`s — naive repeat-purchase queries on `customer_id` return `0%`.
  - **Many-to-many join fan-out:** `order_items` (`112,650` rows) × `order_payments` (`103,886` rows) has **`275` orders with both >1 item and >1 payment** (plus thousands of 1:N rows), so naive three-way joins silently inflate GMV and payment totals.
  - **Geolocation explosion:** `1,000,163` rows across only **`19,015`** distinct zip prefixes (~52.6× fan-out if joined raw without aggregating by zip prefix).
  - **Category null/translation gaps:** `610` products have `NULL` category and **`13`** products have Portuguese categories missing from `product_category_name_translation.csv` (`71` rows), so an `INNER JOIN` silently drops valid orders.
  - **Non-unique review keys:** `order_reviews` (`99,224` rows) has only **`98,410`** distinct `review_id`s and **`98,673`** distinct `order_id`s (neither column is a 1:1 primary key).

