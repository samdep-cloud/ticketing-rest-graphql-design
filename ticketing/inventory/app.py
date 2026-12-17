"""Inventory Service: ticket tiers, live availability, and holds.

Run with: uvicorn ticketing.inventory.app:app --port 8002
"""

from __future__ import annotations

import copy
import json
import threading
import uuid
from datetime import datetime, timedelta
from typing import Callable

from fastapi import Request
from fastapi.responses import JSONResponse

from ticketing.common import ApiError, create_service_app, now_utc, to_iso
from ticketing.security import forbidden, require_claims
from ticketing.seed import build_world

HOLD_DURATION = timedelta(minutes=10)


class InventoryStore:
    """Tiers and holds. Expired holds give their seats back before every read or hold."""

    def __init__(self, clock: Callable[[], datetime] = now_utc) -> None:
        self.lock = threading.Lock()
        self.reset(clock)

    def reset(self, clock: Callable[[], datetime] = now_utc) -> None:
        with self.lock:
            self.clock = clock
            self.tiers = {t["id"]: copy.deepcopy(t) for t in build_world().tiers}
            self.holds: dict[str, dict] = {}

    def _release_expired_holds(self) -> None:
        now = self.clock()
        for hold_id, hold in list(self.holds.items()):
            if hold["expiresAt"] <= now:
                self.tiers[hold["tierId"]]["quantityRemaining"] += hold["quantity"]
                del self.holds[hold_id]

    def tiers_for_events(self, event_ids: list[str]) -> list[dict]:
        with self.lock:
            self._release_expired_holds()
            wanted = set(event_ids)
            by_event: dict[str, list[dict]] = {}
            for tier in self.tiers.values():
                if tier["eventId"] in wanted:
                    by_event.setdefault(tier["eventId"], []).append(copy.deepcopy(tier))
            # Return tiers grouped in the order the event IDs were requested.
            return [tier for event_id in dict.fromkeys(event_ids) for tier in by_event.get(event_id, [])]

    def create_hold(self, event_id: str, tier_id: str, quantity: int) -> dict:
        with self.lock:
            self._release_expired_holds()
            tier = self.tiers.get(tier_id)
            if tier is None or tier["eventId"] != event_id:
                raise ApiError(404, "TIER_NOT_FOUND", "The ticket tier cannot be found.")
            if quantity > tier["quantityRemaining"]:
                raise ApiError(409, "NUM_TICKETS_UNAVAILABLE", "The selected ticket quantity is not available.",
                               quantityRemaining=tier["quantityRemaining"])
            tier["quantityRemaining"] -= quantity
            hold = {
                "id": f"hold_{uuid.uuid4().hex}",
                "tierId": tier_id,
                "quantity": quantity,
                "expiresAt": self.clock() + HOLD_DURATION,
            }
            self.holds[hold["id"]] = hold
            return {**hold, "expiresAt": to_iso(hold["expiresAt"])}


store = InventoryStore()
app = create_service_app("Inventory Service")


def _invalid_query(message: str) -> ApiError:
    return ApiError(400, "INVALID_QUERY", message)


def _invalid_hold(message: str) -> ApiError:
    return ApiError(400, "INVALID_HOLD_REQUEST", message)


@app.get("/events/{eventId}/tiers")
def get_event_tiers(eventId: str) -> list[dict]:
    return store.tiers_for_events([eventId])


@app.get("/tiers")
def get_tiers(eventIds: str | None = None, lowestPricePerEvent: str | None = None) -> list[dict]:
    event_ids = [part.strip() for part in eventIds.split(",")] if eventIds is not None else []
    if not event_ids or any(not part for part in event_ids):
        raise _invalid_query("Provide event IDs as a comma-separated list of non-empty event IDs.")

    flag = lowestPricePerEvent or ""
    if flag not in ("", "true", "false"):
        raise _invalid_query("Provide lowestPricePerEvent as true or false.")

    tiers = store.tiers_for_events(event_ids)
    if flag != "true":
        return tiers

    cheapest: dict[str, dict] = {}
    for tier in tiers:
        current = cheapest.get(tier["eventId"])
        if current is None or (tier["priceCents"], tier["id"]) < (current["priceCents"], current["id"]):
            cheapest[tier["eventId"]] = tier
    return list(cheapest.values())


@app.post("/events/{eventId}/holds", status_code=201)
async def create_hold(eventId: str, request: Request) -> JSONResponse:
    # Only a signed-in attendee can hold tickets: no token is 401, an organizer is 403.
    if require_claims(request)["role"] != "attendee":
        raise forbidden()

    try:
        body = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        raise _invalid_hold("Provide a JSON object with tierId and quantity.")
    if not isinstance(body, dict):
        raise _invalid_hold("Provide a JSON object with tierId and quantity.")

    tier_id = body.get("tierId")
    if not isinstance(tier_id, str) or not tier_id.strip():
        raise _invalid_hold("Provide tierId as a non-empty string.")

    quantity = body.get("quantity")
    # bool is a subclass of int in Python, so reject it explicitly.
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
        raise _invalid_hold("Ticket quantity is required and must be a positive integer.")

    hold = store.create_hold(eventId, tier_id, quantity)
    return JSONResponse(status_code=201, content=hold)
