"""GraphQL schema and resolvers for the attendee app.

Each field resolver calls the service that owns its data over HTTP, and only
when the client asks for that field:

- Query.event, Mutation.holdTickets (event check)  -> Catalog  GET /events/{eventId}
- Event.venue                                      -> Catalog  GET /venues/{venueId}
- Event.organizer                                  -> Catalog  GET /organizers/{organizerId}
- Event.tiers                                      -> Inventory GET /events/{eventId}/tiers
- Query.browseEvents                               -> Catalog  GET /events
- BrowseEvent.lowestTierPriceCents                 -> Inventory GET /tiers?eventIds=...&lowestPricePerEvent=true
- Mutation.holdTickets                             -> Inventory POST /events/{eventId}/holds

For lowestTierPriceCents, every row in one browse result goes through the same
per-request DataLoader, so the rows share a single batched Inventory call.
"""

from __future__ import annotations

from typing import Annotated, Optional

from urllib.parse import quote

import httpx
import strawberry
from strawberry.dataloader import DataLoader
from strawberry.fastapi import BaseContext
from strawberry.types import Info

from ticketing.gateway.upstream import call

BROWSE_LIMIT = 20


class GatewayContext(BaseContext):
    def __init__(self, catalog: httpx.AsyncClient, inventory: httpx.AsyncClient) -> None:
        super().__init__()
        self.catalog = catalog
        self.inventory = inventory
        # A new loader per request, so prices are never reused across requests.
        self.lowest_tier_loader: DataLoader[str, Optional[dict]] = DataLoader(
            load_fn=self._load_lowest_tiers, max_batch_size=BROWSE_LIMIT
        )

    async def _load_lowest_tiers(self, event_ids: list[str]) -> list[Optional[dict]]:
        tiers = await call(
            self.inventory, "GET", "/tiers",
            params={"eventIds": ",".join(event_ids), "lowestPricePerEvent": "true"},
        )
        by_event = {tier["eventId"]: tier for tier in tiers}
        return [by_event.get(event_id) for event_id in event_ids]


GatewayInfo = Info[GatewayContext, None]


@strawberry.type
class Venue:
    name: str
    address: str
    city: str


@strawberry.type
class Organizer:
    name: str


@strawberry.type
class Tier:
    id: strawberry.ID
    name: str
    price_cents: int
    quantity_remaining: int


@strawberry.type
class Event:
    title: str
    description: str
    starts_at: str
    event_id: strawberry.Private[str]
    venue_id: strawberry.Private[str]
    organizer_id: strawberry.Private[str]

    @strawberry.field
    async def venue(self, info: GatewayInfo) -> Optional[Venue]:
        venue = await call(info.context.catalog, "GET", f"/venues/{quote(self.venue_id, safe='')}")
        return Venue(name=venue["name"], address=venue["address"], city=venue["city"])

    @strawberry.field
    async def organizer(self, info: GatewayInfo) -> Optional[Organizer]:
        organizer = await call(info.context.catalog, "GET", f"/organizers/{quote(self.organizer_id, safe='')}")
        return Organizer(name=organizer["name"])

    @strawberry.field
    async def tiers(self, info: GatewayInfo) -> Optional[list[Tier]]:
        # Always a fresh Inventory read, so quantityRemaining is current.
        tiers = await call(info.context.inventory, "GET", f"/events/{quote(self.event_id, safe='')}/tiers")
        return [
            Tier(id=strawberry.ID(t["id"]), name=t["name"], price_cents=t["priceCents"],
                 quantity_remaining=t["quantityRemaining"])
            for t in tiers
        ]


@strawberry.type
class BrowseEvent:
    title: str
    starts_at: str
    event_id: strawberry.Private[str]

    @strawberry.field
    async def lowest_tier_price_cents(self, info: GatewayInfo) -> Optional[int]:
        tier = await info.context.lowest_tier_loader.load(self.event_id)
        return tier["priceCents"] if tier else None


@strawberry.type
class TicketHold:
    id: strawberry.ID
    tier_id: strawberry.ID
    quantity: int
    expires_at: str


async def _fetch_event(info: GatewayInfo, event_id: str) -> dict:
    return await call(info.context.catalog, "GET", f"/events/{quote(event_id, safe='')}")


@strawberry.type
class Query:
    @strawberry.field
    async def event(self, info: GatewayInfo, id: strawberry.ID) -> Optional[Event]:
        event = await _fetch_event(info, id)
        return Event(
            title=event["title"], description=event["description"], starts_at=event["startsAt"],
            event_id=event["id"], venue_id=event["venueId"], organizer_id=event["organizerId"],
        )

    @strawberry.field
    async def browse_events(
        self,
        info: GatewayInfo,
        city: str,
        start_date: Annotated[str, strawberry.argument(name="start_date")],
        end_date: Annotated[str, strawberry.argument(name="end_date")],
    ) -> list[BrowseEvent]:
        events = await call(
            info.context.catalog, "GET", "/events",
            params={"city": city, "start_date": start_date, "end_date": end_date, "limit": BROWSE_LIMIT},
        )
        return [BrowseEvent(title=e["title"], starts_at=e["startsAt"], event_id=e["id"]) for e in events]


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def hold_tickets(
        self, info: GatewayInfo, event_id: strawberry.ID, tier_id: strawberry.ID, quantity: int
    ) -> Optional[TicketHold]:
        # Catalog first: a missing event stops here with EVENT_NOT_FOUND.
        await _fetch_event(info, event_id)
        hold = await call(
            info.context.inventory, "POST", f"/events/{quote(event_id, safe='')}/holds",
            json={"tierId": tier_id, "quantity": quantity},
        )
        return TicketHold(id=strawberry.ID(hold["id"]), tier_id=strawberry.ID(hold["tierId"]),
                          quantity=hold["quantity"], expires_at=hold["expiresAt"])


schema = strawberry.Schema(query=Query, mutation=Mutation)
