"""GraphQL test cases G01-G02 from api-design.md, plus a schema check against the design."""

from __future__ import annotations

import re
from pathlib import Path

from graphql import build_schema
from graphql.utilities import lexicographic_sort_schema, print_schema

from ticketing.gateway.schema import schema

DESIGN_DOC = Path(__file__).resolve().parent.parent / "api-design.md"

EVENT_DETAIL_QUERY = """
query { event(id: "event123") { title description startsAt venue { name address city }
  organizer { name } tiers { id name priceCents quantityRemaining } } }
"""

BROWSE_QUERY = """
query { browseEvents(city: "Tampa", start_date: "2026-12-01", end_date: "2026-12-31")
  { title startsAt lowestTierPriceCents } }
"""


def test_gateway_schema_matches_the_design():
    # The base schema plus the auth additions (extend type Query / Event, type Order).
    design_sdl = "\n".join(re.findall(r"```graphql\n(.*?)```", DESIGN_DOC.read_text(), re.S))

    expected = print_schema(lexicographic_sort_schema(build_schema(design_sdl)))
    actual = print_schema(lexicographic_sort_schema(schema._schema))
    assert actual == expected


def test_g01_load_the_full_event_detail_screen_in_one_request(gateway, upstream_calls):
    response = gateway.post("/graphql", json={"query": EVENT_DETAIL_QUERY})

    assert response.status_code == 200
    body = response.json()
    assert "errors" not in body
    assert body["data"]["event"] == {
        "title": "Tampa Bay Lightning vs. Boston Bruins",
        "description": "The Lightning host the Bruins at Amalie Arena.",
        "startsAt": "2026-12-05T00:00:00Z",
        "venue": {"name": "Amalie Arena", "address": "401 Channelside Drive, Tampa, FL 33602", "city": "Tampa"},
        "organizer": {"name": "Tampa Bay Lightning"},
        "tiers": [
            {"id": "tier_upper", "name": "Upper Level", "priceCents": 2500, "quantityRemaining": 2},
            {"id": "tier_lower", "name": "Lower Level", "priceCents": 3500, "quantityRemaining": 6},
            {"id": "tier_club", "name": "Club Level", "priceCents": 5000, "quantityRemaining": 4},
        ],
    }
    # The resolver mapping in the design: one call per requested field group.
    assert sorted(upstream_calls) == sorted([
        "GET /events/event123",
        "GET /venues/venue123",
        "GET /organizers/organizer123",
        "GET /events/event123/tiers",
    ])


def test_g02_load_the_mobile_browse_list_with_just_the_fields_it_needs(gateway, upstream_calls):
    response = gateway.post("/graphql", json={"query": BROWSE_QUERY})

    assert response.status_code == 200
    body = response.json()
    assert "errors" not in body
    assert body["data"]["browseEvents"] == [
        {"title": "Tampa Bay Lightning vs. Boston Bruins", "startsAt": "2026-12-05T00:00:00Z",
         "lowestTierPriceCents": 2500},
        {"title": "Tampa Bay Lightning vs. Florida Panthers", "startsAt": "2026-12-12T00:00:00Z",
         "lowestTierPriceCents": 4000},
    ]
    for row in body["data"]["browseEvents"]:
        assert set(row) == {"title", "startsAt", "lowestTierPriceCents"}
    # One Catalog call for the list and one batched Inventory call for every price.
    assert upstream_calls == [
        "GET /events?city=Tampa&start_date=2026-12-01&end_date=2026-12-31&limit=20",
        "GET /tiers?eventIds=event123%2Cevent456&lowestPricePerEvent=true",
    ]
