# Artikate Studio Backend Assessment Submission

This repository implements all required sections of the backend assessment.

## Sections covered

- Section 1: Broken system diagnosis with N+1 reproduction and optimized fix
- Section 2: Rate-limited async queue with Celery + Redis, retries, and dead-letter handling
- Section 3: Automatic multi-tenant ORM isolation via middleware-bound tenant context
- Section 4: Written architecture answers in the required format and depth

## Tech stack

- Python 3.13+
- Django 5.x
- Celery 5.x
- Redis 5.x
- django-silk
- fakeredis

## Quick setup (clean environment)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
```

## Run tests

```bash
python manage.py test
```

## Local runtime

1. Start Redis (Docker example)

```bash
docker run --rm -p 6379:6379 redis:7
```

2. Start Django API

```bash
python manage.py runserver
```

3. Start Celery worker

```bash
celery -A config worker -l info
```

## Section 1 profiling evidence

Generate profiler evidence (django-silk):

```bash
python manage.py generate_section1_evidence
```

Generated artifact:

- `evidence/section1_silk_evidence.md`

## Endpoint summary

- `GET /health/`
- `GET /api/orders/summary/?customer_id=<id>&mode=broken`
- `GET /api/orders/summary/?customer_id=<id>&mode=optimized`
- `POST /api/queue/enqueue/`
- `GET /api/queue/jobs/<job_id>/`
- `GET /api/tenancy/orders/`
- `GET /silk/`

## Tenant resolution behavior

Tenant context is resolved in this order:

1. `X-Tenant-Slug` header
2. JWT bearer token claim `tenant_slug` in `Authorization: Bearer <token>`
3. Subdomain from request host

## Required assessment files

- `DESIGN.md` (Section 2 architecture and trade-offs)
- `ANSWERS.md` (Sections 1, 2, 3, and Section 4 written responses)
- `evidence/section1_silk_evidence.md` (Section 1 profiler evidence)

## Submission checklist

- [x] All four required sections implemented
- [x] Tests pass from a clean environment (`python manage.py test`)
- [x] Section 1 profiler evidence included
- [x] Section 2 design rationale documented
- [x] Written answers labeled by section
- [x] No secrets committed
