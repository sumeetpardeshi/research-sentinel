# Research Sentinel

Always-on research orchestrator for Tensorlake: scheduled ticks, parallel **isolated** sub-agent sandboxes, durable JSON state, and optional **Nia** web/deep research over the **Nia HTTPS API** (`nia-ai-py`). The arXiv paper agent is **off by default**; turn it on only if you want sandboxed paper pulls.

## Requirements

- Python **3.11+**
- [Tensorlake](https://docs.tensorlake.ai/) account and API key (`TENSORLAKE_API_KEY`, or `tl login`)

## Install

```bash
cd research-sentinel
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

On macOS, Homebrew’s `python3` is **PEP 668** (no global `pip install`). Use the venv for every run:

```bash
source .venv/bin/activate   # then: python3 main.py --once
# or without activating:
chmod +x run.sh && ./run.sh --once
```

## Configuration

Environment variables (see `config.py` for full list):

| Variable | Description |
|----------|-------------|
| `TENSORLAKE_API_KEY` | Tensorlake API key (SDK also reads this) |
| `RESEARCH_SENTINEL_STATE_BACKEND` | `named_sandbox` (default) or `local_json` for file-only dev |
| `RESEARCH_SENTINEL_STATE_PATH` | JSON file path when using `local_json` |
| `RESEARCH_SENTINEL_STATE_SANDBOX_NAME` | Tensorlake named sandbox id (default **`research-agent`**). Must be a valid label: start with **lowercase** `a-z`, then only `a-z`, digits, `-`; max 63 chars; not exactly 21 lowercase alphanumerics (`tl sbx create --help`). |
| `RESEARCH_SENTINEL_POLL_INTERVAL_SECONDS` | Loop interval in `main.py` (default 300) |
| `RESEARCH_SENTINEL_ENABLE_PAPER_AGENT` | `true` to run the arXiv agent in a Tensorlake sandbox (default `false`) |
| `RESEARCH_SENTINEL_RESEARCH_TOPIC` | Primary plain-language query for Nia; also maps to arXiv when the paper agent is enabled |
| `RESEARCH_SENTINEL_DEFAULT_RESEARCH_QUERY` | Nia query when `RESEARCH_TOPIC` is empty; if empty, Nia falls back to `ARXIV_QUERY` then a generic default |
| `RESEARCH_SENTINEL_ARXIV_QUERY` | arXiv `search_query` when the paper agent is on and `RESEARCH_TOPIC` is empty (default `cat:cs.AI`) |
| `RESEARCH_SENTINEL_ENABLE_NIA_WEB` | `true` to call Nia web search over HTTPS (see **Nia** below) |
| `RESEARCH_SENTINEL_ENABLE_NIA_DEEP` | `true` to call Nia deep research over HTTPS (Nia Pro; slow) |
| `RESEARCH_SENTINEL_NIA_API_KEY` | Nia API key (`Authorization: Bearer …`); or set `NIA_API_KEY` |
| `RESEARCH_SENTINEL_NIA_API_BASE_URL` | Nia API base (default `https://apigcp.trynia.ai/v2`) |
| `RESEARCH_SENTINEL_NIA_WEB_TIMEOUT_SECONDS` | HTTP client timeout for web search (default 120) |
| `RESEARCH_SENTINEL_ENABLE_NIA_CONTEXT_INGEST` | `true` to POST each tick’s **new** findings to Nia **`POST /v2/contexts`** (durable; list / text / semantic search) |
| `RESEARCH_SENTINEL_NIA_CONTEXT_AGENT_SOURCE` | `agent_source` on saved contexts (default `research-sentinel`) |
| `RESEARCH_SENTINEL_NIA_CONTEXT_MEMORY_TYPE` | `scratchpad` \| `episodic` \| `fact` \| `procedural` (default **`fact`**, long retention) |
| `RESEARCH_SENTINEL_NIA_CONTEXT_HTTP_TIMEOUT_SECONDS` | Timeout for context ingest HTTP (default 120) |
| `RESEARCH_SENTINEL_ENABLE_SUPABASE_SYNC` | `true` to bulk-insert each tick’s new findings into Supabase (`POST /rest/v1/…`) |
| `RESEARCH_SENTINEL_SUPABASE_URL` | Optional override; otherwise **`SUPABASE_URL`** from env is used |
| `RESEARCH_SENTINEL_SUPABASE_SERVICE_ROLE_KEY` | Optional override; otherwise **`SUPABASE_SERVICE_ROLE_KEY`** (server writes; bypasses RLS) |
| `RESEARCH_SENTINEL_SUPABASE_BRIEF_RUNS_TABLE` | Brief header table (default `research_sentinel_brief_runs`) |
| `RESEARCH_SENTINEL_SUPABASE_HTTP_TIMEOUT_SECONDS` | PostgREST client timeout (default 45) |
| `RESEARCH_SENTINEL_ENABLE_OPENAI_PREPROCESS` | `true` to call OpenAI once per tick and rewrite `summary` before state / Supabase / Nia context (default `false`; **Tensorlake:** hardcoded `true` in `tensorlake_app.py`) |
| `OPENAI_API_KEY` | OpenAI key for preprocess (or `RESEARCH_SENTINEL_OPENAI_API_KEY`). **Tensorlake:** list only includes `OPENAI_API_KEY` |
| `RESEARCH_SENTINEL_OPENAI_MODEL` | Chat model (default `gpt-4o-mini`; **Tensorlake:** hardcoded in `tensorlake_app.py`) |
| `RESEARCH_SENTINEL_OPENAI_API_BASE_URL` | API base (default `https://api.openai.com/v1`) |
| `RESEARCH_SENTINEL_OPENAI_PREPROCESS_NIA_ONLY` | If `true` (default), skip preprocess when no `nia_*` finding in the tick |
| `RESEARCH_SENTINEL_OPENAI_PREPROCESS_TIMEOUT_SECONDS` | HTTP timeout for OpenAI (default 120) |
| `RESEARCH_SENTINEL_OPENAI_PREPROCESS_MAX_INPUT_CHARS_PER_FINDING` | Truncate each summary before the model (default 8000) |
| `RESEARCH_SENTINEL_OPENAI_PREPROCESS_MAX_OUTPUT_TOKENS` | `max_tokens` for the completion (default 4096) |
| `RESEARCH_SENTINEL_MERGE_FINDINGS_PER_TICK` | If `true` (default), OpenAI collapses each tick to **one** finding row with `moment_sentiment` + merged bullets; set `false` for legacy per-hit rows |
| `RESEARCH_SENTINEL_LOG_LEVEL` | Logging level (default `INFO`) |

Create the findings table in the Supabase SQL editor using [`scripts/supabase_research_sentinel_findings.sql`](scripts/supabase_research_sentinel_findings.sql), then add brief runs and event columns with [`scripts/supabase_research_sentinel_brief_and_events.sql`](scripts/supabase_research_sentinel_brief_and_events.sql) (required for OpenAI brief headers, timeline categories, and sentiment in the dashboard).

Prefixed vars override where both exist; unprefixed `TENSORLAKE_API_KEY`, `SUPABASE_*`, `NIA_API_KEY`, and `OPENAI_API_KEY` match common hosting patterns.

When OpenAI preprocess runs, each finding keeps the original Nia text in `raw.pre_openai_summary` (JSON column in Supabase); the top-level `summary` is the briefing shown in the UI.

## Run

```bash
# Single tick (good for cron-style smoke tests)
./run.sh --once
# same as: .venv/bin/python main.py --once

# Plain-language topic for this run (Nia; arXiv too if paper agent enabled)
./run.sh --once --topic "TSLA Q1 earnings risks"

# Local always-on loop
./run.sh
```

## State backends

- **`named_sandbox` (default):** State file at `RESEARCH_SENTINEL_STATE_FILE_IN_SANDBOX` (default `/workspace/sentinel_state.json`) inside a **named** Tensorlake sandbox (`RESEARCH_SENTINEL_STATE_SANDBOX_NAME`, default **`research-agent`**). The name must follow Tensorlake’s `tl sbx create` rules (lowercase DNS-like id, **not** `ResearchAgent`). Survives serverless function restarts while that sandbox exists; review [sandbox lifecycle](https://docs.tensorlake.ai/faqs/sandbox-lifecycle-faq). A future external store can mirror this JSON without changing orchestrator agents.

**Optional — create the state sandbox yourself:** if you prefer to pre-provision, run (name must match `RESEARCH_SENTINEL_STATE_SANDBOX_NAME`):

```bash
tl sbx create research-agent --cpus 1 --memory 1024
# then leave it running, or suspend — the app will connect + resume on each tick
```

The app will still **create** the sandbox automatically if it does not exist.
- **`local_json`:** State at `RESEARCH_SENTINEL_STATE_PATH` (default `./.sentinel_state.json`). Atomic writes. Use for quick local runs without creating a state sandbox; **not** for Tensorlake cron unless you attach durable storage yourself.

`RequestContext.state` in Tensorlake applications is **per HTTP request**, not cross-cron storage—use one of the backends above (or add Supabase later).

## Deploy on Tensorlake (hourly cron)

The file [`tensorlake_app.py`](tensorlake_app.py) defines the Tensorlake application entrypoint `research_sentinel`: one call runs `SentinelOrchestrator.run_once()` (same work as `main.py --once`).

**Important:** The default **`named_sandbox`** backend keeps state in a Tensorlake sandbox named **`research-agent`** (configurable; must be a **lowercase** valid `tl sbx create` name), so hourly cron ticks append to the same JSON. Use **`RESEARCH_SENTINEL_STATE_BACKEND=local_json`** only for ephemeral file-only dev on disk.

The default app image is **Python-only** and is enough for Nia: web/deep agents use **`nia-ai-py`** and only need **`NIA_API_KEY`** (or `RESEARCH_SENTINEL_NIA_API_KEY`) available to the function—set it with `tl secrets set NIA_API_KEY=…` alongside `TENSORLAKE_API_KEY`.

### 1. Secrets (Tensorlake injects these as environment variables)

At minimum the function needs the same key used to create child sandboxes. **Tensorlake only injects secret names listed in** [`tensorlake_app.py`](tensorlake_app.py) (`_SENTINEL_FUNCTION_SECRETS`). Your local `.env` is **not** bundled on deploy—create matching secrets in the cloud.

The **`research_sentinel`** entrypoint **hardcodes** (not secrets): `enable_nia_web`, `enable_nia_context_ingest`, `enable_supabase_sync`, `state_sandbox_name` (`research-agent`), `POSTGRES_DATABASE`=`postgres`, and **OpenAI preprocess** (`enable_openai_preprocess`, model `gpt-4o-mini`, timeouts, token limits) — only **`OPENAI_API_KEY`** appears in the secrets list for summarization. Use **`main.py`** locally if you need different toggles without editing code.

```bash
tl secrets set TENSORLAKE_API_KEY=<your-key>
# or the same value under the prefixed name used locally:
# tl secrets set RESEARCH_SENTINEL_TENSORLAKE_API_KEY=<your-key>

# If you enable Nia / Supabase sync, set these too (names must match the list in tensorlake_app.py):
# tl secrets set NIA_API_KEY=…
# tl secrets set SUPABASE_URL=…
# tl secrets set SUPABASE_SERVICE_ROLE_KEY=…
# OpenAI summary pass (optional): model etc. are hardcoded in tensorlake_app.py — only the key is a secret:
# tl secrets set OPENAI_API_KEY=sk-…
```

For **`RESEARCH_SENTINEL_*`** settings beyond the list above, add the variable name to `_SENTINEL_FUNCTION_SECRETS` in [`tensorlake_app.py`](tensorlake_app.py) and create the matching secret, or use your Tensorlake project’s env UI if the platform provides one.

Set any `RESEARCH_SENTINEL_*` values you need the same way (for example `RESEARCH_SENTINEL_ENABLE_PAPER_AGENT=true`, topics, **`NIA_API_KEY`** if you enable Nia web/deep, or `RESEARCH_SENTINEL_STATE_BACKEND=local_json` for file-only dev).

### 2. Deploy

From the `research-sentinel` directory (so imports and `requirements.txt` resolve):

```bash
export TENSORLAKE_API_KEY=<your-key>
tl deploy tensorlake_app.py
```

The HTTPS application name matches the Python function: **`research_sentinel`**.

Smoke the endpoint (optional):

```bash
curl "https://api.tensorlake.ai/applications/research_sentinel" \
  -H "Authorization: Bearer $TENSORLAKE_API_KEY" \
  -H "Content-Type: application/json" \
  --data 'null'
```

Optional JSON body overrides **this invocation only** (see [`utils/invoke_overrides.py`](utils/invoke_overrides.py)): `research_topic` (string) and `enable_nia_deep` (boolean or `"true"` / `"false"`). All other body keys are ignored.

```bash
curl "https://api.tensorlake.ai/applications/research_sentinel" \
  -H "Authorization: Bearer $TENSORLAKE_API_KEY" \
  -H "Content-Type: application/json" \
  --data '{"research_topic":"NVDA earnings catalysts last 7 days","enable_nia_deep":true}'
```

### 3. Hourly cron schedule

After deploy, register a schedule (example: every hour at minute 0, `0 * * * *` per [Cron scheduler](https://docs.tensorlake.ai/applications/cron-scheduler)):

```bash
export TENSORLAKE_API_KEY=<your-key>
python3 scripts/create_cron_schedule.py --cron "0 * * * *"
# or: TENSORLAKE_CRON_EXPRESSION="0 * * * *" python3 scripts/create_cron_schedule.py
```

The script prints `schedule_id`; keep it to delete or replace the schedule later.

### 4. Local test of the app module

```bash
.venv/bin/python tensorlake_app.py
```

Runs one tick locally via `run_local_application` (requires a valid `TENSORLAKE_API_KEY` in the environment for sandbox agents).

## Nia (optional): web and deep over HTTPS

Nia is integrated via the official Python client **[`nia-ai-py`](https://pypi.org/project/nia-ai-py/)**, which calls **`POST /v2/search`** on `https://apigcp.trynia.ai` with `mode: "web"` or `mode: "deep"` ([API guide](https://docs.trynia.ai/api-guide)). You need an API key from [app.trynia.ai](https://app.trynia.ai); there is **no** `nia` binary on `PATH` anymore.

The query string for both Nia agents is **`RESEARCH_SENTINEL_RESEARCH_TOPIC`** if set, else **`RESEARCH_SENTINEL_DEFAULT_RESEARCH_QUERY`**, else **`RESEARCH_SENTINEL_ARXIV_QUERY`**, else a short generic default. The optional paper agent uses the same topic mapping to arXiv only when it is enabled.

### Web search

When **`RESEARCH_SENTINEL_ENABLE_NIA_WEB=true`**, the orchestrator runs [`agents/nia_web_agent.py`](agents/nia_web_agent.py).

| Variable | Description |
|----------|-------------|
| `RESEARCH_SENTINEL_ENABLE_NIA_WEB` | `true` / `false` (default `false`) |
| `RESEARCH_SENTINEL_NIA_API_KEY` | Bearer token (optional if `NIA_API_KEY` is set) |
| `NIA_API_KEY` | Unprefixed alternative, merged on load |
| `RESEARCH_SENTINEL_NIA_API_BASE_URL` | API base including `/v2` (default `https://apigcp.trynia.ai/v2`) |
| `RESEARCH_SENTINEL_NIA_WEB_TIMEOUT_SECONDS` | HTTP timeout for the web request (default 120) |
| `RESEARCH_SENTINEL_NIA_WEB_NUM_RESULTS` | 1–10 (default 8; Nia API cap is 10) |
| `RESEARCH_SENTINEL_NIA_WEB_CATEGORY` | e.g. `news`, `research`, `github` |

Findings use `source: "nia_web"`.

### Deep research (Pro)

When **`RESEARCH_SENTINEL_ENABLE_NIA_DEEP=true`**, the orchestrator runs [`agents/nia_deep_agent.py`](agents/nia_deep_agent.py). This can take minutes; results are stored as **one** `ResearchFinding` per tick with `source: "nia_deep"` (full text truncated per `RESEARCH_SENTINEL_NIA_DEEP_*_MAX_CHARS`).

| Variable | Description |
|----------|-------------|
| `RESEARCH_SENTINEL_ENABLE_NIA_DEEP` | `true` / `false` (default `false`) |
| `RESEARCH_SENTINEL_NIA_DEEP_VERBOSE` | `true` to ask Nia for verbose trace output |
| `RESEARCH_SENTINEL_NIA_DEEP_MODEL` | Optional model hint (sent if non-empty) |
| `RESEARCH_SENTINEL_NIA_DEEP_OUTPUT_FORMAT` | Optional `output_format` hint |
| `RESEARCH_SENTINEL_NIA_DEEP_TIMEOUT_SECONDS` | HTTP client timeout (default 600, max 3600) |
| `RESEARCH_SENTINEL_NIA_DEEP_SUMMARY_MAX_CHARS` | Max chars in `summary` field (default 12000) |
| `RESEARCH_SENTINEL_NIA_DEEP_RAW_MAX_CHARS` | Max chars stored in `raw.full_response` (default 50000) |

### Context ingest (Nia Context Sharing)

When **`RESEARCH_SENTINEL_ENABLE_NIA_CONTEXT_INGEST=true`**, after agents merge **this tick’s** new findings, Sentinel calls Nia **`POST /v2/contexts`** ([Save context](https://docs.trynia.ai/api-reference/context-sharing/save-context.md)) with the same **`NIA_API_KEY`** / `RESEARCH_SENTINEL_NIA_API_KEY` as web/deep. Documents are indexed for **semantic** and **text** search. Failures are logged only; ticks still persist local/sandbox state.

Downstream apps can use **`GET /v2/contexts`**, **`GET /v2/contexts/search`**, or **`GET /v2/contexts/semantic-search`** with the same key (prefer a **backend proxy** if the UI is in a browser). Filter with tags like `research-sentinel` and `run-<n>`.

### Supabase (optional row storage)

When **`RESEARCH_SENTINEL_ENABLE_SUPABASE_SYNC=true`**, each new finding from the tick is inserted as its own row (good for dashboards / SQL). This runs **in parallel** with Nia context ingest when both are on. Credentials are read from **`SUPABASE_URL`** and **`SUPABASE_SERVICE_ROLE_KEY`** if the prefixed settings are unset.

## Layout

```
research-sentinel/
├── main.py                 # local asyncio loop
├── tensorlake_app.py       # Tensorlake @application entry (cron / HTTP)
├── scripts/
│   └── create_cron_schedule.py
├── config.py
├── requirements.txt
├── orchestrator/
├── agents/
├── memory/
└── utils/
    ├── nia_context_ingest.py   # optional POST /v2/contexts per tick
    ├── supabase_findings.py    # optional PostgREST bulk insert per tick
    └── invoke_overrides.py     # HTTP body whitelist (topic, enable_nia_deep)
```
