I count 58 places where I had to make a choice your design didn't cover. In the **Tested?** column, "No" means a test would still pass if I had chosen differently. Most items fall in that group.

## Decisions worth revisiting first

1. **I invented error codes that aren't in your error table.** These are `BAD_REQUEST` (a fallback for malformed requests that shouldn't normally happen), `SERVICE_UNAVAILABLE` and `UPSTREAM_ERROR` (gateway errors when a service is down or sends back something unexpected).
2. **The `SERVICE_UNAVAILABLE` message shows the internal service URL to app clients**, for example `http://127.0.0.1:8001 could not be reached.`
3. **The order cursor can be read and edited.** It's unsigned base64 JSON, so a partner can decode it and forge a starting position.
4. **I made `lowestPricePerEvent` case-insensitive.** `TRUE` and `True` are accepted, although your message says "true or false."
5. **There is no CORS setup on the gateway.** A browser app on another origin would be blocked. Mobile apps aren't affected.

## Runtime and architecture

| Your design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Ports | Gateway 8000, Catalog 8001, Inventory 8002, Orders 8003 | No |
| Gateway path | `/graphql`, with GraphiQL in the browser and GET queries allowed (Strawberry defaults) | No |
| How the gateway finds the services | `CATALOG_URL` and `INVENTORY_URL` environment variables, defaulting to localhost | No |
| How long to wait for a service | 5-second timeout | No |
| Whether FastAPI's built-in docs pages count as "endpoints" | I treated them as extra endpoints and turned off `/docs`, `/redoc` and `/openapi.json` | No |
| Whether services can share code | They share the seed generator code but not the data | No |
| Whether to use the optional one-minute Catalog cache | No caching | No |
| Concurrent holds | A lock in Inventory makes each check-and-reserve atomic | No |
| Multiple Uvicorn workers | Not handled. Each worker would hold separate in-memory data, so the services only work correctly as one worker each | No |
| Error format for unknown routes and wrong methods | FastAPI's default `{"detail": ...}` instead of your `{"error": ...}` format | No |
| What to log | Uvicorn's default access log only | No |

## Seed data

| Your design didn't say | What I decided | Tested? |
| --- | --- | --- |
| `quantityTotal` for the fixture tiers | Upper 400, Lower 300, Club 100 | No |
| The other two Panthers tiers | Lower 5,500 cents and Club 7,500 cents; seats left: Upper 120, Lower 80, Club 25 | No |
| `event456` description | "The Lightning host the Panthers at Amalie Arena." | No |
| Amalie Arena `capacity` | 19,092 | No |
| `organizer123.verified` | `true` | No |
| Values allowed for event `status` | Every event is `on_sale`, and browse doesn't filter on status | R01 checks the value I chose |
| Event city vs. venue city | Always the same | Yes (seed test) |
| Generated cities and timezones | 10 US cities, 4 venues each | No |
| ID formats for generated records | `evt_001`, `venue_01`, `organizer_01`, `tier_evt_001_general`, `order004`–`order500` | No |
| Generated event dates | December 2026 to May 2027, evening start times. Tampa events start February 2027 or later to keep R04 true | R04 only |
| Generated prices and availability | Base price $20–$90 with ×1.8 and ×3 tiers; about 5% of tiers sold out | No |
| What the fixture orders contain | `order001` is 2 × `tier_lower`, `order002` is 1 × `tier_club`, `order003` is 2 × `tier_panthers_upper` | No |
| When generated orders were created | Between October 1 and the 08:00 cutoff on November 20 | Yes (seed test) |
| Order details | `totalCents` = price × quantity, buyers at `example.com` | No |
| Whether orders reduce inventory | They don't. Seat counts and orders aren't reconciled | No |

## Catalog browse (`GET /events`)

| Your design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Timezones for cities other than Tampa | A fixed city-to-timezone table, falling back to UTC for unknown cities | No |
| How strict YYYY-MM-DD is | Exactly 10 characters, so `2026-12-1` is rejected | Yes |
| What counts as a whole-number `limit` | Digits only: `05` is accepted; `+5`, `5.0` and an empty `limit=` are rejected | Only `21` |
| How case-insensitive matching works | Unicode `casefold()`, with the stored city trimmed too | Yes |
| Repeated query parameters | FastAPI uses the last value | No |

## Inventory

| Your design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Order of tiers in a response | The seed order (Upper, Lower, Club) | G01 |
| Formatting of `eventIds` | Spaces around IDs are trimmed, duplicates are removed, and unknown IDs are left out silently | No |
| Maximum number of `eventIds` | No limit at the service. Only the gateway caps it at 20 | No |
| Order of results from `/tiers` | Grouped in the order the event IDs were requested | No |
| Tie for lowest price | The lower tier ID wins | No |
| Which `/tiers` problem to report first | `eventIds` before `lowestPricePerEvent` | No |
| `Content-Type` on a hold request | Ignored. The body is always parsed as JSON, and invalid UTF-8 is treated as malformed | No |
| Which hold problem to report first | JSON → object → `tierId` → `quantity` → tier lookup → availability | No |
| Spaces in `tierId` | A blank-only `tierId` is a 400, but the value isn't trimmed before lookup, so `" tier_upper "` returns 404 | No |
| Non-integer `quantity` values | `true`, `1.0` and `"1"` are rejected. There's no maximum beyond the seats available | No |
| Extra fields in the hold body | Ignored | No |
| Hold ID format | `hold_` followed by a UUID in hex | No |
| How expiry happens | Seats come back on the next tier read or hold request, not on a timer. A hold counts as expired at exactly `expiresAt` | Yes |
| Timestamp precision | Whole seconds | R07, indirectly |
| Holding exactly the remaining seats | Allowed | Yes (expiry test) |
| What happens to holds when a service restarts | They're lost, and all seats reset to the seed values | No |

## Orders (`GET /v1/orders`)

| Your design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Which problem to report first | `limit` → `createdAtFrom` → `cursor` | No |
| Accepted `createdAtFrom` formats | Seconds are required, fractions are optional, and the offset must be `Z` or `±00:00`. An unencoded `+00:00` in a URL turns into a space and fails | No |
| How the cursor works | Unsigned base64 JSON holding `createdAtFrom` and the last order's position (see the top list) | No |
| How cursors are matched to `createdAtFrom` | By the moment in time, so `Z` and `+00:00` are treated as the same | No |
| An empty `cursor=` | Rejected as `INVALID_CURSOR` | No |
| When `nextCursor` is null | The service looks ahead. When the remaining orders exactly fill a page, that page gets `null`, so the partner never receives an empty final page | No |

## Gateway

| Your design didn't say | What I decided | Tested? |
| --- | --- | --- |
| What "stops with EVENT_NOT_FOUND" looks like for `event(id)` | `data.event: null` with an error whose `extensions.code` is `EVENT_NOT_FOUND` | Only for `holdTickets` |
| Browse validation errors | `browseEvents` is non-null in your schema, so an `INVALID_QUERY` makes all of `data` null | No |
| Missing venue or organizer | That field becomes null with an error, and the rest of the event is still returned | No |
| Contents of GraphQL errors | The REST message plus every extra REST error field | Yes (409 test) |
| Errors from a down or misbehaving service | `SERVICE_UNAVAILABLE` and `UPSTREAM_ERROR` (see the top list) | No |
| Special characters in IDs | IDs are URL-encoded before being put in REST paths | No |
| Batch size for prices | At most 20 events per Inventory call | No |
| Parallel calls | Venue, organizer and tiers are fetched at the same time, not one after another | No |
| HTTP status when GraphQL errors occur | Always 200 (Strawberry's default) | No |
| Checking hold input at the gateway | None. Bad input goes to Inventory and its error is passed back | No |
| Introspection and query limits | Introspection is on, with no limits on query depth or complexity | No |
| CORS | None configured (see the top list) | No |

## Tests and tooling

| Your design didn't say | What I decided |
| --- | --- |
| How "reset the seed data" works | Each service's data is reset directly in the test process, since a reset endpoint wasn't allowed |
| Whether tests use real network ports | No. Requests go to the services in the same process |
| How to test "10 minutes after it was created" | A fixed clock |
| Which Python and library versions | Python 3.12, with exact library versions pinned in `requirements.txt` |
| Whether to test beyond R01–G02 | I added a schema check, seed checks, and design-rule tests |