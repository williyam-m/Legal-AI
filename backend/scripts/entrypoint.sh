#!/bin/sh
# Container entrypoint. Roles: api | api-dev | worker | seed | migrate | test | <any command>
set -e

case "$1" in
  api)
    alembic upgrade head
    python -m app.core.encrypt_data
    python -m app.seed.run || echo "seeding skipped (will retry on next start)"
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 \
      --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}" --no-access-log --no-server-header
    ;;
  api-dev)
    alembic upgrade head
    python -m app.core.encrypt_data
    python -m app.seed.run || echo "seeding skipped (will retry on next start)"
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir app \
      --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}" --no-access-log
    ;;
  worker)
    exec arq app.workers.worker.WorkerSettings
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  seed)
    shift
    exec python -m app.seed.run "$@"
    ;;
  test)
    shift
    exec python -m pytest "$@"
    ;;
  *)
    exec "$@"
    ;;
esac
