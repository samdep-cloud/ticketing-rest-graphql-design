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
