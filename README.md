# Ticketing REST and GraphQL Gateway

This project designs a ticketing system with REST services for Catalog, Inventory, and Orders, and a GraphQL gateway for the attendee app.

See [the API design](api-design.md) for the REST endpoints, GraphQL schema, resolver mappings, and test cases.

## Services

| Process | Port | Owns | Endpoints |
| --- | --- | --- | --- |
| Catalog Service | 8001 | Events, venues, organizers | `GET /events`, `GET /events/{eventId}`, `GET /venues/{venueId}`, `GET /organizers/{organizerId}` |
| Inventory Service | 8002 | Ticket tiers, holds | `GET /events/{eventId}/tiers`, `GET /tiers`, `POST /events/{eventId}/holds` |
| Orders Service | 8003 | Orders | `GET /v1/orders` |
| GraphQL gateway | 8000 | Nothing (calls Catalog and Inventory over HTTP) | `POST /graphql` |

Each service seeds its own data in memory at startup: 200 events, 40 venues, 12 organizers, 600 tiers, and 500 orders, including the named fixtures in the design. Restarting a service resets its data. No endpoint requires authentication.

## Setup

Requires Python 3.12.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Start the services

Start all four processes from the project root (Ctrl+C stops them all):

```bash
scripts/run_all.sh
```

Or start each one in its own terminal:

```bash
.venv/bin/python -m uvicorn ticketing.catalog.app:app --port 8001
.venv/bin/python -m uvicorn ticketing.inventory.app:app --port 8002
.venv/bin/python -m uvicorn ticketing.orders.app:app --port 8003
CATALOG_URL=http://127.0.0.1:8001 INVENTORY_URL=http://127.0.0.1:8002 \
  .venv/bin/python -m uvicorn ticketing.gateway.app:app --port 8000
```

The gateway reads `CATALOG_URL` and `INVENTORY_URL` and defaults to the ports above.

Try a request:

```bash
curl -s http://127.0.0.1:8000/graphql -H 'Content-Type: application/json' \
  -d '{"query":"{ browseEvents(city: \"Tampa\", start_date: \"2026-12-01\", end_date: \"2026-12-31\") { title startsAt lowestTierPriceCents } }"}'
```

You can also open http://127.0.0.1:8000/graphql in a browser to use GraphiQL.

## Run the tests

```bash
.venv/bin/python -m pytest
```

The tests don't need the services running. They call each service in process and reseed the data before every test. The gateway tests send the gateway's HTTP requests to the in-process services, so the gateway still reaches its data only through REST calls.

| File | Covers |
| --- | --- |
| `tests/test_rest.py` | R01–R12 |
| `tests/test_graphql.py` | G01–G02, plus a check that the gateway schema matches the design's GraphQL schema |
| `tests/test_seed.py` | Seed totals, unique IDs, and references between records |
| `tests/test_design_rules.py` | Hold expiry, browse validation order, and `holdTickets` error handling |
