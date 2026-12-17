#!/usr/bin/env bash
# Start the GraphQL gateway (8000), Catalog (8001), Inventory (8002), Orders (8003),
# and Auth (8004) as five Uvicorn processes. Ctrl+C stops all of them.
# Creates the access-token key pair in .keys/ on the first run.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-.venv/bin/python}"
"$PYTHON" scripts/generate_keys.py

pids=()
trap 'kill "${pids[@]}" 2>/dev/null; wait' EXIT INT TERM

"$PYTHON" -m uvicorn ticketing.catalog.app:app --port 8001 & pids+=($!)
"$PYTHON" -m uvicorn ticketing.inventory.app:app --port 8002 & pids+=($!)
CATALOG_URL=http://127.0.0.1:8001 \
  "$PYTHON" -m uvicorn ticketing.orders.app:app --port 8003 & pids+=($!)
"$PYTHON" -m uvicorn ticketing.auth.app:app --port 8004 & pids+=($!)
CATALOG_URL=http://127.0.0.1:8001 INVENTORY_URL=http://127.0.0.1:8002 ORDERS_URL=http://127.0.0.1:8003 \
  "$PYTHON" -m uvicorn ticketing.gateway.app:app --port 8000 & pids+=($!)

wait -n
