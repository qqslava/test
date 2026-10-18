#!/usr/bin/env bash
# Один вхід на всі рутинні команди, щоб не набирати довгі docker compose ...
set -euo pipefail
cd "$(dirname "$0")"

# Перший запуск: створюємо .env з прикладу
[ -f .env ] || { cp .env.example .env; echo "Створив .env з .env.example"; }

DC="docker compose"

case "${1:-help}" in
  up)       $DC up -d --build
            echo "Чекаю, поки API підніметься..."
            for _ in $(seq 1 30); do
              curl -fsS http://localhost:8000/health/ready >/dev/null 2>&1 && break
              sleep 2
            done
            curl -s http://localhost:8000/health/ready; echo
            echo "Swagger: http://localhost:8000/docs" ;;
  down)     $DC down ;;
  restart)  $DC restart api ;;
  logs)     $DC logs -f "${2:-api}" ;;
  ps)       $DC ps ;;
  test)     $DC exec api pytest -v ;;
  lint)     $DC exec api ruff check . && $DC exec api ruff format --check . ;;
  fmt)      $DC exec api ruff check --fix . && $DC exec api ruff format . ;;
  migrate)  $DC exec api alembic upgrade head ;;
  migration)
            [ -n "${2:-}" ] || { echo "Вкажи назву: ./shop.sh migration \"add products\""; exit 1; }
            $DC exec api alembic revision --autogenerate -m "$2" ;;
  psql)     $DC exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' ;;
  redis)    $DC exec redis redis-cli ;;
  shell)    $DC exec api bash ;;
  nuke)     read -rp "Знести контейнери РАЗОМ з базою? [y/N] " a
            [ "$a" = "y" ] && $DC down -v ;;
  *) cat <<'EOF'
Використання: ./shop.sh <команда>

  up         зібрати і запустити все (+ перевірка здоровʼя)
  down       зупинити
  restart    перезапустити API
  logs [svc] логи (за замовчуванням api)
  ps         статус контейнерів
  test       прогнати тести
  lint       перевірити код (ruff)
  fmt        автоформатування
  migrate    застосувати міграції
  migration  "назва"  — згенерувати нову міграцію
  psql       консоль бази
  redis      консоль Redis
  shell      bash всередині API
  nuke       знести все разом з даними
EOF
  ;;
esac
