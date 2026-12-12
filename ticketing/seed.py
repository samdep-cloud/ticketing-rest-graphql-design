"""Deterministic seed data for all three services.

`build_world()` produces the same records on every call: the named fixtures from
api-design.md plus generated records that bring the totals to 200 events,
40 venues, 12 organizers, 600 tiers (3 per event), and 500 orders.

Each service process calls the builder for its own slice and keeps only that
slice in memory, so Catalog never holds tiers, Inventory never holds events,
and so on. The services share this code, not their data.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from ticketing.common import to_iso, utc

EVENT_COUNT = 200
VENUE_COUNT = 40
ORGANIZER_COUNT = 12
TIERS_PER_EVENT = 3
ORDER_COUNT = 500

# The sync cutoff in the R08 fixture. Only the three named orders are created at
# or after it.
SYNC_CUTOFF = utc(2026, 11, 20, 8, 0, 0)

# Every venue city and the timezone that Catalog uses to compare browse dates.
CITY_TIMEZONES: dict[str, str] = {
    "Tampa": "America/New_York",
    "Boston": "America/New_York",
    "New York": "America/New_York",
    "Chicago": "America/Chicago",
    "Austin": "America/Chicago",
    "Nashville": "America/Chicago",
    "Denver": "America/Denver",
    "Phoenix": "America/Phoenix",
    "Seattle": "America/Los_Angeles",
    "Los Angeles": "America/Los_Angeles",
}

_STATES = {
    "Tampa": ("FL", "33602"),
    "Boston": ("MA", "02114"),
    "New York": ("NY", "10001"),
    "Chicago": ("IL", "60607"),
    "Austin": ("TX", "78701"),
    "Nashville": ("TN", "37203"),
    "Denver": ("CO", "80204"),
    "Phoenix": ("AZ", "85004"),
    "Seattle": ("WA", "98109"),
    "Los Angeles": ("CA", "90015"),
}

_VENUE_WORDS = ["Hall", "Theater", "Pavilion", "Amphitheater", "Ballroom", "Center", "Arena", "Club"]
_VENUE_PREFIXES = ["Harbor", "Union", "Riverside", "Summit", "Lantern", "Granite", "Maple", "Beacon",
                   "Cedar", "Meridian", "Orchard", "Copper"]
_STREETS = ["Main Street", "Market Street", "Elm Avenue", "Water Street", "Park Avenue", "Broadway",
            "2nd Avenue", "Grand Boulevard"]
_ACTS = ["The Midnight Owls", "Juniper Lane", "Static Bloom", "Velvet Coast", "Paper Satellites",
         "The Low Tides", "Silver Arrow", "North Fork String Band", "Glass Animals Tribute",
         "Ruby & The Rovers", "Coastal Comedy Night", "City Symphony", "Neon Parade", "Wildflower Choir",
         "The Brass Collective", "Indigo Hour"]
_TIER_NAMES = ["General Admission", "Reserved", "VIP"]


@dataclass(frozen=True)
class World:
    venues: list[dict]
    organizers: list[dict]
    events: list[dict]
    tiers: list[dict]
    orders: list[dict]


def _fixture_venue() -> dict:
    return {
        "id": "venue123",
        "name": "Amalie Arena",
        "address": "401 Channelside Drive, Tampa, FL 33602",
        "city": "Tampa",
        "capacity": 19092,
    }


def _fixture_organizer() -> dict:
    return {"id": "organizer123", "name": "Tampa Bay Lightning", "verified": True}


def _fixture_events() -> list[dict]:
    return [
        {
            "id": "event123",
            "title": "Tampa Bay Lightning vs. Boston Bruins",
            "description": "The Lightning host the Bruins at Amalie Arena.",
            "startsAt": "2026-12-05T00:00:00Z",
            "city": "Tampa",
            "venueId": "venue123",
            "organizerId": "organizer123",
            "status": "on_sale",
        },
        {
            "id": "event456",
            "title": "Tampa Bay Lightning vs. Florida Panthers",
            "description": "The Lightning host the Panthers at Amalie Arena.",
            "startsAt": "2026-12-12T00:00:00Z",
            "city": "Tampa",
            "venueId": "venue123",
            "organizerId": "organizer123",
            "status": "on_sale",
        },
    ]


def _fixture_tiers() -> list[dict]:
    def tier(tier_id: str, event_id: str, name: str, price: int, total: int, remaining: int) -> dict:
        return {"id": tier_id, "eventId": event_id, "name": name, "priceCents": price,
                "quantityTotal": total, "quantityRemaining": remaining}

    return [
        tier("tier_upper", "event123", "Upper Level", 2500, 400, 2),
        tier("tier_lower", "event123", "Lower Level", 3500, 300, 6),
        tier("tier_club", "event123", "Club Level", 5000, 100, 4),
        tier("tier_panthers_upper", "event456", "Upper Level", 4000, 400, 120),
        tier("tier_panthers_lower", "event456", "Lower Level", 5500, 300, 80),
        tier("tier_panthers_club", "event456", "Club Level", 7500, 100, 25),
    ]


def _fixture_orders() -> list[dict]:
    return [
        {"id": "order001", "eventId": "event123", "tierId": "tier_lower", "quantity": 2,
         "totalCents": 7000, "buyerEmail": "buyer001@example.com", "createdAt": "2026-11-20T08:00:00Z"},
        {"id": "order002", "eventId": "event123", "tierId": "tier_club", "quantity": 1,
         "totalCents": 5000, "buyerEmail": "buyer002@example.com", "createdAt": "2026-11-20T08:00:00Z"},
        {"id": "order003", "eventId": "event456", "tierId": "tier_panthers_upper", "quantity": 2,
         "totalCents": 8000, "buyerEmail": "buyer003@example.com", "createdAt": "2026-11-20T08:01:00Z"},
    ]


def _random_start(rng: random.Random, earliest: datetime, latest: datetime) -> datetime:
    """An evening show time between two dates, expressed in UTC (23:00-02:30 UTC)."""
    day = earliest + timedelta(days=rng.randrange((latest - earliest).days + 1))
    hour = rng.choice([23, 0, 1, 2])
    minute = rng.choice([0, 30])
    start = day.replace(hour=hour, minute=minute)
    return start + timedelta(days=1) if hour < 23 else start


def build_world() -> World:
    rng = random.Random(20261124)
    cities = list(CITY_TIMEZONES)

    # Venues: venue123 plus 39 generated, spread 4 per city.
    venues = [_fixture_venue()]
    for i in range(1, VENUE_COUNT):
        city = cities[i % len(cities)]
        state, zip_code = _STATES[city]
        venues.append({
            "id": f"venue_{i:02d}",
            "name": f"{rng.choice(_VENUE_PREFIXES)} {rng.choice(_VENUE_WORDS)}",
            "address": f"{rng.randint(10, 2999)} {rng.choice(_STREETS)}, {city}, {state} {zip_code}",
            "city": city,
            "capacity": rng.choice([800, 1500, 2500, 5000, 12000, 18000]),
        })

    organizers = [_fixture_organizer()]
    for i in range(1, ORGANIZER_COUNT):
        organizers.append({"id": f"organizer_{i:02d}", "name": f"{rng.choice(_VENUE_PREFIXES)} Presents {i}",
                           "verified": rng.random() < 0.75})

    events = _fixture_events()
    tiers = _fixture_tiers()
    generated_venues = venues[1:]
    for i in range(1, EVENT_COUNT - len(events) + 1):
        venue = rng.choice(generated_venues)
        # event123 and event456 must be the only Tampa events in December 2026,
        # so generated Tampa events start in February 2027 or later.
        if venue["city"] == "Tampa":
            start = _random_start(rng, utc(2027, 2, 1), utc(2027, 5, 31))
        else:
            start = _random_start(rng, utc(2026, 12, 1), utc(2027, 5, 31))
        act = rng.choice(_ACTS)
        event_id = f"evt_{i:03d}"
        events.append({
            "id": event_id,
            "title": f"{act} at {venue['name']}",
            "description": f"{act} performs live at {venue['name']} in {venue['city']}.",
            "startsAt": to_iso(start),
            "city": venue["city"],
            "venueId": venue["id"],
            "organizerId": rng.choice(organizers[1:])["id"],
            "status": "on_sale",
        })

        base = rng.randrange(2000, 9001, 500)
        for name, multiplier, share in zip(_TIER_NAMES, (1.0, 1.8, 3.0), (0.6, 0.3, 0.1)):
            total = max(20, int(venue["capacity"] * share))
            remaining = 0 if rng.random() < 0.05 else rng.randint(0, total)
            tiers.append({
                "id": f"tier_{event_id}_{name.split()[0].lower()}",
                "eventId": event_id,
                "name": name,
                "priceCents": int(base * multiplier) // 100 * 100,
                "quantityTotal": total,
                "quantityRemaining": remaining,
            })

    # Orders: the three fixtures plus generated history before the sync cutoff.
    orders = _fixture_orders()
    window_start = utc(2026, 10, 1)
    window_seconds = int((SYNC_CUTOFF - window_start).total_seconds())
    for i in range(len(orders) + 1, ORDER_COUNT + 1):
        tier = rng.choice(tiers)
        quantity = rng.randint(1, 6)
        created = window_start + timedelta(seconds=rng.randrange(window_seconds))
        orders.append({
            "id": f"order{i:03d}",
            "eventId": tier["eventId"],
            "tierId": tier["id"],
            "quantity": quantity,
            "totalCents": tier["priceCents"] * quantity,
            "buyerEmail": f"buyer{i:03d}@example.com",
            "createdAt": to_iso(created),
        })

    return World(venues=venues, organizers=organizers, events=events, tiers=tiers, orders=orders)
