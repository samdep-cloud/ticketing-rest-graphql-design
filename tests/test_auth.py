"""Auth test cases A01-A14 and G03-G04 from api-design.md."""

from __future__ import annotations

from datetime import timedelta

import jwt

from ticketing import security
from ticketing.auth.app import store as auth_store
from ticketing.catalog.app import store as catalog_store
from ticketing.common import now_utc
from ticketing.seed import SEED_PASSWORD
from tests.conftest import Clock, bearer

ALICE = {"email": "alice@example.com", "password": SEED_PASSWORD}

HOLD_MUTATION = """
mutation { holdTickets(eventId: "event123", tierId: "tier_upper", quantity: 1) { id tierId quantity expiresAt } }
"""
BUYER_EMAILS_QUERY = 'query { event(id: "e1") { title orders { buyerEmail } } }'


def claims_of(access_token: str, public_key: bytes) -> dict:
    return jwt.decode(access_token, public_key, algorithms=["RS256"],
                      audience=security.AUDIENCE, issuer=security.ISSUER)


def login(auth, credentials=ALICE) -> dict:
    response = auth.post("/auth/login", json=credentials)
    assert response.status_code == 200
    return response.json()


def all_order_pages(orders, headers, **params) -> list[dict]:
    collected, cursor = [], None
    while True:
        query = {**params, **({"cursor": cursor} if cursor else {})}
        response = orders.get("/v1/orders", params=query, headers=headers)
        assert response.status_code == 200
        collected += response.json()["orders"]
        cursor = response.json()["nextCursor"]
        if cursor is None:
            return collected


def test_a01_sign_up_with_a_new_email(auth, signing_keys):
    response = auth.post("/auth/signup", json={"email": "new.fan@example.com", "password": "a-new-password"})

    assert response.status_code == 201
    pair = response.json()
    assert set(pair) == {"accessToken", "refreshToken"}
    assert pair["refreshToken"]
    claims = claims_of(pair["accessToken"], signing_keys)
    assert claims["role"] == "attendee"
    assert claims["organizerId"] is None
    assert set(claims) == {"sub", "role", "organizerId", "iss", "aud", "iat", "exp"}
    assert claims["exp"] - claims["iat"] == 15 * 60


def test_a02_sign_up_with_a_taken_email(auth):
    response = auth.post("/auth/signup", json={"email": "alice@example.com", "password": "another-password"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"


def test_a03_try_to_sign_up_as_an_organizer(auth):
    users_before = len(auth_store.users)
    tokens_before = len(auth_store.refresh_tokens)

    response = auth.post("/auth/signup",
                         json={"email": "sneaky@example.com", "password": "a-new-password", "role": "organizer"})

    assert response.status_code == 400
    assert response.json() == {"error": {"code": "INVALID_REQUEST", "message": "The request body is invalid."}}
    assert len(auth_store.users) == users_before
    assert len(auth_store.refresh_tokens) == tokens_before
    assert "sneaky@example.com" not in auth_store.user_ids_by_email


def test_a04_log_in_with_the_right_password(auth, signing_keys):
    pair = login(auth)

    assert set(pair) == {"accessToken", "refreshToken"}
    assert claims_of(pair["accessToken"], signing_keys)["sub"] == "alice"


def test_a05_log_in_with_a_wrong_password_or_unknown_email(auth):
    wrong_password = auth.post("/auth/login", json={"email": "alice@example.com", "password": "not-her-password"})
    unknown_email = auth.post("/auth/login", json={"email": "nobody@example.com", "password": SEED_PASSWORD})

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {
        "error": {"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."}
    }


def test_a06_call_a_protected_route_without_a_valid_token(auth, orders):
    anonymous = orders.get("/v1/orders")

    # Issue Alice's token 16 minutes ago, so it has expired.
    auth_store.clock = Clock(now_utc() - timedelta(minutes=16))
    expired_token = login(auth)["accessToken"]
    expired = orders.get("/v1/orders", headers={"Authorization": f"Bearer {expired_token}"})

    for response in (anonymous, expired):
        assert response.status_code == 401
        assert response.json() == {"error": {"code": "UNAUTHORIZED", "message": "A valid access token is required."}}


def test_a07_refresh_once_then_reuse_the_old_token(auth):
    original = login(auth)["refreshToken"]

    first = auth.post("/auth/refresh", json={"refreshToken": original})
    assert first.status_code == 200
    replacement = first.json()["refreshToken"]
    assert set(first.json()) == {"accessToken", "refreshToken"}
    assert replacement != original

    reuse = auth.post("/auth/refresh", json={"refreshToken": original})
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"

    after_reuse = auth.post("/auth/refresh", json={"refreshToken": replacement})
    assert after_reuse.status_code == 401
    assert after_reuse.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"


def test_a08_log_out(auth, orders):
    pair = login(auth)

    logout = auth.post("/auth/logout", json={"refreshToken": pair["refreshToken"]})
    assert logout.status_code == 204
    assert logout.content == b""

    refresh = auth.post("/auth/refresh", json={"refreshToken": pair["refreshToken"]})
    assert refresh.status_code == 401
    assert refresh.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"

    still_valid = all_order_pages(orders, {"Authorization": f"Bearer {pair['accessToken']}"})
    assert still_valid
    assert {order["buyerUserId"] for order in still_valid} == {"alice"}


def test_a09_fetch_someone_elses_order(orders):
    response = orders.get("/v1/orders/o2", headers=bearer("alice"))

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "ORDER_NOT_FOUND", "message": "The order cannot be found."}}


def test_a10_list_attendee_orders(gateway, orders):
    response = gateway.post("/graphql", json={"query": "query { myOrders { id } }"}, headers=bearer("alice"))

    assert response.status_code == 200
    body = response.json()
    assert "errors" not in body
    ids = {order["id"] for order in body["data"]["myOrders"]}
    assert "o1" in ids
    assert "o2" not in ids
    alice_orders = {o["id"] for o in all_order_pages(orders, bearer("alice"))}
    assert ids == alice_orders
    assert all(orders.get(f"/v1/orders/{order_id}", headers=bearer("alice")).json()["buyerUserId"] == "alice"
               for order_id in ids)


def test_a11_edit_another_organizers_event(catalog):
    before = catalog.get("/events/e2").json()

    response = catalog.patch("/events/e2", json={"title": "Hijacked", "description": "Not yours."},
                             headers=bearer("org1"))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    after = catalog.get("/events/e2").json()
    assert (after["title"], after["description"]) == (before["title"], before["description"])


def test_a12_edit_your_own_event(catalog):
    response = catalog.patch("/events/e1", json={"title": "Juniper Lane: Encore", "description": "Now with a second set."},
                             headers=bearer("org1"))

    assert response.status_code == 200
    event = response.json()
    assert event["id"] == "e1"
    assert event["title"] == "Juniper Lane: Encore"
    assert event["description"] == "Now with a second set."
    assert catalog_store.events["e1"]["title"] == "Juniper Lane: Encore"


def test_a13_list_organizer_orders(orders):
    unfiltered = all_order_pages(orders, bearer("org1"), limit=3)

    ids = {order["id"] for order in unfiltered}
    assert "o1" in ids
    assert "o2" not in ids
    assert next(o for o in unfiltered if o["id"] == "o1")["buyerEmail"] == "alice@example.com"
    assert {order["eventId"] for order in unfiltered} == {"e1"}

    filtered = orders.get("/v1/orders", params={"eventId": "e2"}, headers=bearer("org1"))
    assert filtered.status_code == 200
    assert filtered.json() == {"orders": [], "nextCursor": None}


def test_a14_hold_tickets_with_and_without_login(gateway):
    anonymous = gateway.post("/graphql", json={"query": HOLD_MUTATION})
    signed_in = gateway.post("/graphql", json={"query": HOLD_MUTATION}, headers=bearer("alice"))

    assert anonymous.status_code == 200
    assert anonymous.json()["data"] == {"holdTickets": None}
    assert anonymous.json()["errors"][0]["extensions"]["code"] == "UNAUTHORIZED"

    assert signed_in.status_code == 200
    assert "errors" not in signed_in.json()
    hold = signed_in.json()["data"]["holdTickets"]
    assert hold["id"]
    assert (hold["tierId"], hold["quantity"]) == ("tier_upper", 1)


def test_g03_attendee_asks_for_buyer_emails(gateway):
    response = gateway.post("/graphql", json={"query": BUYER_EMAILS_QUERY}, headers=bearer("alice"))

    assert response.status_code == 200
    body = response.json()
    assert body["data"] == {"event": {"title": "Juniper Lane Live", "orders": None}}
    assert len(body["errors"]) == 1
    assert body["errors"][0]["path"] == ["event", "orders"]
    assert body["errors"][0]["extensions"]["code"] == "FORBIDDEN"


def test_g04_organizer_asks_for_buyer_emails_on_their_event(gateway, orders):
    response = gateway.post("/graphql", json={"query": BUYER_EMAILS_QUERY}, headers=bearer("org1"))

    assert response.status_code == 200
    body = response.json()
    assert "errors" not in body
    assert body["data"]["event"]["title"] == "Juniper Lane Live"
    emails = [order["buyerEmail"] for order in body["data"]["event"]["orders"]]
    expected = [o["buyerEmail"] for o in all_order_pages(orders, bearer("org1"), eventId="e1")]
    assert emails == expected
    assert "alice@example.com" in emails  # o1
