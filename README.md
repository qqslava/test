# shop

Навчальний інтернет-магазин «по-дорослому»: FastAPI + PostgreSQL + Redis у Docker.

## Швидкий старт (Ubuntu)

```bash
./scripts/install-docker.sh   # один раз; потім перелогінься
./shop.sh up                  # збирає і запускає все
```

- API: http://localhost:8000
- Swagger: http://localhost:8000/docs
- База з хоста (DBeaver/psql): `localhost:5432`, логін/пароль у `.env`

Усі команди: `./shop.sh help`

## Структура

```
docker-compose.yml        # db, redis, api
.env.example              # шаблон налаштувань (.env створюється автоматично)
shop.sh                   # обгортка над docker compose
backend/
  app/
    main.py               # точка входу FastAPI
    config.py             # налаштування з env
    db.py                 # async SQLAlchemy engine + сесія
    api/health.py         # /health (liveness), /health/ready (db + redis)
    models/               # ORM-моделі
  alembic/                # міграції
  tests/                  # pytest (інтеграційні, проти реальної бази й Redis)
```

## Робочий цикл зі схемою бази

1. Змінив модель у `backend/app/models/`
2. `./shop.sh migration "що змінилось"` — Alembic згенерує міграцію
3. Переглянь файл у `backend/alembic/versions/` (автоген не всевидючий!)
4. `./shop.sh migrate`

## Роадмап

- [x] Етап 1 — скелет: compose, FastAPI, health-checks, міграції, тести
- [ ] Етап 2 — юзери (JWT) і каталог, фото в MinIO
- [ ] Етап 3 — кошик, замовлення, Celery + RabbitMQ
- [ ] Етап 4 — тести (API + Playwright e2e), CI на GitHub Actions
- [ ] Етап 5 — оплата в тестовому режимі
- [ ] Етап 6 — деплой: VPS, nginx, SSL, Cloudflare, моніторинг
- [ ] Етап 7 — виносимо платежі й нотифікації в окремі сервіси
