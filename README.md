# DM Automation Service

A production-ready backend service that automatically sends DMs to users when their comments contain configured keywords. Built with FastAPI, PostgreSQL, Celery, and Redis.

---

## Architecture Overview

```
┌──────────────┐     POST /webhook      ┌─────────────────────────┐
│  External    │ ─────────────────────► │  FastAPI App            │
│  Platform    │   (HMAC-SHA256 signed) │  - Verify signature     │
└──────────────┘                        │  - Deduplicate events   │
                                        │  - Queue Celery tasks   │
                                        └────────────┬────────────┘
                                                     │ dispatch
                                                     ▼
                                        ┌─────────────────────────┐
                                        │  Celery Worker          │
                                        │  - Match keywords       │
                                        │  - Send DM via API      │
                                        │  - Retry w/ backoff     │
                                        └────────────┬────────────┘
                                                     │
                               ┌─────────────────────┴──────────────┐
                               ▼                                    ▼
                    ┌──────────────────┐               ┌───────────────────┐
                    │  PostgreSQL      │               │  Pseudogram API   │
                    │  - rules         │               │  POST /v1/dm      │
                    │  - dm_jobs       │               │  GET  /v1/dm/:id  │
                    │  - processed_evts│               └───────────────────┘
                    │  - stats         │
                    └──────────────────┘
                               ▲
                    ┌──────────┴──────────┐
                    │  Celery Beat        │
                    │  - Retry polling    │
                    │  - Reconciliation   │
                    └─────────────────────┘
```

---

## Quick Start

### Prerequisites
- Docker & Docker Compose
- Python 3.12+ (for local development)

### 1. Configure environment

```bash
cp .env.example .env
# Edit .env with your values, especially WEBHOOK_SECRET
```

### 2. Start all services

```bash
docker compose up --build
```

This starts:
- **PostgreSQL** on port 5432
- **Redis** on port 6379
- **FastAPI API** on port 8000
- **Celery Worker** (background DM sending)
- **Celery Beat** (retry polling scheduler)
- **Pseudogram Simulator** on port 8001 (mock external API)

### 3. Verify health

```bash
curl http://localhost:8000/health
# {"status":"ok","app":"dm-automation","env":"development"}
```

---

## API Reference

### POST /rules

Create a keyword → DM mapping rule.

```bash
curl -X POST http://localhost:8000/rules \
  -H "Content-Type: application/json" \
  -d '{"keyword": "PRICE", "dm_message": "Here'\''s the price list!"}'
```

**Response (201):**
```json
{
  "rule_id": "550e8400-e29b-41d4-a716-446655440000",
  "keyword": "PRICE",
  "dm_message": "Here's the price list!"
}
```

---

### POST /webhook

Receive comment events. Must include HMAC-SHA256 signature in the `X-PseudoGram-Signature` header, computed using your Pseudogram API Key as the secret.

```bash
# Generate signature
SECRET="your-pseudogram-api-key"
BODY='{"event_id":"evt_01J8ZQ4K2N7RXA","event_type":"comment.created","sent_at":"2026-08-10T09:14:22.481Z","data":{"comment_id":"cmt_9f2a7c","post_id":"post-44de1b","text":"PRICE please 🙏","created_at":"2026-08-10T09:14:21.900Z","from":{"user_id":"usr_3b91fe","username":"arjun.shoots"}}}'
SIG="sha256=$(echo -n "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $2}')"

curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -H "X-PseudoGram-Signature: $SIG" \
  -d "$BODY"
```

**Response (200):**
```json
{"status": "accepted", "event_id": "evt_01J8ZQ4K2N7RXA"}
```

**Supported event types:**
- `comment.created` - triggers rule matching and DM sending
- `comment.deleted` - cancels pending DM jobs for the event

---

### GET /stats

Retrieve aggregate DM delivery statistics.

```bash
curl http://localhost:8000/stats
```

**Response (200):**
```json
{
  "sent": 42,
  "failed": 3,
  "queued": 7,
  "duplicates_blocked": 15
}
```

---

## Local Development (without Docker)

```bash
# Install dependencies
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Start PostgreSQL and Redis locally, then:
cp .env.example .env
# Edit DATABASE_URL and REDIS_URL in .env

# Run migrations
alembic upgrade head

# Start the API
uvicorn app.main:app --reload

# Start Celery worker (separate terminal)
celery -A celery_worker.celery_app worker --loglevel=info

# Start Celery Beat scheduler (separate terminal)
celery -A celery_worker.celery_app beat --loglevel=info
```

---

## Running Tests

```bash
# Install test dependencies
pip install -r requirements.txt

# Run all tests
pytest tests/ -v

# With coverage
pytest tests/ -v --cov=app --cov-report=html

# Unit tests only
pytest tests/unit/ -v

# Integration tests only
pytest tests/integration/ -v
```

---

## Key Design Decisions

### Deduplication Strategy
1. **Event-level**: `processed_events.event_id` has a UNIQUE constraint. Duplicate webhooks trigger an IntegrityError that is caught and silently ignored.
2. **DM-level**: `dm_jobs(user_id, rule_id)` has a UNIQUE constraint. The same user never receives the same DM rule twice, even across multiple events.

### Retry Logic
- Exponential backoff: 60s → 120s → 240s → 480s → 960s (5 attempts max)
- Retry state is persisted in `dm_jobs.next_retry_at`
- Celery Beat polls every 30s for jobs due for retry
- **Retries survive worker restarts** — Beat will redispatch jobs after any downtime

### HMAC Security
- Webhooks include `X-PseudoGram-Signature: sha256={hex_digest}`.
- Signature is computed over the raw request body using your Pseudogram API Key as the HMAC secret.
- Constant-time comparison prevents timing attacks.

### Pseudogram API Response Handling & Reconciliation
- **202 Accepted**: DM is successfully queued by the API. The job is marked as `sending` (still counted as `queued` in metrics) and its `dm_id` is recorded.
- **GET /v1/dm/{dm_id} status check**:
  - `delivered`: Status updated to `delivered`. Stats: `queued` decremented, `sent` incremented.
  - `failed`: Trigger backoff retry (set back to `queued`) or mark permanently `failed` if retries are exhausted.
  - `pending/queued`: Remain in `sending` status and check again next cycle.
- **429 Rate Limited**: Celery backoff retry scheduled.
- **500 Server Error**: Celery backoff retry scheduled.
- **400 Bad Request**: Permanent failure. Stats: `queued` decremented, `failed` incremented.

---

## Known Limitations

For complete details on corner cases, failure modes, trade-offs, and mitigation strategies, please refer to [FAILURES.md](file:///c:/Users/niksr/OneDrive/Desktop/LinkPlease/FAILURES.md).

---

## Database Schema

```sql
-- Keyword DM rules
rules(id UUID PK, keyword, dm_message, is_active, created_at)

-- Prevents duplicate event processing
processed_events(id UUID PK, event_id UNIQUE, processed_at, payload JSONB)

-- DM job queue with retry state
dm_jobs(id UUID PK, rule_id FK, user_id, event_id, status,
        dm_id, attempt_count, next_retry_at, error_message,
        created_at, updated_at,
        UNIQUE(user_id, rule_id))

-- Aggregate counters
stats(id PK, sent, failed, queued, duplicates_blocked, updated_at)
```

---

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `DATABASE_URL` | Async PostgreSQL URL | `postgresql+asyncpg://...` |
| `DATABASE_URL_SYNC` | Sync PostgreSQL URL (Celery) | `postgresql+psycopg2://...` |
| `REDIS_URL` | Redis connection URL | `redis://localhost:6379/0` |
| `CELERY_BROKER_URL` | Celery broker | `redis://localhost:6379/0` |
| `CELERY_RESULT_BACKEND` | Celery results | `redis://localhost:6379/1` |
| `WEBHOOK_SECRET` | HMAC secret for webhook verification | *(required)* |
| `PSEUDOGRAM_API_URL` | Base URL for Pseudogram API | `http://localhost:8001` |
| `MAX_RETRY_ATTEMPTS` | Max DM send retries | `5` |
| `RETRY_BASE_DELAY_SECONDS` | Base backoff delay | `60` |
| `LOG_LEVEL` | Logging level | `INFO` |
