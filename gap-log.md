# REST and GraphQL Design Gaps

> **Note:** This section covers the first build, before auth was added in a separate session. Where the two sections differ, [Auth design gaps](#auth-design-gaps) is current.

These are the places where I had to make a choice your design didn't cover. In the **Tested?** column, "No" means a test would still pass if I had chosen differently. Most items fall in that group.

## Decisions worth revisiting first

1. **I invented error codes that aren't in your error table.** These are `BAD_REQUEST` (a fallback for malformed requests that shouldn't normally happen), `SERVICE_UNAVAILABLE` and `UPSTREAM_ERROR` (gateway errors when a service is down or sends back something unexpected). The updated error table now defines `SERVICE_UNAVAILABLE`, but only for Orders when Catalog is unavailable. The gateway's own use of it, and `BAD_REQUEST` and `UPSTREAM_ERROR`, are still my additions.
2. **The `SERVICE_UNAVAILABLE` message shows the internal service URL to app clients**, for example `http://127.0.0.1:8001 could not be reached.`
3. **The order cursor can be read and edited.** It's unsigned base64 JSON, so a partner can decode it and forge a starting position.
4. **`lowestPricePerEvent` was case-insensitive at first.** `TRUE` and `True` were accepted. The updated error table now allows only `true`, `false` or an empty value, and the code follows it, so this is no longer a gap.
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
| ID formats for generated records | `evt_001`, `venue_01`, `organizer_01`, `tier_evt_001_general`, `order004`–`order498`. The auth fixtures `e1`, `e2`, `o1` and `o2` replaced two generated events and two generated orders | No |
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

---

# Auth design gaps

These are the decisions the auth design didn't settle, plus a few choices about how the tests work. In the **Tested?** column, "No" means a test would still pass if I had decided differently.

## Worth revisiting first

1. **The partner sync now needs an organizer login.** The permission matrix returns 401 for anonymous `GET /v1/orders` and has no partner role. The older "Partner nightly sync" section still says `createdAtFrom` is required and doesn't mention auth. I followed the newer rows: `createdAtFrom` is optional, and R08/R11 now run as `org12`.
2. **Organizer order lists call Catalog once per event.** Catalog has no "events for this organizer" lookup, and I wasn't allowed to add one. Measured live: 184 Catalog requests and about 700 ms for one unfiltered list.
3. **A missing signing key causes 500 errors instead of stopping startup.** Each process loads its key file on the first request that needs it. If the file is missing, that request returns 500.
4. **Login has weak protection.** All 62 seeded users share one password, which the README documents. Passwords only need to be non-empty. There's no login rate limit or lockout.
5. **Some session edge cases end quietly.** Logging out with an already-used refresh token returns 401 but doesn't end the session. Old refresh-token records are never deleted.
6. **Two meanings of `SERVICE_UNAVAILABLE` reach the app.** Orders' 503 passes through with the design's message. If Orders is unreachable, the gateway sends its own error under the same code, with a message that includes the internal URL.

## Where the design contradicts itself

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Which endpoint rows apply | The REST table lists `POST /events/{eventId}/holds` and `GET /v1/orders` twice, once as originally designed and once with auth. I followed the auth rows | Yes |
| What a cursor is tied to | `INVALID_CURSOR` says a cursor belongs to a "`createdAtFrom` value", but its message says "the same filters". I tied it to both `createdAtFrom` and `eventId` | Partly (code only, not the message) |
| What the `NUM_TICKETS_UNAVAILABLE` message is | The message cell ends with "Also, returns error.quantityRemaining." I treated that as a note, so the message is still "The selected ticket quantity is not available." | No (R10 checks the code and `quantityRemaining`) |
| Which REST calls the new GraphQL fields make | The resolver mapping table has no rows for `myOrders` or `Event.orders`. I used `GET /v1/orders` for `myOrders` and `GET /v1/orders?eventId=…` for `Event.orders` | No |

## Runtime, keys and hashing

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Auth port | 8004 | No |
| How apps reach Auth | Directly. The gateway never calls Auth, and GraphQL has no login | No |
| Where keys live | PEM files in `.keys/`, which can be overridden with `JWT_PRIVATE_KEY_FILE` / `JWT_PUBLIC_KEY_FILE`. RSA 2048, private key file readable only by its owner, created by `generate_keys.py` | No |
| Missing key file | Fails on first use with a 500, not at startup | No |
| Key rotation | None, and no `kid` header | No |
| Argon2 settings | Library defaults, about 270 ms per hash on the development machine | No |
| Blocking during hashing | Hashing runs in a thread pool, off the event loop | No |
| Rehashing when settings change | Not done | No |
| Login rate limiting or lockout | None | No |
| Simultaneous requests | One lock serializes changes to Auth's users and tokens. Password hashing happens outside it | No |
| Restarting Auth | Signups and sessions are lost. Issued access tokens keep working until they expire, because the key files persist | No |
| How Orders reaches Catalog | `CATALOG_URL`, 5-second timeout, at most 20 calls at once, a new client per request, no caching | No |
| How the gateway finds Orders | `ORDERS_URL`, defaulting to port 8003 | No |

## Seed data

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| User IDs | `alice`, `bob`, `attendee03`–`attendee50`, `org1`–`org12`. Signups get `user_<random hex>` | Partly (A04 checks `alice`) |
| Emails | `<user id>@example.com` | Yes |
| Passwords | One shared demo password, hashed once and reused for all 62 seeded users | Used by tests |
| Which organizer each org user represents | `org1`–`org11` → `organizer_01`–`organizer_11`, `org12` → `organizer123` | Yes (seed test) |
| How `e1`/`e2` and `o1`/`o2` fit the totals | They replace generated records, so the totals stay at 200 events and 500 orders | Yes |
| `e1`/`e2` details | Titles, descriptions, Boston and New York venues, January 2027 dates | G03 checks only the title |
| `o1`/`o2` details | General Admission tier, quantity 2, created November 10 and 11, before the sync cutoff | Only the cutoff |
| What `org1` owns | Only `e1`, which A13's "every order is on `e1`" requires | Yes |
| How orders are spread | Exactly 10 per attendee, shuffled | Yes |
| `buyerEmail` | The buyer's account email, which changed `order001`–`order003` | Yes |
| Other generated data | Reshuffled as a side effect of these changes | No |
| Orders owned by organizer users | None. Only attendees buy | Yes |
| Order of fields in order JSON | Same as the `Order` interface | No |

## Auth endpoints

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Extra body fields | Rejected on all four endpoints, not only signup | Signup only (A03) |
| Body value types | Every field must be a non-empty string | No |
| Email format | Checked only at signup: simple `x@y.z` pattern, at most 254 characters | No |
| Email matching | Trimmed and lowercased at signup and at login | Signup only |
| Password rules | Non-empty only. No minimum or maximum length, and not trimmed | No |
| `Content-Type` header | Ignored. The body is always parsed as JSON | No |
| Order of signup checks | Body → email format → hash password → duplicate check (409) | No |
| Login timing | An unknown email still checks a password hash, so it takes as long as a wrong password | No |
| Login with a malformed email | 401 `INVALID_CREDENTIALS`, not 400 | No |
| Sessions per user | Each signup or login starts a new session, with no limit per user | No |
| Refresh token format | 32 random bytes, encoded URL-safe (43 characters) | No |
| How refresh tokens are stored | An unsalted SHA-256 hash, which is enough for random tokens | Partly (raw token not stored) |
| Reuse vs. expiry | Reuse is checked first, so reusing a used token after the deadline still ends the session | No |
| Reuse after the session has ended | Plain 401 | Partly (A07) |
| Session deadline boundary | Expired at exactly 7 days | Yes |
| Role in a refreshed access token | Read from the user record at refresh time | No |
| Old refresh-token records | Never deleted | No |
| Logout with an already-used token | 401, and the session is not ended | No |
| What logout ends | Every refresh token in that session, including used ones | No (A08 checks only the logged-out token) |
| Logout with an expired token | 401 | No |

## Access tokens

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| `iat`/`exp` format | Whole seconds, with `exp` = `iat` + 900 | Yes |
| JWT header | PyJWT's default (`typ: JWT`), with no `kid` | No |
| What verification requires | All six standard claims, and `organizerId` present | Partly (wrong key and unsigned tokens) |
| Claim rules | `role` must be `attendee` or `organizer`. Organizers need a non-empty `organizerId`, and attendees need `null` | No |
| Clock-skew allowance | None | No |
| `nbf` | Checked only if present (PyJWT's default) | No |
| Role or ownership changes | Not seen until the token expires, since services don't ask Auth | No |
| Parsing the `Authorization` header | `Bearer` matched case-insensitively, token trimmed. Anything else is 401 | Partly |
| `WWW-Authenticate` header on 401 | Not sent | No |

## Catalog `PATCH /events/{eventId}`

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Which problem to report first | Token (401) → role (403) → event exists (404) → ownership (403) → body (400) | Partly |
| Attendee editing an unknown event | 403, since the role check comes first | No |
| Body rules | A non-empty object with only `title`/`description`, as non-blank strings | Yes |
| Stored values | Saved exactly as sent: not trimmed, no length limit | No |
| Response | The full updated event | Yes |

## Inventory holds

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Token vs. body checks | The token and role are checked before the body, so an organizer with a bad body gets 403 | No |
| Who holds what | Holds don't record the attendee who made them | No |

## Orders

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Which problem to report first | Token → `limit` → `createdAtFrom` → `cursor` | No |
| `createdAtFrom` left out | Returns all permitted orders. This follows the new rows, not the older "Require `createdAtFrom`" text | A13 |
| Partner access | An organizer token is required. R08/R11 run as `org12` | R08/R11 |
| `eventId` format | Trimmed. A blank value is ignored | No |
| `eventId` for an event the organizer doesn't own | Empty page, not 403 | A13 |
| How ownership is checked | One `GET /events/{id}` per distinct event among the already-filtered orders | Measured live only |
| Order whose event Catalog doesn't know | Left out | No |
| Catalog failures | Any failed lookup fails the whole list with 503, including non-404 error responses | Only an unreachable Catalog |
| What a cursor is tied to | `createdAtFrom` and `eventId`, not the caller | Filters only |
| What organizers see | Full orders, including `buyerUserId` | No |
| Organizer requesting a nonexistent order | 403, since the role check comes before the lookup | Existing order only |

## Gateway

| The design didn't say | What I decided | Tested? |
| --- | --- | --- |
| Invalid or expired token | Treated as no token: public fields work, protected fields get `UNAUTHORIZED` | Yes |
| Where roles are checked | At the gateway, before any service call | Yes (`Event.orders`) |
| Anonymous `holdTickets` on a missing event | `UNAUTHORIZED`, since auth is checked before Catalog | No |
| Organizer calling `holdTickets` | `FORBIDDEN` from the gateway | No (REST only) |
| `myOrders` paging | Follows every page at 100 per page, with no page cap | No (Alice has one page) |
| Organizer calling `myOrders` | `FORBIDDEN` | Yes |
| `Event.orders` ownership | The gateway checks it, then Orders checks again | Yes |
| GraphQL error messages | Copied from the REST error table | No |
| Where the token is forwarded | Only to protected calls, never to public Catalog/Inventory calls | No |
| Orders unreachable | The gateway's own `SERVICE_UNAVAILABLE`, with the internal URL in the message | No |

## How the tests work

| The design didn't say | What I decided |
| --- | --- |
| Keys for tests | A key pair generated once per test run. Most tests create tokens directly to skip Argon2 |
| How A06 gets an expired token | Auth's clock is set 16 minutes back before Alice logs in |
| How A13 proves it follows pages | `limit=3` on `e1`'s 5 orders, giving two pages |
| Existing tests that now need tokens | R07, R10 and R12 run as Alice; R08 and R11 run as `org12` |

---

# Auth security checks

Run on 2026-12-15 against all five services on their real ports. Expected statuses come from the auth design's permission matrix and error table. All 21 requests behaved as expected.

| Check | Request | Expected | Actual |
| --- | --- | --- | --- |
| 1 Gateway bypass | `PATCH` Catalog `/events/e1`, no token | 401 | **401** `UNAUTHORIZED` |
| 1 Gateway bypass | `PATCH` Catalog `/events/e1`, Alice | 403 | **403** `FORBIDDEN` |
| 1 Gateway bypass | `GET` Orders `/v1/orders`, no token | 401 | **401** `UNAUTHORIZED` |
| 1 Gateway bypass | `GET` Orders `/v1/orders`, Alice | 200, only Alice's | **200**, 10 orders, all Alice's |
| 2 Other people's data | Orders `GET /v1/orders/o2` (Bob's), Alice | 404 | **404** `ORDER_NOT_FOUND` |
| 2 Other people's data | Gateway `order(id: "o2")`, Alice | Rejected | **200** with error "Cannot query field 'order'" |
| 2 Other people's data | Gateway `myOrders`, Alice | 200, no `o2` | **200**, 10 orders, no `o2` |
| 2 Other people's data | Gateway `event(id: "e2") { orders }`, Alice | 200, `FORBIDDEN` | **200**, `orders: null`, `FORBIDDEN` |
| 2 Other people's data | `PATCH` Catalog `/events/e2`, org1 | 403 | **403** `FORBIDDEN` |
| 2 Other people's data | Orders `GET /v1/orders?eventId=e2`, org1 | 200, empty page | **200**, 0 orders, `nextCursor: null` |
| 2 Other people's data | Gateway `event(id: "e2") { orders }`, org1 | 200, `FORBIDDEN` | **200**, `orders: null`, `FORBIDDEN` |
| 3 Token tampering | Orders `GET /v1/orders`, Alice's token with `sub` changed to `bob` | 401 | **401** `UNAUTHORIZED` |
| 3 Token tampering | Same tampered token, gateway `myOrders` | 200, `UNAUTHORIZED` | **200**, `myOrders: null`, `UNAUTHORIZED` |
| 3 Token tampering | Orders `GET /v1/orders`, Alice's expired token | 401 | **401** `UNAUTHORIZED` |
| 3 Token tampering | Expired token with `exp` moved forward | 401 | **401** `UNAUTHORIZED` |
| 4 Logout and refresh reuse | Log in, refresh with token #1 | 200 | **200**, new pair |
| 4 Logout and refresh reuse | Refresh again with old token #1 | 401 | **401** `INVALID_REFRESH_TOKEN` |
| 4 Logout and refresh reuse | Refresh with new token #2 | 401 | **401** `INVALID_REFRESH_TOKEN` |
| 4 Logout and refresh reuse | Log in again, log out | 204 | **204**, empty body |
| 4 Logout and refresh reuse | Refresh with the logged-out token | 401 | **401** `INVALID_REFRESH_TOKEN` |
| 4 Logout and refresh reuse | Orders `GET /v1/orders` with the access token from before logout | 200 | **200**, Alice's 10 orders |
