# shop

A learning e-commerce project built the "grown-up" way: FastAPI + PostgreSQL + Redis +
S3-compatible storage, all in Docker.

## Quick start (Ubuntu)

```bash
./scripts/install-docker.sh                 # once; then log out and back in
./shop.sh up                                # build and start everything
./shop.sh admin admin@example.com S3cret!pw # create the first admin
```

- API: http://localhost:8000
- Swagger: http://localhost:8000/docs (click **Authorize**, log in with email + password)
- Database from the host (DBeaver/psql): `localhost:5433`, credentials in `.env`
- Object storage (S3 API, also serves images): http://localhost:8333

All commands: `./shop.sh help`

## Services

| Service | Image | Purpose |
|---|---|---|
| `db` | postgres:16 | main database |
| `redis` | redis:7 | refresh-token allow-list (later: cache, sessions, carts) |
| `s3` | SeaweedFS | S3-compatible storage for product images |
| `api` | built from `backend/` | FastAPI application |

The storage backend is swappable: the app only speaks the S3 API (boto3). To use AWS S3,
Cloudflare R2 or anything else, change the `S3_*` settings in `.env`.

## API overview

| Area | Endpoints | Access |
|---|---|---|
| Auth | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` | public |
| Users | `GET /users/me` | logged in |
| Categories | `GET /categories`, `GET /categories/{slug}` | public |
| | `POST`, `PATCH /{id}`, `DELETE /{id}` | admin |
| Products | `GET /products` (search, filters, sorting, pagination), `GET /products/{slug}` | public |
| | `POST`, `PATCH /{id}`, `DELETE /{id}` | admin |
| Images | `POST /products/{id}/images`, `DELETE /products/{id}/images/{image_id}` | admin |

### Auth design

- Passwords hashed with Argon2id
- Short-lived **access** token (15 min) + long-lived **refresh** token (7 days), both JWT
- Refresh tokens are allow-listed in Redis by `jti`: each one works **exactly once**
  (rotation), and logout revokes it server-side
- Login returns the same error for "unknown email" and "wrong password", with equal timing,
  so the API does not reveal which emails are registered

### Images

- JPEG, PNG and WebP only — detected by file signature, not the client's `Content-Type`
- Size limit `MAX_IMAGE_SIZE_MB` (default 5), at most 10 images per product
- Objects are publicly readable; writing requires credentials

## Project layout

```
docker-compose.yml        # db, redis, s3, api
.env.example              # settings template (.env is created and kept in sync automatically)
shop.sh                   # docker compose wrapper
infra/seaweedfs/s3.json   # storage credentials and anonymous read access
backend/
  app/
    main.py               # FastAPI entry point
    config.py             # settings from env
    db.py                 # async SQLAlchemy engine + session
    storage.py            # S3 client wrapper
    cli.py                # management commands (create-admin)
    core/                 # security (hashing, JWT), redis
    api/                  # routers: health, auth, categories, products
    models/               # ORM models
    schemas/              # request/response models
  alembic/                # migrations
  tests/                  # pytest integration tests
```

## Tests

```bash
./shop.sh test
```

Tests run against real services but never touch dev data: a separate `<db>_test` database
(migrated with the real Alembic migrations), Redis DB 15 and a `<bucket>-test` bucket.
State is wiped before every test.

## Schema change workflow

1. Change a model in `backend/app/models/`
2. `./shop.sh migration "what changed"` — Alembic autogenerates a migration
3. Review the file in `backend/alembic/versions/` (autogenerate is not omniscient!)
4. `./shop.sh migrate`

## Roadmap

- [x] Stage 1 — skeleton: compose, FastAPI, health checks, migrations, tests
- [x] Stage 2 — users (JWT), catalog, product images in S3 storage
- [ ] Stage 3 — cart, orders, Celery + RabbitMQ
- [ ] Stage 4 — e2e tests (Playwright), CI on GitHub Actions
- [ ] Stage 5 — payments in test mode
- [ ] Stage 6 — deploy: VPS, nginx, SSL, Cloudflare, monitoring
- [ ] Stage 7 — extract payments and notifications into separate services
