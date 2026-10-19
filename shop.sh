#!/usr/bin/env bash
# Single entry point for routine commands, so you don't type long docker compose ...
set -euo pipefail
cd "$(dirname "$0")"

# First run: create .env from the example
[ -f .env ] || { cp .env.example .env; echo "Created .env from .env.example"; }

# New settings added to .env.example later are appended to an existing .env;
# values you already have are never overwritten
while IFS= read -r line; do
  key="${line%%=*}"
  if ! grep -q "^${key}=" .env; then
    echo "$line" >> .env
    echo "Added missing setting to .env: $key"
  fi
done < <(grep -E '^[A-Z_][A-Z0-9_]*=' .env.example)

DC="docker compose"
# No TTY in CI: `exec` needs -T there, otherwise it fails with "the input device is not a TTY"
if [ -t 0 ]; then EXEC="$DC exec"; else EXEC="$DC exec -T"; fi

case "${1:-help}" in
  up)       $DC up -d --build
            echo "Waiting for the API to come up..."
            for _ in $(seq 1 30); do
              curl -fsS http://localhost:8000/health/ready >/dev/null 2>&1 && break
              sleep 2
            done
            curl -s http://localhost:8000/health/ready; echo
            echo "Shop:     http://localhost:8080"
            echo "Swagger:  http://localhost:8000/docs"
            echo "Mail:     http://localhost:8025"
            echo "RabbitMQ: http://localhost:15672 (credentials in .env)" ;;
  down)     $DC down ;;
  restart)  $DC restart api worker beat ;;
  logs)     $DC logs -f "${2:-api}" ;;
  ps)       $DC ps ;;
  test)     shift; $EXEC api pytest -v "$@" ;;
  e2e)      shift
            # shellcheck disable=SC1091
            set -a; . ./.env; set +a
            $EXEC api python -m app.cli create-admin "$E2E_ADMIN_EMAIL" "$E2E_ADMIN_PASSWORD"
            HOST_UID=$(id -u) HOST_GID=$(id -g) $DC --profile e2e run --rm --build e2e pytest "$@" ;;
  lint)     $EXEC api ruff check --no-cache . && $EXEC api ruff format --no-cache --check . ;;
  fmt)      $EXEC api ruff check --no-cache --fix . && $EXEC api ruff format --no-cache . ;;
  migrate)  $EXEC api alembic upgrade head ;;
  migration)
            [ -n "${2:-}" ] || { echo "Provide a name: ./shop.sh migration \"add products\""; exit 1; }
            $EXEC api alembic revision --autogenerate -m "$2" ;;
  admin)    [ $# -eq 3 ] || { echo "Usage: ./shop.sh admin EMAIL PASSWORD"; exit 1; }
            $EXEC api python -m app.cli create-admin "$2" "$3" ;;
  seed)     $EXEC api python -m app.cli seed-demo ;;
  psql)     $EXEC db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' ;;
  redis)    $EXEC redis redis-cli ;;
  shell)    $EXEC api bash ;;
  nuke)     read -rp "Remove containers AND the database volume? [y/N] " a
            [ "$a" = "y" ] && $DC down -v ;;
  *) cat <<'EOF'
Usage: ./shop.sh <command>

  up         build and start everything (+ health check)
  down       stop
  restart    restart the API and background workers
  logs [svc] follow logs (default: api)
  ps         container status
  test [args]  run backend tests (args go to pytest, e.g. -k orders)
  e2e  [args]  run browser tests against the running stack (traces: e2e/test-results)
  lint       lint code (ruff)
  fmt        auto-format code
  migrate    apply migrations
  migration  "name"  — autogenerate a new migration
  admin      EMAIL PASSWORD — create an admin (or promote a user)
  seed       fill the shop with a demo catalog (safe to re-run)
  psql       database console
  redis      Redis console
  shell      bash inside the API container
  nuke       remove everything including data
EOF
  ;;
esac
