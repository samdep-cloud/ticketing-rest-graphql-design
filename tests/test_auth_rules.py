"""Permission-matrix and token rules from api-design.md that A01-G04 do not cover directly."""

from __future__ import annotations

from datetime import timedelta

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from ticketing.auth.app import store as auth_store
from ticketing.common import now_utc
from ticketing.orders.app import catalog_settings
from ticketing.seed import SEED_PASSWORD
from tests.conftest import Clock, bearer

ALICE = {"email": "alice@example.com", "password": SEED_PASSWORD}


def error_code(response) -> str:
    return response.json()["error"]["code"]


# Permission matrix: holds, event edits, and single-order lookup


def test_organizer_cannot_hold_tickets(inventory):
    response = inventory.post("/events/event123/holds", json={"tierId": "tier_upper", "quantity": 1},
                              headers=bearer("org12"))
    assert (response.status_code, error_code(response)) == (403, "FORBIDDEN")


@pytest.mark.parametrize("headers, status, code", [
    ({}, 401, "UNAUTHORIZED"),
    ({"Authorization": "Bearer not-a-jwt"}, 401, "UNAUTHORIZED"),
    ("alice", 403, "FORBIDDEN"),
])
def test_event_edits_need_an_organizer(catalog, headers, status, code):
    headers = bearer(headers) if isinstance(headers, str) else headers
    response = catalog.patch("/events/e1", json={"title": "New title"}, headers=headers)
    assert (response.status_code, error_code(response)) == (status, code)


def test_organizer_editing_an_unknown_event_gets_404(catalog):
    response = catalog.patch("/events/event_missing", json={"title": "New title"}, headers=bearer("org1"))
    assert (response.status_code, error_code(response)) == (404, "EVENT_NOT_FOUND")


@pytest.mark.parametrize("body", [{}, {"title": "OK", "status": "cancelled"}, {"title": ""}, {"description": 7}])
def test_event_edit_body_rules(catalog, body):
    response = catalog.patch("/events/e1", json=body, headers=bearer("org1"))
    assert (response.status_code, error_code(response)) == (400, "INVALID_REQUEST")


def test_attendee_fetches_their_own_order(orders):
    response = orders.get("/v1/orders/o1", headers=bearer("alice"))
    assert response.status_code == 200
    assert response.json()["buyerUserId"] == "alice"


def test_organizers_cannot_fetch_single_orders(orders):
    response = orders.get("/v1/orders/o1", headers=bearer("org1"))
    assert (response.status_code, error_code(response)) == (403, "FORBIDDEN")


# Orders list rules


def test_organizer_list_returns_503_when_catalog_is_unreachable(orders):
    catalog_settings.transport = httpx.MockTransport(lambda request: (_ for _ in ()).throw(httpx.ConnectError("down")))
    response = orders.get("/v1/orders", headers=bearer("org1"))
    assert response.status_code == 503
    assert response.json() == {"error": {"code": "SERVICE_UNAVAILABLE",
                                         "message": "Order information is temporarily unavailable. Please try again later."}}


def test_attendee_list_does_not_need_catalog(orders):
    catalog_settings.transport = httpx.MockTransport(lambda request: (_ for _ in ()).throw(httpx.ConnectError("down")))
    assert orders.get("/v1/orders", headers=bearer("alice")).status_code == 200


def test_cursor_is_bound_to_the_filters(orders):
    first = orders.get("/v1/orders", params={"eventId": "e1", "limit": 1}, headers=bearer("org1")).json()
    response = orders.get("/v1/orders", params={"limit": 1, "cursor": first["nextCursor"]}, headers=bearer("org1"))
    assert (response.status_code, error_code(response)) == (400, "INVALID_CURSOR")


# Tokens


def test_token_signed_with_another_key_is_rejected(orders):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = other_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption())
    now = int(now_utc().timestamp())
    forged = jwt.encode({"sub": "alice", "role": "attendee", "organizerId": None, "iss": "ticketing-auth",
                         "aud": "ticketing-api", "iat": now, "exp": now + 900}, pem, algorithm="RS256")
    response = orders.get("/v1/orders", headers={"Authorization": f"Bearer {forged}"})
    assert (response.status_code, error_code(response)) == (401, "UNAUTHORIZED")


def test_unsigned_token_is_rejected(orders):
    now = int(now_utc().timestamp())
    unsigned = jwt.encode({"sub": "alice", "role": "attendee", "organizerId": None, "iss": "ticketing-auth",
                           "aud": "ticketing-api", "iat": now, "exp": now + 900}, key=None, algorithm="none")
    response = orders.get("/v1/orders", headers={"Authorization": f"Bearer {unsigned}"})
    assert (response.status_code, error_code(response)) == (401, "UNAUTHORIZED")


def test_refresh_keeps_the_seven_day_session_deadline(auth):
    start = now_utc()
    auth_store.clock = Clock(start)
    token = auth.post("/auth/login", json=ALICE).json()["refreshToken"]

    auth_store.clock.now = start + timedelta(days=6, hours=23)
    token = auth.post("/auth/refresh", json={"refreshToken": token}).json()["refreshToken"]

    auth_store.clock.now = start + timedelta(days=7)
    response = auth.post("/auth/refresh", json={"refreshToken": token})
    assert (response.status_code, error_code(response)) == (401, "INVALID_REFRESH_TOKEN")


def test_logout_with_an_unknown_token_is_401(auth):
    response = auth.post("/auth/logout", json={"refreshToken": "made-up"})
    assert (response.status_code, error_code(response)) == (401, "INVALID_REFRESH_TOKEN")


def test_signup_email_is_case_insensitive(auth):
    response = auth.post("/auth/signup", json={"email": "  ALICE@Example.com ", "password": "x"})
    assert (response.status_code, error_code(response)) == (409, "EMAIL_ALREADY_EXISTS")


def test_refresh_tokens_are_stored_only_as_hashes(auth):
    token = auth.post("/auth/login", json=ALICE).json()["refreshToken"]
    assert token not in auth_store.refresh_tokens
    assert all(token not in str(record) for record in auth_store.refresh_tokens.values())


def test_password_hash_is_never_returned(auth):
    body = auth.post("/auth/signup", json={"email": "fresh@example.com", "password": "pw"}).text
    assert "passwordHash" not in body and "argon2" not in body


# Gateway roles


def test_my_orders_is_for_attendees_only(gateway):
    response = gateway.post("/graphql", json={"query": "query { myOrders { id } }"}, headers=bearer("org1"))
    assert response.json()["data"] == {"myOrders": None}
    assert response.json()["errors"][0]["extensions"]["code"] == "FORBIDDEN"


def test_event_orders_is_for_the_owning_organizer_only(gateway, upstream_calls):
    response = gateway.post("/graphql", json={"query": 'query { event(id: "e1") { orders { id } } }'},
                            headers=bearer("org2"))
    assert response.json()["data"] == {"event": {"orders": None}}
    assert response.json()["errors"][0]["extensions"]["code"] == "FORBIDDEN"
    assert not any(call.startswith("GET /v1/orders") for call in upstream_calls)


def test_public_fields_still_work_with_an_invalid_token(gateway):
    response = gateway.post("/graphql", json={"query": 'query { event(id: "e1") { title } }'},
                            headers={"Authorization": "Bearer garbage"})
    assert response.json() == {"data": {"event": {"title": "Juniper Lane Live"}}}


def test_lowest_price_flag_must_be_exactly_true_or_false(inventory):
    response = inventory.get("/tiers", params={"eventIds": "event123", "lowestPricePerEvent": "TRUE"})
    assert (response.status_code, error_code(response)) == (400, "INVALID_QUERY")
