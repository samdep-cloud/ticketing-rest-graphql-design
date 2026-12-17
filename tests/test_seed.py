"""The seed totals and references required by the Test Cases section of api-design.md."""

from __future__ import annotations

from collections import Counter

from ticketing.seed import SYNC_CUTOFF, build_world
from datetime import datetime


def test_seed_totals_include_the_named_fixtures():
    world = build_world()

    assert len(world.events) == 200
    assert len(world.venues) == 40
    assert len(world.organizers) == 12
    assert len(world.tiers) == 600
    assert len(world.orders) == 500
    assert {"event123", "event456"} <= {e["id"] for e in world.events}
    assert "venue123" in {v["id"] for v in world.venues}
    assert "organizer123" in {o["id"] for o in world.organizers}
    assert {"tier_upper", "tier_lower", "tier_club", "tier_panthers_upper"} <= {t["id"] for t in world.tiers}
    assert {"order001", "order002", "order003"} <= {o["id"] for o in world.orders}


def test_seed_ids_are_unique_and_references_resolve():
    world = build_world()
    for records in (world.events, world.venues, world.organizers, world.tiers, world.orders):
        assert len({r["id"] for r in records}) == len(records)

    venues = {v["id"]: v for v in world.venues}
    organizer_ids = {o["id"] for o in world.organizers}
    tiers = {t["id"]: t for t in world.tiers}
    for event in world.events:
        assert event["venueId"] in venues
        assert event["organizerId"] in organizer_ids
        assert event["city"] == venues[event["venueId"]]["city"]

    assert set(Counter(t["eventId"] for t in world.tiers).values()) == {3}
    assert set(t["eventId"] for t in world.tiers) == {e["id"] for e in world.events}
    for order in world.orders:
        assert tiers[order["tierId"]]["eventId"] == order["eventId"]


def test_only_the_three_named_orders_match_the_sync_cutoff():
    world = build_world()

    matching = [o["id"] for o in world.orders if datetime.fromisoformat(o["createdAt"]) >= SYNC_CUTOFF]
    assert sorted(matching) == ["order001", "order002", "order003"]


def test_seed_users_match_the_auth_design():
    world = build_world()
    users = {u["id"]: u for u in world.users}

    assert Counter(u["role"] for u in world.users) == {"attendee": 50, "organizer": 12}
    assert len({u["email"] for u in world.users}) == 62
    assert all("passwordHash" not in u for u in world.users)
    # One organizer user per organizer.
    organizer_ids = sorted(u["organizerId"] for u in world.users if u["role"] == "organizer")
    assert organizer_ids == sorted(o["id"] for o in world.organizers)
    assert all(u["organizerId"] is None for u in world.users if u["role"] == "attendee")
    assert users["alice"]["role"] == users["bob"]["role"] == "attendee"
    assert users["org1"]["role"] == users["org2"]["role"] == "organizer"


def test_orders_are_spread_across_attendees_and_name_their_buyer():
    world = build_world()
    users = {u["id"]: u for u in world.users}

    assert set(Counter(o["buyerUserId"] for o in world.orders).values()) == {10}
    for order in world.orders:
        buyer = users[order["buyerUserId"]]
        assert buyer["role"] == "attendee"
        assert order["buyerEmail"] == buyer["email"]


def test_auth_fixtures_own_what_the_test_cases_expect():
    world = build_world()
    users = {u["id"]: u for u in world.users}
    events = {e["id"]: e for e in world.events}
    orders = {o["id"]: o for o in world.orders}

    assert (orders["o1"]["eventId"], orders["o1"]["buyerUserId"]) == ("e1", "alice")
    assert (orders["o2"]["eventId"], orders["o2"]["buyerUserId"]) == ("e2", "bob")
    assert events["e1"]["organizerId"] == users["org1"]["organizerId"]
    assert events["e2"]["organizerId"] == users["org2"]["organizerId"]
    # A13: every order org1 can see is on e1, so org1's organizer owns no other event.
    assert [e["id"] for e in world.events if e["organizerId"] == users["org1"]["organizerId"]] == ["e1"]
