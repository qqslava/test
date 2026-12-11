# shop

A learning e-commerce project built the "grown-up" way: FastAPI + PostgreSQL + Redis +
S3-compatible storage + Celery/RabbitMQ, all in Docker.

## Quick start (Ubuntu)

```bash
./scripts/install-docker.sh                 # once; then log out and back in
./shop.sh up                                # build and start everything
./shop.sh admin admin@example.com 'S3cret!pw' # create the first admin
./shop.sh seed                              # optional: demo catalog, reviews, order history
```

Log in on the storefront with the admin account and open **Admin** in the header.

**How everything works and how to add features: [docs/GUIDE.md](docs/GUIDE.md).**

- Storefront: http://localhost:8080
- API: http://localhost:8000
- Swagger: http://localhost:8000/docs (click **Authorize**, log in with email + password)
- Database from the host (DBeaver/psql): `localhost:5433`, credentials in `.env`
- Object storage (S3 API, also serves images): http://localhost:8333
- Outgoing email (Mailpit): http://localhost:8025
- RabbitMQ management: http://localhost:15672 (credentials in `.env`)

All commands: `./shop.sh help`

## Services

| Service | Image | Purpose |
|---|---|---|
| `db` | postgres:16 | main database |
| `redis` | redis:7 | refresh-token allow-list, shopping carts |
| `s3` | SeaweedFS | S3-compatible storage for product images |
| `rabbitmq` | rabbitmq:4 | message broker for background jobs |
| `mailpit` | Mailpit | fake SMTP server with a web UI that catches all emails |
| `api` | built from `backend/` | FastAPI application |
| `worker` | same image | Celery worker: sends emails |
| `beat` | same image | Celery scheduler: cancels unpaid orders every minute |
| `web` | nginx | serves the storefront, proxies `/api` to the backend |
| `e2e` | built from `e2e/` | Playwright browser tests (only with `./shop.sh e2e`) |

The storage backend is swappable: the app only speaks the S3 API (boto3). To use AWS S3,
Cloudflare R2 or anything else, change the `S3_*` settings in `.env`.

## API overview

| Area | Endpoints | Access |
|---|---|---|
| Auth | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` | public |
| Users | `GET /users/me` | logged in |
| Categories | `GET /categories`, `GET /categories/tree`, `GET /categories/{slug}` (breadcrumbs, children) | public |
| | `POST`, `PATCH /{id}`, `DELETE /{id}` | admin |
| Brands, attributes | `GET /brands`, `GET /attributes` | public |
| | `POST`, `PATCH /{id}`, `DELETE /{id}` | admin |
| Products | `GET /products` (search, category subtree, brand/spec/price filters, sorting, pagination) | public |
| | `GET /products/facets` (filter sidebar with counts), `GET /products/{slug}` | public |
| | `GET /products?visibility=hidden\|all`, `max_stock`; `POST`, `PATCH /{id}`, `DELETE /{id}` | admin |
| Images | `POST /products/{id}/images`, `PUT /products/{id}/images/order`, `DELETE /products/{id}/images/{image_id}` | admin |
| Reviews | `GET /products/{slug}/reviews` | public |
| | `PUT`, `DELETE /products/{slug}/reviews/mine` | logged in |
| | `DELETE /reviews/{id}` (moderation) | admin |
| Cart | `GET /cart`, `PUT /cart/items/{product_id}`, `DELETE /cart/items/{product_id}`, `DELETE /cart` | logged in |
| Orders | `POST /orders` (checkout), `GET /orders`, `GET /orders/{id}`, `POST /orders/{id}/cancel` | logged in |
| | `GET /orders?all_users=true`, `PATCH /orders/{id}/status` | admin |
| Admin panel | `GET /admin/stats`, `GET /admin/orders` (search), `GET /admin/orders/{id}`, `GET /admin/users`, `PATCH /admin/users/{id}`, `GET /admin/reviews` | admin |
| | `GET /admin/products/export.csv`, `POST /admin/products/import?dry_run=` | admin |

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

### Orders

```
pending ──► paid ──► shipped ──► completed
   │          │
   └──────────┴──► cancelled   (stock is returned)
```

- **Checkout reserves stock.** Product rows are locked with `SELECT ... FOR UPDATE`
  (always in id order, so concurrent checkouts can't deadlock). Two buyers racing for the
  last unit: one gets the order, the other a clean `409`. There's a test for exactly that,
  and it fails if the lock is removed.
- **Unpaid orders expire** after `ORDER_PAYMENT_TTL_MINUTES` (default 30): a periodic Celery
  task cancels them and returns the stock.
- **Orders are snapshots.** Name and price are copied at purchase time; later catalog
  changes or even deleting the product don't rewrite order history.
- Customers can cancel only their own **pending** orders; admins drive the rest of the
  lifecycle. Illegal transitions return `409`.
- Every status change emails the customer via a background task. The task receives the
  status of the event, so a delayed "order received" email never turns into "order paid".

### Cart

Lives in Redis (`cart:{user_id}` hash, expires after 30 days of inactivity). Prices are
never stored in the cart — they're always read fresh, so the cart can't lock in a stale
price. Lines that went out of stock or were removed from the catalog are flagged, and
checkout is blocked until they're fixed.

## Project layout

```
docker-compose.yml        # all services
.env.example              # settings template (.env is created and kept in sync automatically)
shop.sh                   # docker compose wrapper
infra/seaweedfs/s3.json   # storage credentials and anonymous read access
backend/
  app/
    main.py               # FastAPI entry point
    config.py             # settings from env
    db.py                 # async SQLAlchemy engine + session
    storage.py            # S3 client wrapper
    email.py              # email backends: smtp / console / memory
    worker.py             # Celery app + beat schedule
    tasks.py              # background tasks
    cli.py                # management commands (create-admin, seed-demo)
    demo/                 # demo catalog and generated product pictures
    core/                 # security (hashing, JWT), redis
    services/             # business logic: catalog filters/facets, cart, orders, reviews, CSV
    api/                  # routers: health, auth, categories, brands, attributes,
                          #          products, reviews, cart, orders, admin
    models/               # ORM models
    schemas/              # request/response models
  alembic/                # migrations
  tests/                  # pytest integration tests
frontend/                 # storefront + admin: index.html, styles.css, js/ (views/, admin/)
e2e/                      # Playwright tests + their Dockerfile
postman/                  # Postman collection + environment + fixtures (run: ./shop.sh postman)
infra/nginx/              # nginx config for the storefront
.github/workflows/        # CI
docs/GUIDE.md             # how everything works + recipes for adding features
```

## Storefront

Home page with deals and top-rated products, a catalog mega-menu, category pages with
subcategory tiles and a filter sidebar, search, product pages with gallery, characteristics
and reviews, cart and checkout, order history. Works on phones too.

**Admin panel** (`#/admin`, admins only): dashboard with revenue and low stock, products with
inline price/stock edits and bulk actions, product form with characteristics and photo
upload/reordering, category tree, brands, characteristics, orders with status actions,
review moderation, customers (roles, blocking), CSV import/export for bulk edits in Excel.
Details: [docs/GUIDE.md § 3.13](docs/GUIDE.md#313-admin-panel--frontendjsadmin-apiadminpy).

A single-page app in plain JavaScript modules (`frontend/js/`), no framework and no build step.
nginx serves it and proxies `/api` to FastAPI, so UI and API share one origin (no CORS).
All UI copy is English. Raw API errors are reworded into friendlier messages in the UI.

Every element the tests touch has a `data-testid`, and money values carry a raw
`data-amount` next to the locale-formatted text, so tests don't break on copy, layout
or number formatting changes.

## Tests

```bash
./shop.sh test    # integration tests (API + DB + Redis + storage)
./shop.sh e2e     # browser tests against the running stack
./shop.sh postman # Postman collection via Newman: 313 API requests, ~1700 assertions
```

### Postman collection

`postman/` holds a full API test suite you can open in the Postman app or run headless:
auth edge cases and forged JWTs, validation boundaries, permissions for every role, filters
and facets, the order state machine with stock checks, emails in Mailpit, admin endpoints,
CSV, security probes. It creates its own data and cleans up. See [postman/README.md](postman/README.md).

### Browser (e2e) tests

Playwright + pytest in their own container (nothing to install locally). They drive a real
Chromium through the storefront: search, auth, the full purchase journey, cancellation,
out-of-stock handling, validation. The purchase test also waits for the confirmation email
in Mailpit, so it proves the whole background pipeline works:
API → RabbitMQ → Celery worker → SMTP. If the worker is down, that test fails.

Each test creates its own uniquely named data through the API and deletes it afterwards.
On failure, traces and screenshots land in `e2e/test-results/`; open a trace with
`playwright show-trace <file>.zip` or at https://trace.playwright.dev.

### Integration tests

Tests run against real services but never touch dev data: a separate `<db>_test` database
(migrated with the real Alembic migrations), Redis DB 15 and a `<bucket>-test` bucket.
State is wiped before every test. Emails are captured in memory and Celery tasks run inline,
so tests need neither the broker nor the worker.

## CI

GitHub Actions (`.github/workflows/ci.yml`) runs on every push to `main` and on pull
requests: it starts the full stack with the same compose file, then runs lint, integration
tests, e2e tests and the Postman collection. On failure it prints service logs and uploads
Playwright traces and the Newman JUnit report as an artifact.

## Schema change workflow

1. Change a model in `backend/app/models/`
2. `./shop.sh migration "what changed"` — Alembic autogenerates a migration
3. Review the file in `backend/alembic/versions/` (autogenerate is not omniscient!)
4. `./shop.sh migrate`

## Roadmap

- [x] Stage 1 — skeleton: compose, FastAPI, health checks, migrations, tests
- [x] Stage 2 — users (JWT), catalog, product images in S3 storage
- [x] Stage 3 — cart, orders with stock reservation, Celery + RabbitMQ, emails
- [x] Stage 4 — storefront UI, Playwright e2e tests, CI on GitHub Actions
- [x] Catalog 2.0 — category tree, brands, characteristics, faceted filters, discounts,
      reviews and ratings, storefront redesign, demo data
- [x] Admin panel — content management, orders, moderation, customers, CSV import/export
- [ ] Stage 5 — payments in test mode
- [ ] Stage 6 — deploy: VPS, nginx, SSL, Cloudflare, monitoring
- [ ] Stage 7 — extract payments and notifications into separate services
