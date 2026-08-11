#!/usr/bin/env sh
set -e

python scripts/wait_for_db.py
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    alembic upgrade head
fi

exec "$@"
