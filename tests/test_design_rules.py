"""Behavior stated in api-design.md that the R/G test table does not cover directly."""

from __future__ import annotations

from datetime import timedelta

from tests.conftest import FIXED_NOW, bearer
from tests.test_rest import upper_level_remaining

HOLD_MUTATION = """
mutation($eventId: ID!, $tierId: ID!, $quantity: Int!) {
  holdTickets(eventId: $eventId, tierId: $tierId, quantity: $quantity) { id tierId quantity expiresAt }
}
"""


def test_expired_hold_returns_its_seats(inventory, clock):
    assert inventory.post("/events/event123/holds", json={"tierId": "tier_upper", "quantity": 2},
                          headers=bearer("alice")).status_code == 201
    assert upper_level_remaining(inventory) == 0

    clock.now = FIXED_NOW + timedelta(minutes=9, seconds=59)
    assert upper_level_remaining(inventory) == 0

    clock.now = FIXED_NOW + timedelta(minutes=10)
    assert upper_level_remaining(inventory) == 2


def test_browse_checks_city_then_dates_then_limit(catalog):
    def message(**params):
        response = catalog.get("/events", params=params)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_QUERY"
        return response.json()["error"]["message"]

    assert message(city="  ", start_date="bad", limit=99) == "Provide a non-empty city query parameter."
    assert message(city="Tampa", start_date="2026-12-1", end_date="2026-12-31", limit=99) \
        == "Provide start_date and end_date as valid YYYY-MM-DD dates."
    assert message(city="Tampa", start_date="2026-12-31", end_date="2026-12-01", limit=99) \
        == "End date must be on or after start date."
    assert message(city="Tampa", start_date="2026-12-01", end_date="2026-12-31", limit=21) \
        == "The limit must be an integer from 1 to 20."


def test_browse_trims_city_ignores_case_and_returns_empty_for_typos(catalog):
    dates = {"start_date": "2026-12-01", "end_date": "2026-12-31"}
    assert [e["id"] for e in catalog.get("/events", params={"city": "  tAMPA ", **dates}).json()] \
        == ["event123", "event456"]
    response = catalog.get("/events", params={"city": "Bston", **dates})
    assert response.status_code == 200
    assert response.json() == []


def test_hold_tickets_returns_null_with_quantity_remaining_on_409(gateway):
    response = gateway.post("/graphql", headers=bearer("alice"), json={
        "query": HOLD_MUTATION, "variables": {"eventId": "event123", "tierId": "tier_upper", "quantity": 5},
    })

    body = response.json()
    assert body["data"] == {"holdTickets": None}
    assert body["errors"][0]["extensions"] == {"code": "NUM_TICKETS_UNAVAILABLE", "quantityRemaining": 2}


def test_hold_tickets_stops_at_catalog_when_the_event_is_missing(gateway, upstream_calls):
    response = gateway.post("/graphql", headers=bearer("alice"), json={
        "query": HOLD_MUTATION, "variables": {"eventId": "event_missing", "tierId": "tier_upper", "quantity": 1},
    })

    body = response.json()
    assert body["data"] == {"holdTickets": None}
    assert body["errors"][0]["extensions"]["code"] == "EVENT_NOT_FOUND"
    assert upstream_calls == ["GET /events/event_missing"]


def test_hold_tickets_creates_a_hold(gateway, inventory):
    response = gateway.post("/graphql", headers=bearer("alice"), json={
        "query": HOLD_MUTATION, "variables": {"eventId": "event123", "tierId": "tier_upper", "quantity": 1},
    })

    hold = response.json()["data"]["holdTickets"]
    assert hold["tierId"] == "tier_upper" and hold["quantity"] == 1
    assert upper_level_remaining(inventory) == 1
