# TokenWise — AI FinOps & LLM Gateway

An intelligent, production-style **AI FinOps & LLM Gateway** platform built with **FastAPI**, **React**, **TypeScript**, **PostgreSQL**, **Redis**, **Celery**, **Prometheus**, and **Grafana**.

TokenWise sits between client applications and multiple LLM providers (**Google Gemini**, **Groq**, **OpenAI**, and **Anthropic**) to optimize prompt token usage, route requests to the most cost-effective capable model, enforce FinOps spending budgets, cache exact and semantically similar responses, and handle provider failures automatically.

---

## Key Features

- **Multi-Provider LLM Gateway (`app/providers/`, `app/gateway/`)**
  - Unified `BaseLLMProvider` interface with adapters for **Google Gemini**, **Groq**, **OpenAI**, and **Anthropic**.
  - Graceful handling of missing provider credentials—only configure the providers you use.
  - Per-model token accounting and USD cost calculation.
- **Intelligent Model Router (`app/routing/`)**
  - Categorizes requests across 7 task types (`simple_qa`, `summarization`, `classification`, `code_generation`, `data_analysis`, `reasoning`, `creative_generation`).
  - Explainable complexity scoring based on task signals, token length, conversation depth, and structure.
  - Configurable routing policies (`balanced`, `cost_optimized`, `quality_first`, `latency_first`) with candidate filtering and routing decision explanations.
- **Exact & Semantic Caching (`app/cache/`)**
  - **Exact Cache**: Deterministic SHA-256 keys isolated by tenant, user (when personalized), provider, model, and generation parameters.
  - **Semantic Cache**: Embedding-based cosine similarity search with configurable thresholds, cross-tenant isolation, and safety guards (bypasses reuse for personalized, sensitive, multi-turn, or high-temperature requests).
  - Automatic in-memory fallback when Redis is unavailable.
- **AI FinOps Budget Engine (`app/budgets/`)**
  - Multi-scope budgets (`organization`, `tenant`, `user`, `project`, `provider`, `model`) with `daily` and `monthly` periods.
  - Configurable warning, restriction (automatic expensive-model downgrade), and hard/soft/approval-required enforcement thresholds.
  - Two-phase atomic reservation and reconciliation to prevent concurrent overspending, plus burn-rate forecasting.
- **Reliability & Provider Failover (`app/reliability/`)**
  - Exponential backoff with jitter and `Retry-After` respect for transient errors.
  - Per-provider Circuit Breaker (`CLOSED`, `OPEN`, `HALF_OPEN`).
  - Automatic fallback chains with quality-degradation tracking.
- **Prompt Optimization & Context Compression (`app/services/`)**
  - Conservative rule-based prompt optimization (`/ask` and `/api/v1/gateway/chat`).
  - Multi-turn conversation management (`/chat`) with automatic LLM summarization when context exceeds `SUMMARY_TRIGGER_TOKENS`.
- **Observability & Monitoring (`app/observability/`, `monitoring/`)**
  - Unique UUID `request_id` tracing, configurable secret/PII redaction, and a filterable Request Explorer.
  - Prometheus metrics at `GET /metrics` and preconfigured `monitoring/prometheus.yml` + `monitoring/grafana-dashboard.json`.
- **Async Task Processing (`app/tasks/`)**
  - Celery + Redis task queues (`high_priority`, `default`) with task status, result retrieval, retry, and cancellation endpoints.
- **Quality-Aware Evaluation (`app/evaluation/`)**
  - Benchmark runner with deterministic scorers (exact match, keyword coverage, JSON validity, token overlap) and optional LLM-as-judge rubrics.
  - Compares quality, cost, and latency across models and recommends the cheapest model meeting the quality threshold.
- **Multi-Tenant Security (`app/auth/`)**
  - SHA-256 hashed API keys, tenant/project isolation enforced on the backend, key revocation, and sliding-window RPM rate limiting.
- **React + TypeScript FinOps Dashboard (`frontend/`)**
  - Overview telemetry, Gateway Playground, Request Explorer, Routing Policies, Budget Management, Cache & Provider Health, Projects & API Keys, Ask, Chat, and History.

---

## Request Pipeline

```text
Client
  → FastAPI Gateway (/api/v1/gateway/chat)
  → API Key Auth & RPM Rate Limiting
  → Prompt Optimization
  → Task Categorization & Intelligent Model Routing
  → Exact Cache Lookup → Semantic Cache Lookup
  → Atomic FinOps Budget Check & Reservation
  → Reliable Provider Execution (Retries, Circuit Breaker, Fallback Chain)
  → Cost Reconciliation & Cache Store
  → Trace Persistence & Prometheus Metrics
  → Standardized Response
```

---

## Tech Stack

- **Backend**: Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, httpx, Celery
- **Frontend**: React 19, TypeScript, Vite, Tailwind CSS, Recharts, Axios
- **Data & Infra**: PostgreSQL 16, Redis 7, Prometheus, Grafana, Docker Compose
- **Testing**: Pytest (52 unit/integration/security tests), Locust (`tests/locustfile.py`)

---

## Quick Start (Local Development)

### 1. Configure Environment
Copy `.env.example` to `.env` and add at least one provider API key (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY`) along with your PostgreSQL `DATABASE_URL`:

```bash
cp .env.example .env
```

### 2. Backend Setup
```bash
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

### 3. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser.

---

## Quick Start (Docker Compose)

```bash
cp .env.example .env
# Edit .env with your provider API key(s)
docker compose up --build
```

Services started:
- **Backend API**: `http://localhost:8000`
- **Frontend Dashboard**: `http://localhost:5173`
- **Prometheus**: `http://localhost:9090`
- **Grafana**: `http://localhost:3000`
- **PostgreSQL**: `localhost:5432`
- **Redis**: `localhost:6379`
- **Celery Worker**: `celery-worker`

---

## Key API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/gateway/chat` | Unified LLM Gateway (routing, optimization, caching, budgets, failover) |
| `GET` | `/api/v1/gateway/models` | List registered models and configuration status |
| `POST` | `/api/v1/gateway/tasks` | Submit an asynchronous gateway task |
| `GET` | `/api/v1/gateway/tasks/{task_id}` | Check async task status |
| `GET` | `/api/v1/gateway/tasks/{task_id}/result` | Retrieve completed async task result |
| `GET/POST` | `/api/v1/routing/policies` | List or create model routing policies |
| `GET/POST` | `/api/v1/budgets` | List budgets with forecasts or create a budget |
| `GET` | `/api/v1/budgets/{id}/history` | View budget policy events and cost reconciliations |
| `GET` | `/api/v1/providers/health` | Provider configuration, health, and circuit breaker states |
| `GET` | `/api/v1/analytics/overview` | FinOps overview metrics, P95 latency, and daily time series |
| `GET` | `/api/v1/analytics/requests` | Filterable Request Explorer |
| `GET` | `/api/v1/analytics/models` | Cost, tokens, and latency grouped by model |
| `GET` | `/api/v1/analytics/cache` | Exact & semantic cache hit ratios and entry counts |
| `POST` | `/api/v1/cache/invalidate` | Invalidate cache entries by tenant or globally |
| `GET/POST` | `/api/v1/evaluations` | Run or list quality-cost-latency benchmarks |
| `POST` | `/api/v1/auth/keys` | Issue a SHA-256 hashed tenant API key |
| `GET` | `/metrics` | Prometheus metrics exposition |
| `POST` | `/ask` / `/chat` | Legacy prompt optimization and compressed multi-turn chat |

---

## Running Tests

```bash
# Backend unit, integration, and security tests
pytest -v

# Frontend TypeScript & production build check
cd frontend && npm run build

# Optional load testing with Locust (against running backend)
locust -f tests/locustfile.py --host=http://127.0.0.1:8000
```
