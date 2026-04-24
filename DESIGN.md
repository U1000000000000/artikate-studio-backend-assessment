# Section 2: Rate-Limited Async Job Queue Design

## Problem constraints

- Provider limit: 200 emails per minute.
- Burst traffic: up to 2,000 requests in under 10 seconds.
- Reliability: no job loss on worker crash mid-run.
- Failure handling: retries with backoff and dead-letter for permanently failing jobs.

## Architecture options considered

### Option 1: Celery + Redis (chosen)

Pros:
- Mature worker model, retry primitives, visibility timeout support.
- Native delayed retry and task-state tracking.
- Redis is a strong fit for both broker and atomic rate-limiter state.

Cons:
- Extra operational moving parts (worker + Redis).
- Requires careful tuning of prefetch and acknowledgement settings.

### Option 2: Django Q

Pros:
- Simpler setup for Django-centric projects.

Cons:
- Smaller ecosystem and less operational familiarity in most teams.
- Less flexibility around queue behavior under high-burst workloads.

### Option 3: Custom queue implementation

Pros:
- Tailored behavior.

Cons:
- Reinvents reliability primitives already solved by Celery.
- Higher correctness risk under crash/retry edge cases.

## Chosen implementation

- Queue storage and broker: Redis.
- Worker runtime: Celery tasks in `apps.queueing.tasks`.
- Durable job state: Django model `EmailJob`.
- Dead-letter queue: Django model `DeadLetterEmail`.

Flow:
1. API creates `EmailJob(status=queued)`.
2. Celery task picks a job and asks rate limiter for permission.
3. If denied, task retries shortly without `sleep`.
4. If provider fails transiently, task retries with exponential backoff.
5. If retries are exhausted, job is moved to dead-letter.
6. On success, job is marked `sent`.

## Rate limiter strategy

Chosen algorithm: Sliding window via Redis sorted set.

Why this choice:
- Better fairness than fixed window at boundaries.
- Better behavior under bursty traffic than coarse windows.
- Simpler to reason about than token bucket refill when validating rolling windows.

Atomicity guarantee:
- A Lua script executes as a single Redis operation:
  - `ZREMRANGEBYSCORE` removes expired events.
  - `ZCARD` computes current window count.
  - `ZADD` inserts current event only if under limit.
  - `PEXPIRE` sets key TTL.

Redis failure mode:
- Current default is fail-closed (`RATE_LIMIT_FAIL_OPEN=0`) to avoid violating provider contracts.
- Can be switched to fail-open with environment config if business priority changes.

## Crash and in-flight task behavior

Celery settings used:
- `CELERY_TASK_ACKS_LATE = True`
- `CELERY_TASK_REJECT_ON_WORKER_LOST = True`
- `CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 3600}`
- `CELERY_WORKER_PREFETCH_MULTIPLIER = 1`

Expected behavior on SIGKILL:
- With late ack enabled, unacknowledged tasks are re-delivered after visibility timeout.
- This avoids silent loss of in-flight jobs when a worker dies unexpectedly.
- Job model state plus idempotency checks should be used to make retries safe in production.

## Trade-offs and future hardening

- Current implementation keeps dead-letter state in relational DB for inspectability.
- For very high throughput, dead-letter stream could move to Kafka or a dedicated Redis stream.
- Add idempotency key constraints and provider dedupe keys to avoid duplicate sends after retries.
- Add periodic sweeper to requeue stale `processing` jobs that exceed timeout.
