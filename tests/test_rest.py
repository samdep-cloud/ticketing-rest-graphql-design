"""REST test cases R01-R12 from api-design.md."""

from __future__ import annotations

from datetime import timedelta

from ticketing.common import to_iso
from tests.conftest import FIXED_NOW, bearer

SYNC_CUTOFF = "2026-11-20T08:00:00Z"

# Holds now need a signed-in attendee, and /v1/orders needs a token. The sync
# cases run as org12, the Tampa Bay Lightning organizer that owns event123 and event456.
SYNC_ORGANIZER = "org12"


def upper_level_remaining(inventory) -> int:
    response = inventory.get("/events/event123/tiers")
    assert response.status_code == 200
    return next(t["quantityRemaining"] for t in response.json() if t["id"] == "tier_upper")


def test_r01_get_one_event(catalog):
    response = catalog.get("/events/event123")

    assert response.status_code == 200
    assert response.json() == {
        "id": "event123",
        "title": "Tampa Bay Lightning vs. Boston Bruins",
        "description": "The Lightning host the Bruins at Amalie Arena.",
        "startsAt": "2026-12-05T00:00:00Z",
        "city": "Tampa",
        "venueId": "venue123",
        "organizerId": "organizer123",
        "status": "on_sale",
    }


def test_r02_get_the_events_venue(catalog):
    response = catalog.get("/venues/venue123")

    assert response.status_code == 200
    venue = response.json()
    assert set(venue) == {"id", "name", "address", "city", "capacity"}
    assert venue["id"] == "venue123"
    assert venue["name"] == "Amalie Arena"
    assert venue["address"] == "401 Channelside Drive, Tampa, FL 33602"
    assert venue["city"] == "Tampa"


def test_r03_get_the_events_organizer(catalog):
    response = catalog.get("/organizers/organizer123")

    assert response.status_code == 200
    organizer = response.json()
    assert set(organizer) == {"id", "name", "verified"}
    assert organizer["id"] == "organizer123"
    assert organizer["name"] == "Tampa Bay Lightning"


def test_r04_browse_tampa_events_in_december(catalog):
    response = catalog.get(
        "/events", params={"city": "Tampa", "start_date": "2026-12-01", "end_date": "2026-12-31", "limit": 20}
    )

    assert response.status_code == 200
    assert [e["id"] for e in response.json()] == ["event123", "event456"]


def test_r05_get_all_tiers_for_the_bruins_game(inventory):
    response = inventory.get("/events/event123/tiers")

    assert response.status_code == 200
    tiers = {t["id"]: t for t in response.json()}
    assert set(tiers) == {"tier_upper", "tier_lower", "tier_club"}
    assert all(t["eventId"] == "event123" for t in tiers.values())
    assert (tiers["tier_upper"]["name"], tiers["tier_upper"]["priceCents"], tiers["tier_upper"]["quantityRemaining"]) \
        == ("Upper Level", 2500, 2)
    assert (tiers["tier_lower"]["name"], tiers["tier_lower"]["priceCents"], tiers["tier_lower"]["quantityRemaining"]) \
        == ("Lower Level", 3500, 6)
    assert (tiers["tier_club"]["name"], tiers["tier_club"]["priceCents"], tiers["tier_club"]["quantityRemaining"]) \
        == ("Club Level", 5000, 4)


def test_r06_get_the_cheapest_tier_for_each_game_in_one_call(inventory):
    response = inventory.get("/tiers", params={"eventIds": "event123,event456", "lowestPricePerEvent": "true"})

    assert response.status_code == 200
    cheapest = {t["eventId"]: (t["id"], t["priceCents"]) for t in response.json()}
    assert cheapest == {"event123": ("tier_upper", 2500), "event456": ("tier_panthers_upper", 4000)}
    assert len(response.json()) == 2


def test_r07_hold_one_upper_level_ticket_and_verify_availability(inventory):
    hold_response = inventory.post("/events/event123/holds", json={"tierId": "tier_upper", "quantity": 1}, headers=bearer("alice"))

    assert hold_response.status_code == 201
    hold = hold_response.json()
    assert set(hold) == {"id", "tierId", "quantity", "expiresAt"}
    assert hold["id"]
    assert hold["tierId"] == "tier_upper"
    assert hold["quantity"] == 1
    assert hold["expiresAt"] == to_iso(FIXED_NOW + timedelta(minutes=10))

    assert upper_level_remaining(inventory) == 1


def test_r08_pull_orders_across_two_pages(orders):
    first = orders.get("/v1/orders", params={"createdAtFrom": SYNC_CUTOFF, "limit": 2}, headers=bearer(SYNC_ORGANIZER))

    assert first.status_code == 200
    first_page = first.json()
    assert [o["id"] for o in first_page["orders"]] == ["order001", "order002"]
    assert first_page["nextCursor"]

    second = orders.get(
        "/v1/orders", params={"createdAtFrom": SYNC_CUTOFF, "limit": 2, "cursor": first_page["nextCursor"]},
        headers=bearer(SYNC_ORGANIZER),
    )

    assert second.status_code == 200
    assert [o["id"] for o in second.json()["orders"]] == ["order003"]
    assert second.json()["nextCursor"] is None


def test_r09_look_up_an_event_that_does_not_exist(catalog):
    response = catalog.get("/events/event_missing")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "EVENT_NOT_FOUND", "message": "The event cannot be found."}}


def test_r10_try_to_hold_5_tickets_with_only_2_available(inventory):
    response = inventory.post("/events/event123/holds", json={"tierId": "tier_upper", "quantity": 5}, headers=bearer("alice"))

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "NUM_TICKETS_UNAVAILABLE"
    assert error["quantityRemaining"] == 2
    assert upper_level_remaining(inventory) == 2


def test_r11_try_to_continue_after_the_last_page(orders):
    first = orders.get("/v1/orders", params={"createdAtFrom": SYNC_CUTOFF, "limit": 2}, headers=bearer(SYNC_ORGANIZER)).json()
    last = orders.get(
        "/v1/orders", params={"createdAtFrom": SYNC_CUTOFF, "limit": 2, "cursor": first["nextCursor"]},
        headers=bearer(SYNC_ORGANIZER),
    ).json()
    assert last["nextCursor"] is None

    response = orders.get("/v1/orders", params={"createdAtFrom": SYNC_CUTOFF, "limit": 2, "cursor": "null"},
                          headers=bearer(SYNC_ORGANIZER))

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_CURSOR"


def test_r12_send_an_incomplete_json_body_for_a_hold(inventory):
    response = inventory.post(
        "/events/event123/holds",
        content='{"tierId":"tier_upper","quantity":',
        headers={"Content-Type": "application/json", **bearer("alice")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_HOLD_REQUEST"
    assert upper_level_remaining(inventory) == 2
