# Current Architecture & Phase 0 Repository Audit

## 1. Repository Overview

- **Backend**: FastAPI (`app/main.py`), SQLAlchemy 2.0 (`app/db/`, `app/models/`, `app/repositories/`), Alembic (`alembic/`), Pydantic v2 (`app/models/schemas/`, `app/schemas/`), Google `google-genai` SDK (`app/services/gemini_service.py`), Redis (`app/services/cache_service.py`).
- **Frontend**: React 19 + TypeScript + Vite + Tailwind CSS + Recharts + Axios (`frontend/src/`).
- **Tests / Infra**: No `tests/` directory, no `Dockerfile`, no `docker-compose.yml`, and no `.env.example` currently exist in the repository.

---

## 2. Current Architecture Diagram

```mermaid
flowchart TD
    Client["React Frontend (Vite :5173) / API Client"]
    FastAPI["FastAPI App (app/main.py)"]

    AskRoute["POST /ask"]
    ChatRoute["POST /chat, GET /conversations"]
    HistoryRoute["GET /history"]
    AnalyticsRoute["GET /analytics"]
    HealthRoute["GET /health, GET /health/cache"]

    AskService["AskService"]
    ConvService["ConversationService"]
    OptService["PromptOptimizerService"]
    CacheService["CacheService (Redis)"]
    GeminiService["GeminiService (google-genai)"]
    SumService["SummarizationService"]

    Postgres[("PostgreSQL (ai_requests, conversations, conversation_messages)")]
    Redis[("Redis (SHA-256 prompt-response cache)")]
    GeminiAPI["Google Gemini API"]

    Client --> FastAPI
    FastAPI --> AskRoute
    FastAPI --> ChatRoute
    FastAPI --> HistoryRoute
    FastAPI --> AnalyticsRoute
    FastAPI --> HealthRoute

    AskRoute --> AskService
    AskService --> OptService
    AskService --> CacheService
    AskService --> GeminiService
    AskService --> Postgres

    ChatRoute --> ConvService
    ConvService --> SumService
    ConvService --> GeminiService
    ConvService --> Postgres
    SumService --> GeminiService

    HistoryRoute --> Postgres
    AnalyticsRoute --> Postgres
    HealthRoute --> CacheService

    CacheService --> Redis
    GeminiService --> GeminiAPI
```

---

## 3. Existing Features

1. **Rule-Based Prompt Optimization** (`app/services/prompt_optimizer.py`, `app/utils/prompt_utils.py`):
   - Conservative regex-based filler prefix removal, verbose phrase replacement, punctuation cleanup, and exact sentence deduplication.
   - Reverts to original prompt if optimized text is empty or not shorter than the original.
2. **Token Counting & Cost Estimation** (`app/services/gemini_service.py`, `app/utils/token_utils.py`, `app/utils/cost_utils.py`):
   - Uses `google-genai` `models.count_tokens` with a regex heuristic fallback (`estimate_token_count`).
   - Calculates cost using `INPUT_COST_PER_MILLION_TOKENS` and `OUTPUT_COST_PER_MILLION_TOKENS` from `.env`.
3. **Redis Exact-Response Caching** (`app/services/cache_service.py`):
   - Normalizes whitespace, hashes with SHA-256, keys by `tokenwise:prompt-response:{gemini_model}:{sha256}`.
   - Uses `SETEX` with `CACHE_TTL_SECONDS`. Fail-open on Redis unavailability (`CacheUnavailableError` treated as miss).
4. **Multi-Turn Conversation Management & Compression** (`app/services/conversation_service.py`, `app/services/summarization_service.py`):
   - Persists `conversations` and `conversation_messages` in PostgreSQL.
   - Triggers LLM summarization via Gemini when `original_context_tokens > summary_trigger_tokens` (default `3000`), keeping the last 4 turns intact. Fail-open if summarization fails.
5. **Analytics & Request History** (`app/services/analytics_service.py`, `app/services/history_service.py`):
   - Aggregated metrics across `ai_requests` and `conversation_messages`.
   - Paginated request history and conversation history.
6. **React Dashboard** (`frontend/src/pages/`):
   - Four pages: `Dashboard`, `Ask`, `Chat`, `History`.

---

## 4. Current Request Flow

### `POST /ask` Flow
1. `AskRequest` validates non-empty `prompt`.
2. `AskService.process_prompt(prompt)` instantiates `CacheService`, `PromptOptimizerService`, and `GeminiService` directly.
3. `PromptOptimizerService.optimize(prompt)` produces `original_prompt` and `optimized_prompt`.
4. `GeminiService.count_tokens` is called twice (for original and optimized prompts).
5. `CacheService.get_cached_response(optimized_prompt)` checks Redis.
6. On cache hit: `input_tokens=0`, `output_tokens=0`, `total_tokens=0`, `estimated_cost=0`, `served_from_cache=True`.
7. On cache miss: `GeminiService.generate_response(optimized_prompt)` calls Gemini, counts output tokens, computes `estimated_cost`, and stores response in Redis.
8. `create_ai_request(...)` persists the record to PostgreSQL and returns `AskResponse`.

### `POST /chat` Flow
1. `ChatRequest` validates `user_message` and optional `conversation_id`.
2. `ConversationService.chat` loads or creates `Conversation` and fetches all prior `ConversationMessage` rows.
3. Builds context text, counts tokens via `GeminiService.count_tokens`.
4. If `original_context_tokens > summary_trigger_tokens` and prior messages exist, calls `SummarizationService.summarize` (which calls `GeminiService.generate_response`), keeping `prior_messages[-4:]`.
5. Prepends hardcoded plain-text system prompt and calls `GeminiService.generate_response`.
6. Persists `ConversationMessage`, updates `Conversation` summary stats, commits, and returns `ChatResponse`.

---

## 5. Database Schema

Defined in `app/models/ai_request.py`, `app/models/conversation.py`, and `alembic/versions/20260604_0001` through `20260607_0004`:

| Table | Key Columns | Purpose |
|---|---|---|
| `ai_requests` | `id` (PK), `prompt`, `original_prompt`, `optimized_prompt`, `response`, `original_input_tokens`, `optimized_input_tokens`, `tokens_saved`, `savings_percentage`, `input_tokens`, `output_tokens`, `total_tokens`, `estimated_cost` (`Numeric(12,6)`), `served_from_cache`, `created_at` | Stores `/ask` request history, optimization stats, token counts, and cost |
| `conversations` | `conversation_id` (PK, `String(36)`), `summary_text`, `summary_tokens`, `total_context_tokens_saved`, `total_summaries_generated`, `average_compression_percentage`, `created_at`, `updated_at` | Stores logical chat sessions and cumulative compression stats |
| `conversation_messages` | `id` (PK), `conversation_id` (FK -> `conversations.conversation_id` CASCADE, indexed), `user_message`, `assistant_message`, `original_context_tokens`, `compressed_context_tokens`, `context_tokens_saved`, `compression_percentage`, `summary_generated`, `used_summary`, `created_at` | Stores individual chat turns and per-turn compression metrics |

---

## 6. Redis Usage

- **Client**: Synchronous `redis.Redis.from_url(settings.redis_url, decode_responses=True)` instantiated per `CacheService` instance (no shared connection pool).
- **Key Format**: `tokenwise:prompt-response:{self.settings.gemini_model}:{sha256(normalized_prompt)}`.
- **Operations**: `GET`, `SETEX` (with `CACHE_TTL_SECONDS`, default `3600`), and `PING` (`/health/cache`).
- **Gaps**: No tenant/user/parameter isolation in cache keys, no cache hit/miss counters in Redis, no cache invalidation endpoint, no semantic/vector cache, and `CacheService` creates a new Redis connection per request.

---

## 7. API Endpoint Inventory

| Method | Path | Handler | Purpose |
|---|---|---|---|
| `GET` | `/health` | `app.main.health_check` | Basic liveness check |
| `GET` | `/health/cache` | `app.routes.health.cache_health_check` | Redis reachability check |
| `POST` | `/ask` | `app.routes.ask.ask_question` | Single-turn prompt optimization, cache lookup, Gemini generation |
| `POST` | `/chat` | `app.routes.chat.chat` | Multi-turn conversation with context compression |
| `GET` | `/conversations` | `app.routes.chat.get_conversations` | Paginated conversation list |
| `GET` | `/conversations/{conversation_id}` | `app.routes.chat.get_conversation` | Conversation detail with messages |
| `GET` | `/history` | `app.routes.history.get_history` | Paginated `ai_requests` history |
| `GET` | `/analytics` | `app.routes.analytics.get_analytics` | Aggregated `ai_requests` and `conversation_messages` metrics |

---

## 8. Problems, Limitations, Security Gaps & Bottlenecks

### Architectural & Functional Limitations
1. **Tight Coupling to Gemini**: `AskService`, `ConversationService`, and `SummarizationService` instantiate `GeminiService(settings=self.settings)` directly. No provider abstraction, model registry, or multi-provider support.
2. **Startup/Request Failure Without Key**: `GeminiService.__post_init__` raises `InvalidGeminiApiKeyError` if `gemini_api_key` is empty—even when a request could be served from cache or routed to another provider.
3. **No Unified Gateway Pipeline**: `/ask` and `/chat` are separate silos; there is no `/api/v1/gateway/chat` endpoint, no request/trace IDs, no latency tracking, no retry/fallback/circuit-breaker logic, and no streaming support.
4. **Hardcoded Global Pricing**: `INPUT_COST_PER_MILLION_TOKENS` and `OUTPUT_COST_PER_MILLION_TOKENS` are single global floats in `Settings`, not per-provider/per-model pricing.
5. **Per-Request Client Instantiation**: `GeminiService` creates a new `genai.Client` and `CacheService` creates a new `Redis` client on every request.
6. **Multiple `count_tokens` Network Calls**: `AskService` calls `gemini_service.count_tokens` up to 3 times per request (original, optimized, output), and `ConversationService` calls it multiple times per turn—adding unnecessary latency and API overhead.
7. **Synchronous Blocking I/O**: All FastAPI routes are `def` (sync) calling blocking `google-genai` and `redis` clients.
8. **Duplicate Schema Directories**: Both `app/schemas/` (re-exporting) and `app/models/schemas/` exist.

### Security & Multi-Tenancy Gaps
1. **No Authentication or Authorization**: Zero auth on any endpoint; anyone can read `/history`, `/analytics`, `/conversations`, and consume LLM quota.
2. **No Multi-Tenant Isolation**: No `tenants`, `users`, `projects`, or `api_keys` tables; cache keys and DB queries are completely global.
3. **No Rate Limiting or Budgets**: No spending limits, rate limits, or concurrent budget enforcement.
4. **Raw Prompts/Responses Stored & Logged**: No redaction or privacy controls.

### Frontend Gaps & Bugs
1. **Mocked Data on `Dashboard.tsx`**: `Dashboard.tsx` generates `Math.random()` values for `tokenHistory`, `costHistory`, and KPI `change` percentages, and computes `estimatedSavings` with an inaccurate formula (`total_estimated_cost * (average_savings_percentage / 100)`).
2. **Broken `NavLink` ClassName Syntax in `App.tsx`**: `className="{({ isActive }) => ...}"` is wrapped in quotes as a literal string instead of a JSX expression `{({ isActive }) => ...}`, breaking active nav styling.
3. **10s Axios Timeout**: `API_CONFIG.timeout` is `10000` ms, which can prematurely time out slower LLM calls.
4. **Unused `BudgetData` Type**: `frontend/src/types/api.ts` defines `BudgetData`, but no backend endpoint or UI exists for budgets.

### Missing Infrastructure & Testing
- No `tests/` suite (unit, integration, security, or load tests).
- No `Dockerfile`, `docker-compose.yml`, `.env.example`, Prometheus metrics, or Celery worker setup.

---

## 9. What Can Be Reused vs. What Needs Refactoring

### Reusable As-Is (or with Minor Extensions)
- `app/db/base.py`, `app/db/database.py`, and `alembic/` migration setup.
- `app/utils/prompt_utils.py` and `app/services/prompt_optimizer.py` (solid conservative baseline optimizer).
- `app/utils/cost_utils.py` and `app/utils/token_utils.py`.
- `app/models/ai_request.py` and `app/models/conversation.py` (preserve existing tables and data; extend incrementally).
- Existing routes (`/ask`, `/chat`, `/conversations`, `/history`, `/analytics`, `/health`, `/health/cache`) preserved for backward compatibility.
- Frontend UI primitives (`components/ui/`, `components/charts/`, `components/dashboard/`).

### Needs Refactoring / Evolution
- Extract provider interface (`app/providers/base.py`) and `GeminiProvider` (`app/providers/gemini.py`) from `GeminiService`, keeping `GeminiService` as a backward-compatible facade if needed.
- Introduce `app/gateway/` pipeline with standardized request/response schemas, `request_id` (`UUID`), latency measurement, usage tracking, and per-model cost calculation.
- Refactor `CacheService` to support shared Redis pooling, tenant/parameter-scoped keys, and later semantic caching.
- Fix `App.tsx` `NavLink` bug and replace `Dashboard.tsx` mock data with real backend time-series endpoints in Phase 10.

---

## 10. Phased Upgrade Roadmap

1. **Phase 1 — Core Gateway (Current)**: Unified provider interface (`BaseLLMProvider`), `GeminiProvider` adapter, model pricing registry, standardized `/api/v1/gateway/chat` endpoint, `request_id` tracking, gateway request persistence, and unit/integration tests.
2. **Phase 2 — Multi-Provider Support**: OpenAI & Anthropic adapters, dynamic provider registry, graceful missing-key handling, provider health checks.
3. **Phase 3 — Intelligent Routing**: Explainable complexity scoring, task categorization, candidate filtering, cost estimation, configurable routing policies, decision logging.
4. **Phase 4 — Advanced Caching**: Parameter/tenant-isolated exact cache, semantic cache with embeddings + vector similarity search, invalidation & cache analytics.
5. **Phase 5 — AI FinOps Engine**: Multi-level budgets (org/tenant/user/project/model), atomic PostgreSQL spending enforcement, thresholds & policies, forecasting.
6. **Phase 6 — Reliability**: Timeouts, exponential backoff + jitter retries, error classification, circuit breaker (`CLOSED`/`OPEN`/`HALF_OPEN`), configurable fallback chains.
7. **Phase 7 — Observability**: Request trace records, redaction, Prometheus metrics, Grafana dashboard config.
8. **Phase 8 — Async Task Processing**: Celery + Redis queues, `/api/v1/gateway/tasks` submit/status/result/retry APIs.
9. **Phase 9 — Quality Evaluation**: Evaluation datasets, deterministic & LLM-as-judge rubrics, cost-quality tradeoff analysis.
10. **Phase 10 — Frontend Dashboard**: Multi-page AI FinOps SaaS UI connected to real APIs (Overview, Request Explorer, Model Analytics, Routing Policies, Budgets, Cache, Provider Health, Prompt Optimizer, Projects & Users).
11. **Phase 11 — Testing, Security & Deployment**: Multi-tenant auth/API keys, security tests, Locust load tests, Docker Compose (Backend, Frontend, Postgres, Redis, Celery, Prometheus, Grafana), `.env.example`.
