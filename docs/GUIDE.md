# How the shop works — and how to extend it

This guide explains every feature: what it does, where the code lives, and the rules it
follows. The second half is a set of step-by-step recipes for adding things.

- [1. Big picture](#1-big-picture)
- [2. Data model](#2-data-model)
- [3. Features](#3-features)
- [4. Storefront (frontend)](#4-storefront-frontend)
- [5. Tests](#5-tests)
- [6. Recipes: adding things](#6-recipes-adding-things)
- [7. Troubleshooting](#7-troubleshooting)

---

## 1. Big picture

```mermaid
flowchart LR
    browser[Browser] -->|"/ and /api"| web[nginx: web]
    web -->|static files| fe[frontend/]
    web -->|"/api/* → /*"| api[FastAPI: api]
    api --> db[(PostgreSQL)]
    api --> redis[(Redis)]
    api --> s3[(SeaweedFS: S3)]
    api -->|tasks| mq[[RabbitMQ]]
    beat[Celery beat] -->|every minute| mq
    mq --> worker[Celery worker]
    worker --> db
    worker -->|SMTP| mail[Mailpit]
    browser -->|product images| s3
```

| Service | What it does | Where |
|---|---|---|
| `web` | Serves the storefront and proxies `/api` to the API (one origin, no CORS) | `infra/nginx/default.conf`, `frontend/` |
| `api` | All business logic, REST API, Swagger at `:8000/docs` | `backend/app/` |
| `db` | PostgreSQL: users, catalog, orders, reviews | migrations in `backend/alembic/versions/` |
| `redis` | Refresh-token allow-list, shopping carts | `backend/app/core/redis.py`, `services/cart.py` |
| `s3` | Product images (any S3-compatible storage) | `backend/app/storage.py` |
| `rabbitmq` | Message broker for background tasks | — |
| `worker` | Runs background tasks (emails, order expiry) | `backend/app/tasks.py` |
| `beat` | Scheduler: puts periodic tasks on the queue | `backend/app/worker.py` |
| `mailpit` | Fake mail server with a UI at `:8025` | — |

### Backend layout

```
backend/app/
  main.py           # creates the FastAPI app, registers routers
  config.py         # every setting, read from env (.env)
  db.py             # async SQLAlchemy engine + session-per-request
  models/           # database tables (SQLAlchemy ORM)
  schemas/          # request/response shapes (Pydantic) — the API contract
  api/              # HTTP endpoints, one router per area
  services/         # business logic that isn't tied to HTTP
  core/             # security (passwords, JWT), Redis client
  storage.py        # S3 wrapper
  tasks.py          # Celery tasks; worker.py = Celery app + schedule
  email.py          # email backends (smtp / console / memory)
  cli.py            # management commands (create-admin, seed-demo)
  demo/             # demo catalog + generated product pictures
```

**The layering rule:** `api/` handles HTTP (parsing, status codes, permissions) and calls
`services/` for anything non-trivial. Services don't know about HTTP; they raise their own
errors (e.g. `OrderError`) that the API layer translates into status codes. That's why the
same checkout logic can be called from a test, a CLI command or a background task.

### Life of a request

`GET /api/products?category=notebooks&brand=asus` from the browser:

1. nginx strips `/api` and forwards `/products?...` to FastAPI.
2. FastAPI runs the dependencies declared by the endpoint: a DB session (`SessionDep`), the
   optional current user from the `Authorization` header (`OptionalUser`), and the filters
   parsed from the query string (`product_filters` in `api/products.py`).
3. `services/catalog.py` turns the filters into SQL conditions; the endpoint runs a count
   query and a page query.
4. The ORM objects are converted to JSON through `ProductOut` (`schemas/catalog.py`), which
   decides exactly which fields leave the server.

---

## 2. Data model

```mermaid
erDiagram
    CATEGORY ||--o{ CATEGORY : "parent of"
    CATEGORY ||--o{ PRODUCT : contains
    BRAND ||--o{ PRODUCT : makes
    PRODUCT ||--o{ PRODUCT_IMAGE : has
    PRODUCT ||--o{ REVIEW : receives
    USER ||--o{ REVIEW : writes
    USER ||--o{ ORDER : places
    ORDER ||--|{ ORDER_ITEM : contains
    PRODUCT ||--o{ ORDER_ITEM : "snapshotted in"
    ATTRIBUTE }o..o{ PRODUCT : "keys of specs JSON"
```

| Table | Notes |
|---|---|
| `users` | `role` is `customer` or `admin`; passwords are Argon2 hashes |
| `categories` | Tree via `parent_id`. `icon` is a storefront icon key, `position` orders menus |
| `brands` | Name + slug; a brand in use can't be deleted |
| `attributes` | Characteristic definitions: `code`, `name`, `unit`, `filterable`, `position` |
| `products` | `price`, optional `old_price` (discount), `stock`, `specs` (JSONB), denormalized `rating_avg`/`rating_count` |
| `product_images` | Object keys in S3; `position` orders the gallery |
| `reviews` | One per user per product, rating 1–5 |
| `orders` / `order_items` | Items copy product name and price at purchase time |

**Rules the database itself enforces** (CHECK constraints, so even buggy code can't break
them): price > 0, stock ≥ 0, `old_price` > `price`, rating 1–5, valid order status,
a category can't be its own parent.

**Money** is `Numeric(10, 2)` in the DB, `Decimal` in Python and a string in JSON
(`"1499.99"`). Never a float.

---

## 3. Features

### 3.1 Accounts and auth — `api/auth.py`, `core/security.py`

- `POST /auth/register` creates a **customer**. Admins are created only from the console:
  `./shop.sh admin EMAIL PASSWORD` (or it promotes an existing user).
- `POST /auth/login` (OAuth2 form: `username` = email) returns two JWTs:
  - **access token**, 15 minutes, sent as `Authorization: Bearer …` on every request;
  - **refresh token**, 7 days, used only to get a new pair at `POST /auth/refresh`.
- Every refresh token's id (`jti`) is stored in Redis. Refreshing deletes it atomically
  (`GETDEL`) and issues a new pair, so **each refresh token works once**. Logout deletes it.
- Login gives the same error and takes the same time for "no such email" and "wrong
  password", so attackers can't find out who is registered.
- Endpoint permissions are declared with dependencies: `CurrentUser` (logged in),
  `AdminUser` (admin), `OptionalUser` (works for guests, shows more to admins).

### 3.2 Category tree — `api/categories.py`, `services/catalog.py`

- Any depth: root → child → grandchild. Products can live at any level.
- **Listing a category includes all its descendants** — a recursive SQL query
  (`subtree_ids`) collects the ids.
- `GET /categories/tree` — nested tree with product counts per branch (for menus).
- `GET /categories/{slug}` — one category with `breadcrumbs` (root first) and `children`.
- Moving a category under itself or its own descendant is refused (409): it would form a
  loop and vanish from every menu.
- A category with subcategories or products can't be deleted (409).

### 3.3 Brands — `api/brands.py`

CRUD for admins. `GET /products?brand=asus&brand=lenovo` filters by brand slugs (several = OR).
Search (`q`) also matches brand names.

### 3.4 Characteristics (attributes and specs)

This is how "RAM: 16 GB", "Screen: 15.6″" work **without a database migration per
characteristic**:

- `attributes` table defines a characteristic: `code` (`ram_gb`), human `name`, `unit`,
  whether it's `filterable`, and display `position`.
- Each product stores values in `specs`, a JSONB dict keyed by code:
  `{"ram_gb": 16, "cpu": "Core i5", "screen_in": 15.6}`.
- On create/update the API checks that every key is a known attribute code (422 otherwise).
- A GIN index on `specs` keeps spec filters fast.
- The storefront fetches `GET /attributes` once to show names/units and sorts specs by
  `position` (JSONB doesn't preserve key order).

### 3.5 Filters and facets — `services/catalog.py`

`GET /products` and `GET /products/facets` accept the same filters:

| Param | Meaning |
|---|---|
| `q` | text search in name, description, brand |
| `category` | category slug, includes subcategories |
| `brand` | brand slug, repeatable |
| `spec.<code>` | characteristic value, repeatable: `spec.ram_gb=16&spec.ram_gb=32` |
| `min_price`, `max_price` | price range |
| `in_stock` | `true` / `false` |
| `on_sale` | only discounted products |
| `sort` (list only) | `newest`, `price_asc`, `price_desc`, `name`, `rating`, `discount` |
| `limit`, `offset` (list only) | pagination |

Logic: values of **one** filter are OR-ed (ASUS or Lenovo), **different** filters are AND-ed
(ASUS and 16 GB).

`/products/facets` returns the sidebar data: brands, each filterable characteristic and the
price range, **each value with a count**. The key rule: each facet is counted with all
filters applied *except its own*. So after ticking ASUS, the brand list still shows how
many Lenovo products you'd get by adding Lenovo, while the RAM counts already reflect ASUS
only. Characteristics that no matching product has are omitted, so a phone category doesn't
show "GPU" filters.

### 3.6 Products, discounts, images — `api/products.py`

- Inactive products (`is_active=false`) are invisible to everyone except admins (same 404
  as a missing product).
- Discount: set `old_price` higher than `price`; the API returns `discount_percent`.
  `old_price: null` in a PATCH removes the discount.
- Images: `POST /products/{id}/images` (admin). JPEG/PNG/WebP only, detected from the file's
  bytes, not from what the client claims; up to 5 MB; up to 10 per product. Files are
  publicly readable; deleting a product deletes its files.

### 3.7 Reviews and ratings — `api/reviews.py`, `services/reviews.py`

- `PUT /products/{slug}/reviews/mine` creates or replaces the current user's review
  (201 / 200). `DELETE …/mine` removes it. Admins can delete any review: `DELETE /reviews/{id}`.
- Authors are shown by full name, or a masked email (`ol***`).
- `products.rating_avg` / `rating_count` are **denormalized**: recalculated in the same
  transaction as the review change, with the product row locked (`SELECT … FOR UPDATE`), so
  parallel reviews can't produce a wrong average. That makes "sort by rating" a plain
  column sort instead of aggregating all reviews on every catalog request.

### 3.8 Cart — `api/cart.py`, `services/cart.py`

- Stored in Redis as a hash `cart:{user_id}` → `{product_id: quantity}`, expiring after
  30 days of inactivity.
- Prices are never stored in the cart; they're always read fresh from the DB.
- Lines whose product disappeared or ran short are flagged (`issue`), and `can_checkout`
  turns false until they're fixed.

### 3.9 Orders — `api/orders.py`, `services/orders.py`

```mermaid
stateDiagram-v2
    [*] --> pending: checkout (stock reserved)
    pending --> paid
    pending --> cancelled: customer / admin / 30 min timeout
    paid --> shipped
    paid --> cancelled: admin (stock returned)
    shipped --> completed
    cancelled --> [*]
    completed --> [*]
```

- **Checkout reserves stock** by locking the product rows (`SELECT … FOR UPDATE`, always in
  id order so two checkouts can't deadlock). Two buyers racing for the last unit: one gets
  the order, the other a 409. A test proves it (and fails if the lock is removed).
- Items copy the product name and price: later price changes or product deletion don't
  rewrite order history.
- Cancelling returns stock with `stock = stock + n` in SQL (never read-modify-write).
- Customers cancel only their own **pending** orders; admins move orders through the state
  machine with `PATCH /orders/{id}/status`. Anything not drawn above → 409.
- Someone else's order returns 404, not 403, so its existence isn't confirmed.

### 3.10 Background jobs and email — `tasks.py`, `worker.py`, `email.py`

- Every status change enqueues `send_order_email(order_id, status)`. The status is passed
  in, not read later: a queued "received" email must still say "received" even if the order
  was paid before the worker got to it.
- `cancel_expired_orders` runs every minute (beat) and cancels pending orders older than
  `ORDER_PAYMENT_TTL_MINUTES`. Stale runs expire instead of piling up while the worker is down.
- Tasks are acknowledged after they finish (`acks_late`): if the worker crashes mid-task,
  RabbitMQ delivers it again.
- Email backends: `smtp` (Mailpit locally), `console` (log), `memory` (tests).

### 3.11 Health checks — `api/health.py`

`/health` = process alive; `/health/ready` = database, Redis and storage reachable (503 if
not). Docker and CI use the latter to know when the stack is up.

### 3.12 Demo data — `demo/`

`./shop.sh seed` creates ~45 products in 7 root and 16 child categories, 17 brands, 18
characteristics, demo customers (password `demo-password-123`) and reviews. Product
pictures are drawn by code (`demo/images.py`), so no third-party photos are used. Safe to
re-run: existing slugs are skipped.

---

## 4. Storefront (frontend)

Plain JavaScript modules, no framework, no build step: nginx serves the files as they are.

```
frontend/
  index.html          # header, catalog menu container, footer
  styles.css          # design tokens at the top (:root), then components
  js/
    app.js            # entry: header, catalog mega-menu, search, router
    api.js            # HTTP client, token storage, auto refresh, error translation
    session.js        # current user, cart badge, addToCart, cached category tree
    ui.js             # helpers: money, stars, stock gauge, product card, breadcrumbs
    icons.js          # SVG icon set (category icons use these keys)
    views/
      catalog.js      # home, category page, search, filters sidebar
      product.js      # product page: gallery, specs, reviews
      cart.js         # cart + checkout
      orders.js       # my orders, single order
      account.js      # login, register
```

**Routing** is hash-based (`#/c/notebooks?brand=asus`). Every filter lives in the URL, so a
filtered page can be bookmarked, shared and refreshed. Routes are listed at the bottom of
`app.js`.

**Rendering**: each route function receives an element and fills it with HTML built from
template strings (always through `esc()` for user data). A render that finishes after the
user already navigated elsewhere is discarded (`latestRender` in `app.js`).

**Test hooks**: every interactive element and every value worth asserting carries a
`data-testid`; money carries the raw value in `data-amount`. Keep them when changing markup.

Conventions:

- ids are kebab-case and describe the role, not the look: `add-to-cart`, not `yellow-button`
- repeated items share one id and are told apart by data attributes:
  `[data-testid=product-card][data-slug=...]`, `[data-testid=filter-chip][data-key=brand]`
- state lives in attributes, not text: `data-status`, `data-stock`, `data-total`,
  `data-rating`, `data-mine`, `aria-current`, `disabled`
- new markup gets ids in the same change, never "later"

| Area | ids (extra attributes) |
|---|---|
| Header | `nav-catalog` (logo), `catalog-button`, `search-form`, `search-input`, `search-submit`, `nav-orders`, `nav-login`, `user-email`, `nav-logout`, `nav-cart`, `cart-count`, `flash` |
| Catalog menu | `catalog-menu`, `menu-root`, `menu-branch-link`, `menu-child` (all `data-slug`) |
| Home | `hero-cta`, `hero-product`, `category-tile` (`data-slug`), `deals`, `deals-all`, `popular`, `popular-all` |
| Common | `breadcrumbs` → `crumb-home`, `crumb`, `crumb-current`; `empty-state` → `empty-text`, `empty-actions`; `load-error`; `rating` (stars, `data-rating`) |
| Product card | `product-card` (`data-slug`), `product-image-link`, `product-name`, `product-price` (`data-amount`), `add-to-cart` (`data-product-id`), `product-stock` (`data-stock`) |
| Listing | `category-title`, `subcategory`, `result-count` (`data-total`), `sort-select`, `filters-toggle` (mobile), `filters`, `listing-side` → `side-category`, `facet-group-brand`, `facet-group-price`, `facet-group-<spec code>`, `facet-brand` (`data-value`), `facet-spec` (`data-code`, `data-value`), `facet-min-price`, `facet-max-price`, `facet-price-apply`, `facet-in-stock`, `facet-on-sale`, `active-filters` → `filter-chip` (`data-key`, `data-value`), `filters-reset`, `pager` → `page-button` (`data-page`) |
| Product page | `product-page` (`data-slug`), `product-title`, `product-brand`, `product-rating`, `gallery-main`, `gallery-thumb` (`data-index`), `key-specs`, `all-specs-link`, `tab-about`/`tab-specs`/`tab-reviews`, `tab-panel`, `specs` → `spec-row` (`data-code`) |
| Reviews | `reviews-summary` (`data-rating`, `data-count`), `review-form`, `review-rating` (`data-value`), `review-text`, `review-submit`, `review-delete`, `review-login-link`, `review` (`data-review-id`, `data-rating`, `data-mine`), `no-reviews` |
| Cart | `cart-line` → `cart-line-image`, `cart-line-name`, `line-qty`, `line-total`, `line-remove`, `line-issue`; `cart-total`, `checkout` (form), `checkout-blocked`, `checkout-name`, `checkout-phone`, `checkout-address`, `checkout-submit` |
| Orders | `order-row` (`data-order-id`) → `order-link`; `order-page`, `order-id`, `order-status` (`data-status`), `order-total`, `cancel-order`, `cancel-reason` |
| Auth | `login` and `register` forms: `login-email`, `login-password`, `login-submit`, `register-name`, `register-email`, `register-password`, `register-submit`; `to-register`, `to-login` |

To list every id in the code: `grep -rhoE 'data-testid="[a-z0-9-]+' frontend | sort -u`.

**Language**: UI text is Ukrainian. API errors are English and translated in
`MESSAGES` in `api.js`.

**Design tokens**: colors, type scale and radii are CSS variables at the top of
`styles.css`. Yellow (`--signal`) is reserved for buy actions.

---

## 5. Tests

| Suite | Command | What it covers |
|---|---|---|
| Backend integration | `./shop.sh test` | every endpoint, permissions, validation, concurrency, migrations — against real Postgres/Redis/S3 |
| Browser e2e | `./shop.sh e2e` | user journeys in Chromium through nginx, including the email arriving in Mailpit |
| Lint | `./shop.sh lint` | ruff (style + common bugs) |

Backend tests use a separate `<db>_test` database, Redis DB 15 and a `-test` bucket; state is
wiped before each test. E2E tests create uniquely named data through the API and delete it
afterwards, so they can run against your dev shop. CI runs all three on every push.

Run a subset: `./shop.sh test -k reviews`, `./shop.sh e2e -k catalog`.

---

## 6. Recipes: adding things

### 6.1 Add a new characteristic (no code)

Characteristics are data. As admin in Swagger:

1. `POST /attributes` → `{"code": "battery_wh", "name": "Ємність батареї", "unit": "Вт·год", "position": 42}`
2. `PATCH /products/{id}` with the full `specs` dict including `"battery_wh": 70`.

It immediately shows on product pages and, if `filterable`, as a filter where products have it.

### 6.2 Add a category or subcategory (no code)

`POST /categories` → `{"name": "Роутери", "slug": "routers", "parent_id": 7, "icon": "box", "position": 3}`.
Available icons are the keys in `frontend/js/icons.js`. To draw a new icon, add an SVG path
on the 24×24 grid there and use its key.

### 6.3 Add a field to products (example: `warranty_months`)

1. **Model** — `backend/app/models/product.py`:
   `warranty_months: Mapped[int] = mapped_column(Integer, default=12, server_default="12")`
2. **Migration** — `./shop.sh migration "add product warranty"`, then open the new file in
   `backend/alembic/versions/` and check it (autogenerate misses CHECK constraints on
   existing tables and doesn't know your intent for existing rows). Apply: `./shop.sh migrate`.
3. **Schemas** — `schemas/catalog.py`: add to `ProductCreate` (with validation, e.g.
   `Field(ge=0, le=120)`), `ProductUpdate` (`int | None = None`) and `ProductOut`.
4. **API** — nothing to do for plain fields: create/update copy schema fields to the model.
5. **Frontend** — show it in `views/product.js` (e.g. in the perks list).
6. **Tests** — add a case to `backend/tests/test_products.py`: create with the field, read
   it back, reject an invalid value. Then `./shop.sh test`.

### 6.4 Add a new API endpoint (example: "similar products")

1. Write the query in `services/catalog.py` (e.g. same category, closest price, excluding itself).
2. Add the route to `api/products.py`:
   ```python
   @router.get("/{slug}/similar", response_model=list[ProductOut])
   async def similar(slug: str, session: SessionDep) -> list[Product]:
       ...
   ```
   Route order matters: a fixed path like `/facets` must come before `/{slug}`.
3. Test it in `backend/tests/`, then use it from the frontend.

### 6.5 Add a new filter (example: "only with reviews")

1. Add a field to `ProductFilters` in `services/catalog.py` and a condition in `conditions()`
   (respect `exclude` if it should also be a facet).
2. Add the query parameter to `product_filters()` in `api/products.py` — both the list and
   the facets endpoints get it automatically.
3. Frontend: add a checkbox in `facetPanel()` and read it in `readFilters()` / `filterQuery()`
   in `views/catalog.js`.
4. Test in `backend/tests/test_catalog.py` (+ an e2e check if it's important).

### 6.6 Add a storefront page (example: "Delivery and payment")

1. Create `frontend/js/views/info.js` exporting `async function viewDelivery(view) { view.innerHTML = ... }`.
2. Register the route in `app.js`: `[/^\/delivery$/, (el) => viewDelivery(el)]`.
3. Link to it (e.g. in the footer in `index.html`: `<a href="#/delivery">`).
4. Add `data-testid`s to anything a test should find.

### 6.7 Add a background task (example: "thank you" email after completion)

1. Write the task in `backend/app/tasks.py` with `@celery_app.task(...)`; keep it
   idempotent (safe to run twice) because `acks_late` can redeliver it.
2. Enqueue it after the database commit from the API (`enqueue_…` helper pattern) — never
   before the commit, or the worker may not see the data yet.
3. Periodic? Add it to `beat_schedule` in `worker.py`, with `expires`.
4. After changing tasks: `./shop.sh restart` (workers don't auto-reload).
5. Test with eager mode (tests run tasks inline) and check `OUTBOX` for emails.

### 6.8 Change email texts

`_order_email()` in `backend/app/tasks.py` builds the body; `SUBJECTS` holds subjects. Check
the result at http://localhost:8025 after placing an order.

### 6.9 Add an e2e test

1. Put it in `e2e/tests/` and use the fixtures from `e2e/tests/conftest.py`:
   `catalog` (creates categories/brands/attributes/products and cleans up), `customer`
   (registered user + API client), `customer_page` (browser already logged in), `admin`.
2. Find elements by `data-testid`; assert money with `data-amount`, not formatted text.
3. Use `expect(...)` assertions — they wait automatically; avoid `sleep`.
4. Run `./shop.sh e2e -k your_test`. On failure open `e2e/test-results/**/trace.zip` at
   https://trace.playwright.dev.

### 6.10 Restyle

Change tokens at the top of `frontend/styles.css` (colors, radii, type scale). Components
use the tokens, so one change propagates. Reload the page — no build step.

---

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `permission denied … docker.sock` | Your user isn't in the `docker` group yet: `newgrp docker` or log out/in |
| `db` stuck in "Created" | Port 5432 taken by a local Postgres; we map the container to 5433 |
| Worker restarts in a loop, `transient_nonexcl_queues` | RabbitMQ 4 rejects some Celery queues; fixed by `worker_enable_remote_control=False` and `--without-mingle --without-gossip` |
| No emails in Mailpit | `./shop.sh logs worker` — is it running and consuming? |
| `!` in a password breaks a command | Bash history expansion: wrap the value in single quotes |
| Changed Python task code but nothing changed | `./shop.sh restart` (API reloads itself, workers don't) |
| New setting missing | `shop.sh` appends new keys from `.env.example` to `.env` on every run |
| Frontend shows old code | Hard refresh (Ctrl+Shift+R) |
