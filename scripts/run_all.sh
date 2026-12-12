#!/usr/bin/env bash
# Start Catalog (8001), Inventory (8002), Orders (8003), and the GraphQL gateway (8000)
# as four Uvicorn processes. Ctrl+C stops all of them.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-.venv/bin/python}"
pids=()
trap 'kill "${pids[@]}" 2>/dev/null; wait' EXIT INT TERM

"$PYTHON" -m uvicorn ticketing.catalog.app:app --port 8001 & pids+=($!)
"$PYTHON" -m uvicorn ticketing.inventory.app:app --port 8002 & pids+=($!)
"$PYTHON" -m uvicorn ticketing.orders.app:app --port 8003 & pids+=($!)
CATALOG_URL=http://127.0.0.1:8001 INVENTORY_URL=http://127.0.0.1:8002 \
  "$PYTHON" -m uvicorn ticketing.gateway.app:app --port 8000 & pids+=($!)

wait -n
