#!/bin/sh
set -eu
python -m alembic upgrade head
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
