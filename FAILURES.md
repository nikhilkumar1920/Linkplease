# Failure Modes & Recovery Strategies

This document catalogs every known failure mode in the DM Automation Service, the expected behavior, and how the system recovers.

---

## 1. Duplicate Webhook Events

**Scenario:** The external platform sends the same webhook event more than once (common in at-least-once delivery systems).

**System Behavior:**
- The `processed_events` table has a UNIQUE constraint on `event_id`
- On the second delivery, an `IntegrityError` is raised and caught
- The duplicate is silently discarded
- `stats.duplicates_blocked` is incremented

**Recovery:** Automatic — no manual intervention needed.

---

## 2. Duplicate DM for Same User + Rule

**Scenario:** Two different events (different `event_id`) from the same user both match the same rule, e.g., a user comments "PRICE?" on two different posts.

**System Behavior:**
- The `dm_jobs` table has a UNIQUE constraint on `(user_id, rule_id)`
- Application-level check with a SELECT before INSERT
- If a job already exists for that pair, it is skipped
- `stats.duplicates_blocked` is incremented

**Recovery:** Automatic — user receives the DM only once.

---

## 3. Pseudogram API Rate Limiting (429)

**Scenario:** The Pseudogram API returns HTTP 429 Too Many Requests.

**System Behavior:**
- `DmJob.status` set back to `queued`
- `next_retry_at` set to `now + base_delay * 2^attempt_count`
- Celery Beat polls every 30 seconds and re-dispatches the job when due

**Retry Schedule (base=60s):**
| Attempt | Delay   | Cumulative Wait |
|---------|---------|-----------------|
| 1       | 60s     | 1 min           |
| 2       | 120s    | 3 min           |
| 3       | 240s    | 7 min           |
| 4       | 480s    | 15 min          |
| 5       | 960s    | 31 min          |

After 5 attempts: job marked `failed`.

**Recovery:** Automatic via Celery Beat scheduler.

---

## 4. Pseudogram API Server Error (500)

**Scenario:** The Pseudogram API returns HTTP 500 Internal Server Error.

**System Behavior:** Same as rate limiting — exponential backoff retry.

**Recovery:** Automatic.

---

## 5. Pseudogram API Permanent Failure (400)

**Scenario:** The Pseudogram API returns HTTP 400 Bad Request (invalid user_id, message too long, etc.).

**System Behavior:**
- `DmJob.status` set to `failed`
- `error_message` stores the API response body
- No retry scheduled
- `stats.failed` incremented

**Recovery:** Manual — review the error message, fix the rule or user data, and manually re-queue if needed.

---

## 6. Celery Worker Crash Mid-Task

**Scenario:** Worker process dies while processing a DM job (SIGKILL, OOM, etc.).

**System Behavior:**
- `task_acks_late=True`: Celery only acknowledges the task after successful completion
- `task_reject_on_worker_lost=True`: Task is re-queued if worker loses connection
- `next_retry_at` in `dm_jobs` means Beat will re-dispatch jobs that were in-flight

**Recovery:** Automatic — task is re-queued by Celery broker, and Beat ensures no job is permanently lost.

---

## 7. All Workers Down (Extended Outage)

**Scenario:** All Celery workers are offline for an extended period.

**System Behavior:**
- New webhooks still return 200 immediately (API is unaffected)
- DM jobs accumulate in `queued` state with `next_retry_at` set
- When workers come back online, Beat immediately polls and re-dispatches all overdue jobs

**Recovery:** Automatic — no jobs are lost. They are recovered from the database, not just from Redis.

---

## 8. Database Connection Failure (API)

**Scenario:** PostgreSQL is unreachable when an API request arrives.

**System Behavior:**
- SQLAlchemy raises `OperationalError`
- FastAPI global exception handler catches it
- Returns HTTP 500 to caller
- Connection pool retries on next request (`pool_pre_ping=True`)

**Recovery:** Automatic once DB comes back online.

---

## 9. Redis / Celery Broker Unavailable

**Scenario:** Redis goes down while workers or the API are running.

**System Behavior (API):**
- Webhook endpoint: `send_dm_task.delay()` raises `KombuError`
- The webhook handler does NOT catch this — the webhook returns 500
- The event IS stored in `processed_events` (flush already happened)

**Known Issue:** This creates a window where the event is recorded but the Celery task was never dispatched. Beat polling does NOT re-dispatch jobs with `next_retry_at=NULL` (first-time jobs).

**Mitigation / Manual Recovery:**
```sql
-- Find jobs stuck in queued with no retry time and no attempts
SELECT id FROM dm_jobs 
WHERE status = 'queued' 
  AND attempt_count = 0 
  AND next_retry_at IS NULL 
  AND created_at < NOW() - INTERVAL '5 minutes';
```
Then re-dispatch manually or set `next_retry_at = NOW()` for Beat to pick them up.

---

## 10. Delivery Reconciliation — DM Stuck in SENDING

**Scenario:** A DM was sent (202 received, dm_id stored) but the worker crashed before updating the status to `delivered`.

**System Behavior:**
- Job remains in `sending` status with `dm_id` set
- Celery Beat runs `reconcile_deliveries_task` every 2 minutes
- It calls `GET /v1/dm/{dm_id}` and updates status accordingly

**Recovery:** Automatic within ~2 minutes.

---

## 11. comment.deleted Race Condition

**Scenario:** A `comment.deleted` event arrives while a `send_dm` Celery task is already executing for that event's jobs.

**System Behavior:**
- The webhook handler sets matching jobs to `cancelled`
- The in-flight Celery task checks `job.status` before sending
- If status is `cancelled` at read time, the task exits without sending
- **Race window:** If the task already passed the status check and is in the HTTP call to Pseudogram, the DM may still be sent

**Mitigation:** This window is narrow (only during the actual HTTP call). The `Idempotency-Key` header on the Pseudogram API call ensures no double sends even if the task retries.

---

## 12. Pseudogram API DM Never Delivered

**Scenario:** Pseudogram returns 202 (accepted) but the DM is never actually delivered.

**System Behavior:**
- `reconcile_deliveries_task` polls `GET /v1/dm/{dm_id}` every 2 minutes
- If Pseudogram reports status `failed`, job is reset to `queued` and retried
- If Pseudogram reports `pending` indefinitely, job stays in `sending` until manual intervention

**Mitigation:** Monitor jobs in `sending` status older than a reasonable threshold (e.g., 1 hour):
```sql
SELECT * FROM dm_jobs 
WHERE status = 'sending' 
  AND updated_at < NOW() - INTERVAL '1 hour';
```

---

## 13. Invalid Webhook Signature

**Scenario:** An attacker or misconfigured sender posts to `/webhook` with a wrong signature.

**System Behavior:**
- Returns HTTP 401 Unauthorized immediately
- Request body is never parsed
- Event is never recorded in `processed_events`

**Recovery:** N/A — security rejection.

---

## Summary Table

| Failure | Auto-Recovery | Manual Action Required |
|---------|---------------|----------------------|
| Duplicate webhook | ✅ Yes | None |
| Duplicate DM (same user+rule) | ✅ Yes | None |
| Pseudogram 429 | ✅ Yes (Beat retry) | None |
| Pseudogram 500 | ✅ Yes (Beat retry) | None |
| Pseudogram 400 | ❌ No (permanent) | Review error, fix rule |
| Worker crash | ✅ Yes (ack_late + Beat) | None |
| All workers down | ✅ Yes (Beat on restart) | None |
| DB connection failure | ✅ Partial (pool retry) | None for transient |
| Redis down during webhook | ⚠️ Partial | Re-dispatch stuck jobs |
| DM stuck in SENDING | ✅ Yes (reconcile) | None if < 1hr |
| comment.deleted race | ⚠️ Narrow window | Monitor idempotency |
| Indefinite pending DM | ❌ No | Manual DB intervention |
| Invalid signature | ✅ Yes (rejected) | Investigate sender |
