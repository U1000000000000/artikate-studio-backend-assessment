# Section 1: Diagnose a Broken System

## Incident investigation log

1. First, I validated whether the regression came from Python CPU or database I/O by profiling the endpoint under realistic payload size (200+ orders). Since timeout behavior appears only for high-cardinality users, I treated this as a probable query-shape issue rather than a constant-time serialization overhead.
2. I profiled `/api/orders/summary/` using django-silk and compared two execution paths in the same codebase: a deliberately broken path and an optimized path. The profiler evidence is committed in `evidence/section1_silk_evidence.md`.
3. I inspected relation access patterns in the service layer and focused on repeated access to `order.lines` inside loops, because this is a common source of hidden N+1 behavior.
4. I confirmed the root cause by correlating SQL query count with number of parent rows. Query count scaled with order count in broken mode, which is a canonical N+1 signature.
5. I implemented and re-profiled a fix based on `prefetch_related` and field narrowing (`only`) to reduce row payload and remove per-order relation round-trips.

## Root-cause category and justification

- Category: N+1 query regression.
- Why: in broken mode, code fetches parent `Order` rows once, then issues one extra query per order when reading `order.lines.all()`.
- Evidence: django-silk captured 251 SQL queries in broken mode vs 2 in optimized mode (99.20% query reduction) for the same dataset (250 orders, 4 lines each).

## Reproduction and fix

- Reproduction path: `apps.orders.services.get_orders_summary_broken`
- Fixed path: `apps.orders.services.get_orders_summary_optimized`

At the ORM level, `prefetch_related` executes a separate batched query for all matching `OrderLine` rows and populates Django's relation cache. During iteration, relation access is served from memory instead of generating per-parent SQL calls. At the database level, this removes repeated point lookups and replaces them with one set-oriented fetch, which is exactly why tail latency drops as order volume increases.

# Section 2: SIGKILL and in-flight task handling

If a Celery worker is SIGKILL'd while processing an email task, the critical detail is acknowledgement timing. With `CELERY_TASK_ACKS_LATE=True`, the broker is not acknowledged at task start; acknowledgement happens only after successful completion. If the worker dies before ack, the message stays unacknowledged and can be delivered again after Redis visibility timeout. In this implementation, I also use `CELERY_TASK_REJECT_ON_WORKER_LOST=True` and `CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 3600}` so worker loss does not silently consume a task.

That addresses message durability, but not business-level exactly-once semantics. A redelivered task can execute twice unless provider calls are idempotent. To reduce that risk, I persist queue state in `EmailJob` and move terminal failures into `DeadLetterEmail` rather than dropping them. Retry behavior is explicit: transient provider failure returns retry with exponential backoff; permanent failure transitions to dead-letter after `max_attempts`.

If a SIGKILL happens mid-provider call, the broker can redeliver and the job may be attempted again. Therefore the correct production hardening is an idempotency key (for example, `job_id` as external dedupe key) enforced by the email provider or an application outbox table with uniqueness guarantees. In short: this design is crash-tolerant (no silent job loss), and with idempotency it can also be duplicate-safe.

# Section 3: Failure modes of thread-local tenant scoping in async Django

Thread-local storage is unsafe for async request isolation because ASGI servers can run multiple coroutines on the same OS thread. Thread-local state is bound to the thread, not the coroutine. Under concurrent interleaving, one request can overwrite tenant context while another coroutine is still running on that thread, causing cross-tenant leakage.

The safe replacement is Python `contextvars`, which tracks context per task/coroutine execution flow. In this implementation, middleware binds tenant context at request entry and resets it in a `finally` block to guarantee cleanup. That cleanup is essential; without it, a later request could inherit stale tenant state.

I resolve tenant in middleware from one of three sources: explicit header, JWT claim, or subdomain. The ORM `TenantManager.get_queryset()` then enforces automatic scoping by filtering on the current tenant context; if context is missing, it returns `queryset.none()` so accidental unscoped access fails closed.

For async safety beyond request lifecycle, background tasks should receive tenant identity explicitly in task payloads rather than relying on inherited context. Context should never be implicitly assumed across process boundaries (for example Celery workers), because request-local context does not propagate there.

# Section 4: Written Architecture Review

I answered Question A and Question B.

## Question A: Django Admin Performance (approx. 250 words)

If a Django admin changelist is slow at 500,000+ rows, primary-key indexing alone is rarely enough. I would investigate three concrete causes.

First, relation-driven N+1 in changelist rendering. `list_display` often includes FK-derived fields (`obj.user.email`, `obj.company.name`) and each row can trigger extra queries unless joins are preloaded. The fix is `list_select_related` on the `ModelAdmin` and, where needed, overriding `get_queryset()` with `select_related()` and targeted `prefetch_related()` for M2M. This converts per-row round-trips into set-based fetches.

Second, expensive count and pagination behavior. Django admin paginator issues a `COUNT(*)` for total pages, which can be expensive on very large filtered datasets. I would override `get_paginator()` to use a custom paginator with estimated counts (for Postgres, reading planner statistics) or cached counts for stable filters. I would also reduce default page size and ensure admin filters/search do not force sequential scans.

Third, costly search and ordering choices. `search_fields` with `icontains` on large text columns can ignore indexes and degrade quickly. I would replace broad text search with selective fields, prefix lookups when possible, and in Postgres add trigram indexes if fuzzy search is required. On ordering, I would avoid non-indexed computed fields in `ordering` and instead annotate precomputed sortable values in `get_queryset()`.

I would validate each fix with Django Debug Toolbar or Silk query timing and Postgres `EXPLAIN ANALYZE` to ensure we reduce both query count and scan cost.

## Question B: Pagination Trade-offs (approx. 240 words)

Offset pagination (`LIMIT ... OFFSET ...`) is straightforward, easy to reason about, and supports direct page jumps (for example, page 40). It works well for small datasets or internal tools where consistency drift is acceptable. The downside at scale is database work: deep offsets require scanning/skipping many rows, so latency grows with page depth. In high-write systems, offset also creates unstable user experience: inserts/deletes between requests can shift row positions, causing duplicates or missing items in mobile infinite scroll.

Cursor pagination anchors traversal to a stable sort key (for example `created_at, id`) and asks for "next items after cursor X." This avoids deep offset scans and gives stable continuation under concurrent inserts. For infinite scroll feeds, cursor pagination is usually superior because it preserves continuity and performance as data volume grows.

Cursor pagination does trade away random access. You cannot naturally jump to page 40 without walking cursors, and debugging is slightly harder because cursors are opaque tokens. It also requires deterministic ordering with a unique tie-breaker (for example `ORDER BY created_at DESC, id DESC`) to avoid duplicate windows.

My choice: for user-facing APIs with frequent writes and infinite scroll, cursor pagination is the default. For back-office reporting where users need random page jumps and write rate is low, offset pagination can still be acceptable. I would document the consistency model explicitly so clients know whether "new inserts may appear between pages" is expected behavior.
