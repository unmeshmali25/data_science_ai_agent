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

## PR #3 — `feat/eval-eda-t01`
- Introduced per-file evaluation task storage under `data/eval_tasks/<category>/<id>_<slug>.json` with Pydantic validation (`src/ds_agent/eval_tasks.py`) and live DuckDB ground-truth verification tests (`tests/test_eval_tasks.py`).
- **Eval-task design rule (no spoon-feeding):** Prompts omit table names, column names, filter clauses, and trap hints so the agent must discover schemas and surface data-quality anomalies itself; prompts only state genuine business definitions needed for fair deterministic grading (e.g., delivered orders, exact fractional days).
- **Mental model (single JSON file per task, `reference_sql`, and DuckDB, `t01` example):**
  - **One file, two audiences:** Both question and answer key live in `data/eval_tasks/descriptive_eda/t01_delivery_lead_time.json` (not two separate files). The agent sees only `question`. The evaluator and tests read the rest: `ground_truth` (e.g., `mean_delivery_days: 12.5582`, `late_orders: 7826`), `deterministic_checks` (tolerances), `expected_points` (LLM judge rubric), `traps_and_edge_cases`, and `reference_sql`. One file per task avoids filename drift and keeps stacked PR diffs isolated.
  - **Why `reference_sql`:** It is the executable proof behind `ground_truth`. Without it, stored numbers could silently harbor typos or unclear definitions. `tests/test_eval_tasks.py` runs `t01`'s `reference_sql` against `data/raw/olist_orders_dataset.csv` and asserts every returned column matches `ground_truth` (`total_orders == 99441`, `delivered_missing_timestamp_orders == 8`, `late_delivery_pct == 8.1124`). The agent never sees it.
  - **Why DuckDB:** In-process with zero server setup, querying raw CSVs directly via `read_csv_auto(...)`, so the full proof fits in one readable SQL string inside the JSON instead of embedded multi-line Python. It also makes edge-case definitions explicit (`EXTRACT(EPOCH FROM ...) / 86400.0` for fractional days; `order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL` for the `96,470` denominator). DuckDB only verifies our answer key; the agent itself is free to use pandas, DuckDB, or plain Python.
  - **Why grade output numbers instead of matching SQL strings:** Many valid SQL queries or pandas/Python scripts reach the same answer, so comparing final numbers (via `deterministic_checks`) plus rubric reasoning avoids falsely failing valid approaches that differ in syntax or tooling.
- Added **`t01`** (`descriptive_eda` — *Delivery Lead Time & Late-Delivery Rate*): `99,441` total orders, `96,478` delivered (`8` missing delivery timestamps → `96,470` valid), mean `12.5582`d, median `10.2175`d, p90 `23.0964`d, `7,826` late (`8.1124%`), plus `6` canceled orders carrying non-null delivery dates.

## PR #4 (stacked on PR #3) — `feat/eval-eda-t02`
- Added **`t02`** (`descriptive_eda` — *Order Volume Seasonality & YoY Growth*): peak month `2017-11` (`7,544` orders), peak day `2017-11-24` Black Friday (`1,176` orders), apples-to-apples Jan–Aug YoY growth `22,968 → 53,991` (`+135.07%`), catching naive full-year distortion (`+19.76%`) and sparse/truncated boundaries (`2016` `329` orders with `2016-11` absent; `2018-09`/`2018-10` `20` orders, `0` delivered).

## PR #5 (stacked on PR #4) — `feat/eval-eda-t03`
- Added **`t03`** (`descriptive_eda` — *Top Product Categories by Revenue & Freight Burden*, completing the 3-task `descriptive_eda` stack): delivered item revenue `R$ 13,221,498.11` (`110,197` items), ranked `#1 health_beauty` (`9.33%`, freight/price `14.53%`), `#2 watches_gifts` (`8.82%`, `8.42%`), `#3 bed_bath_table` (`7.74%`, `19.72%`), combined top-3 share `25.89%`, catching `1,559` unmapped items (`1,537` null + `22` untranslated Portuguese, `R$ 175,967.21`) that an `INNER JOIN` silently drops.

## PR #6 — `feat/eval-eda-t02` -> `main`
- Landed `t02` and `t03` onto `main` after PRs #4 and #5 merged into their stacked base branches.

## PR #7 — `feat/eval-join-t04`
- Added **`t04`** (`join_and_hygiene_trap` — *True Repeat-Customer Rate & Revenue Share*): `93,358` unique delivered buyers (`customer_unique_id`), `2,801` repeat buyers (`3.0003%`), max `15` delivered orders, `5,921` repeat orders (`6.1372%` share), `R$ 728,408.75` repeat item revenue (`5.5093%` share), catching the per-order `customer_id` identity quirk (`0` repeat buyers if grouped naively).

## PR #8 — `feat/eval-join-t05`
- Added **`t05`** (`join_and_hygiene_trap`, *GMV vs. Payment Reconciliation*): `96,478` delivered orders, item price `R$ 13,221,498.11` + freight `R$ 2,202,965.54` = GMV `R$ 15,424,463.65`, payments `R$ 15,422,461.77` (net diff `-R$ 2,001.88`, `320` orders > `R$ 0.05` off, `1` delivered order missing payment worth `R$ 143.46`), catching naive item x payment join fan-out (`+28.2%` payment inflation to `R$ 19,776,160.44` across `274` M:N orders). Used `R$ 0.05` threshold so `DECIMAL(12,2)` and `float64` agree identically (`320` orders; `R$ 0.01` drifted across `363` to `445` due to IEEE-754 noise).

## PR #9 - `feat/eval-join-t06`
- Added **`t06`** (`join_and_hygiene_trap`, *Geolocation Shipping Distance & Same-State Share*): `110,197` delivered items, `109,659` matched both per-zip median centroids (`538` missing at least one: `289` customer, `250` seller, `1` both), median Haversine `431.8575` km, mean `596.1858` km (`595.9457` km and `109,658` matched if the `31` non-Brazil coordinate rows are excluded, keeping `11` valid Fernando de Noronha rows at zip `53990`), and `39,866` same-state items (`36.177%`).
- Catches 52.6x geolocation fan-out (`1,000,163` rows / `19,015` zips, ~`2.47B` rows if joined raw on both sides) and the `VARCHAR` vs `BIGINT` leading-zero mismatch (casting without zero-padding drops matches to `53,923`, `-50.8%`). Uses `tolerance: 1.0` on matched/missing counts and distances so both raw-median and outlier-filtered solutions pass.






