#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -d "frontend/node_modules" ]; then
  (cd frontend && npm install)
fi
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!
(cd frontend && npm run dev) &
FRONTEND_PID=$!
trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null" EXIT
wait