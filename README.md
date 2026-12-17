# Ticketing REST and GraphQL Gateway

This project implements a ticketing system with REST services for Catalog, Inventory, Orders, and Auth, and a GraphQL gateway for the ticketing app. It was built by an AI agent from my API design as a learning exercise, and it uses in-memory demo data only.

- [API design](api-design.md): REST endpoints, GraphQL schema, resolver mappings, auth design, and test cases
- [Gap log](gap-log.md): decisions the design didn't cover, and the auth security checks

## Services

| Process | Port | Owns | Endpoints |
| --- | --- | --- | --- |
| Catalog Service | 8001 | Events, venues, organizers | `GET /events`, `GET /events/{eventId}`, `PATCH /events/{eventId}`, `GET /venues/{venueId}`, `GET /organizers/{organizerId}` |
| Inventory Service | 8002 | Ticket tiers, holds | `GET /events/{eventId}/tiers`, `GET /tiers`, `POST /events/{eventId}/holds` |
| Orders Service | 8003 | Orders | `GET /v1/orders`, `GET /v1/orders/{orderId}` |
| Auth Service | 8004 | Users, refresh tokens | `POST /auth/signup`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout` |
| GraphQL gateway | 8000 | Nothing (calls Catalog, Inventory, and Orders over HTTP) | `POST /graphql` |

Each service seeds its own data in memory at startup: 200 events, 40 venues, 12 organizers, 600 tiers, 500 orders, and 62 users (12 organizer users, one per organizer, and 50 attendees), including the named fixtures in the design. Restarting a service resets its data, including signups and sessions.

## Authentication

Apps call the Auth Service directly to sign up, log in, refresh, and log out. Auth returns an access token (a JWT that lasts 15 minutes) and a refresh token. Send the access token as `Authorization: Bearer <accessToken>`.

| Needs a token | Who may call it |
| --- | --- |
| `POST /events/{eventId}/holds` and the `holdTickets` mutation | Attendees |
| `PATCH /events/{eventId}` | The organizer who owns the event |
| `GET /v1/orders` | Attendees (their own orders) and organizers (orders on their events) |
| `GET /v1/orders/{orderId}` and the `myOrders` query | Attendees (their own orders) |
| `Event.orders` in GraphQL | The organizer who owns the event |

Everything else, including the rest of the GraphQL schema, is public.

Access tokens are signed with RS256. Only Auth reads the private key. The other services and the gateway read only the public key. `scripts/run_all.sh` creates the key pair in `.keys/` on its first run, and git ignores that folder. To use other key files, set `JWT_PRIVATE_KEY_FILE` (Auth) and `JWT_PUBLIC_KEY_FILE` (everything else).

Every seeded user signs in with the password `ticketing-demo-password`. Emails are `<user id>@example.com`, for example `alice@example.com`, `bob@example.com`, `attendee03@example.com`, `org1@example.com`, and `org12@example.com`. `org1`–`org11` represent `organizer_01`–`organizer_11`, and `org12` represents the Tampa Bay Lightning (`organizer123`).

## Setup

Requires Python 3.12.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Start the services

Start all five processes from the project root (Ctrl+C stops them all):

```bash
scripts/run_all.sh
```

Or create the keys once and start each process in its own terminal:

```bash
.venv/bin/python scripts/generate_keys.py

.venv/bin/python -m uvicorn ticketing.catalog.app:app --port 8001
.venv/bin/python -m uvicorn ticketing.inventory.app:app --port 8002
CATALOG_URL=http://127.0.0.1:8001 \
  .venv/bin/python -m uvicorn ticketing.orders.app:app --port 8003
.venv/bin/python -m uvicorn ticketing.auth.app:app --port 8004
CATALOG_URL=http://127.0.0.1:8001 INVENTORY_URL=http://127.0.0.1:8002 ORDERS_URL=http://127.0.0.1:8003 \
  .venv/bin/python -m uvicorn ticketing.gateway.app:app --port 8000
```

Orders reads `CATALOG_URL`, and the gateway reads `CATALOG_URL`, `INVENTORY_URL`, and `ORDERS_URL`. All of them default to the ports above.

Try a public request:

```bash
curl -s http://127.0.0.1:8000/graphql -H 'Content-Type: application/json' \
  -d '{"query":"{ browseEvents(city: \"Tampa\", start_date: \"2026-12-01\", end_date: \"2026-12-31\") { title startsAt lowestTierPriceCents } }"}'
```

Log in as Alice and list her orders:

```bash
TOKEN=$(curl -s http://127.0.0.1:8004/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"alice@example.com","password":"ticketing-demo-password"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["accessToken"])')
curl -s http://127.0.0.1:8000/graphql -H 'Content-Type: application/json' -H "Authorization: Bearer $TOKEN" \
  -d '{"query":"{ myOrders { id eventId totalCents } }"}'
```

You can also open http://127.0.0.1:8000/graphql in a browser to use GraphiQL.

## Run the tests

```bash
.venv/bin/python -m pytest
```

The tests don't need the services running or the `.keys/` files. They call each service in process, reseed the data before every test, and sign tokens with a key pair generated for the test run. The gateway tests send the gateway's HTTP requests to the in-process services, and Orders reaches Catalog the same way, so services still reach each other's data only through REST calls.

| File | Covers |
| --- | --- |
| `tests/test_rest.py` | R01–R12 |
| `tests/test_graphql.py` | G01–G02, plus a check that the gateway schema matches every GraphQL schema block in the design |
| `tests/test_auth.py` | A01–A14, G03–G04 |
| `tests/test_auth_rules.py` | Permission-matrix rows and token rules that A01–G04 don't cover directly |
| `tests/test_seed.py` | Seed totals, unique IDs, references between records, users, and order ownership |
| `tests/test_design_rules.py` | Hold expiry, browse validation order, and `holdTickets` error handling |
