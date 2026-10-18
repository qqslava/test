# shop

A learning e-commerce project built the "grown-up" way: FastAPI + PostgreSQL + Redis in Docker.

## Quick start (Ubuntu)

```bash
./scripts/install-docker.sh   # once; then log out and back in
./shop.sh up                  # build and start everything
```

- API: http://localhost:8000
- Swagger: http://localhost:8000/docs
- Database from the host (DBeaver/psql): `localhost:5433`, credentials in `.env`

All commands: `./shop.sh help`

## Project layout

```
docker-compose.yml        # db, redis, api
.env.example              # settings template (.env is created automatically)
shop.sh                   # docker compose wrapper
backend/
  app/
    main.py               # FastAPI entry point
    config.py             # settings from env
    db.py                 # async SQLAlchemy engine + session
    api/health.py         # /health (liveness), /health/ready (db + redis)
    models/               # ORM models
  alembic/                # migrations
  tests/                  # pytest (integration, against real Postgres and Redis)
```

## Schema change workflow

1. Change a model in `backend/app/models/`
2. `./shop.sh migration "what changed"` — Alembic autogenerates a migration
3. Review the file in `backend/alembic/versions/` (autogenerate is not omniscient!)
4. `./shop.sh migrate`

## Roadmap

- [x] Stage 1 — skeleton: compose, FastAPI, health checks, migrations, tests
- [ ] Stage 2 — users (JWT) and catalog, product images in MinIO
- [ ] Stage 3 — cart, orders, Celery + RabbitMQ
- [ ] Stage 4 — tests (API + Playwright e2e), CI on GitHub Actions
- [ ] Stage 5 — payments in test mode
- [ ] Stage 6 — deploy: VPS, nginx, SSL, Cloudflare, monitoring
- [ ] Stage 7 — extract payments and notifications into separate services
