"""Orders Service: order lists for attendees and organizers, and single-order lookup.

Run with: uvicorn ticketing.orders.app:app --port 8003

Organizer access depends on who owns each order's event, which Catalog owns.
Orders asks Catalog over HTTP (CATALOG_URL, default http://127.0.0.1:8001) with
GET /events/{eventId}, once per distinct event among the orders being filtered.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import copy
import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse

from ticketing.common import ApiError, create_service_app
from ticketing.security import forbidden, require_claims
from ticketing.seed import build_world

WHOLE_NUMBER = re.compile(r"^\d+$")
UTC_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]00:00)$")
DEFAULT_PAGE_LIMIT = 100
MAX_PAGE_LIMIT = 100
CATALOG_TIMEOUT_SECONDS = 5.0
MAX_CONCURRENT_CATALOG_CALLS = 20


class CatalogSettings:
    """Where Orders finds Catalog. Tests set `transport` to reach an in-process Catalog app."""

    url: str = os.environ.get("CATALOG_URL", "http://127.0.0.1:8001")
    transport: httpx.AsyncBaseTransport | None = None


catalog_settings = CatalogSettings()


class OrdersStore:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        orders = [copy.deepcopy(o) for o in build_world().orders]
        # Keep orders in page order: createdAt, then id.
        self.orders = sorted(orders, key=_sort_key)
        self.orders_by_id = {o["id"]: o for o in self.orders}


def _sort_key(order: dict) -> tuple[datetime, str]:
    return datetime.fromisoformat(order["createdAt"]), order["id"]


store = OrdersStore()
app = create_service_app("Orders Service")


def _invalid_cursor() -> ApiError:
    return ApiError(400, "INVALID_CURSOR", "Use the nextCursor from the previous response with the same filters.")


def _parse_created_at_from(value: str | None) -> datetime | None:
    if value is None:
        return None
    if UTC_TIMESTAMP.match(value):
        try:
            return datetime.fromisoformat(value).astimezone(timezone.utc)
        except ValueError:
            pass
    raise ApiError(400, "INVALID_CREATED_AT_FROM",
                   "createdAtFrom must be a valid UTC timestamp, such as 2026-11-20T08:00:00Z.")


def _filters(created_at_from: datetime | None, event_id: str | None) -> dict:
    return {"from": created_at_from.isoformat() if created_at_from else None, "eventId": event_id}


def encode_cursor(filters: dict, last_order: dict) -> str:
    payload = {**filters, "createdAt": last_order["createdAt"], "id": last_order["id"]}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str, filters: dict) -> tuple[datetime, str]:
    """Return the (createdAt, id) position after which the next page starts."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        payload = json.loads(raw)
        cursor_from = datetime.fromisoformat(payload["from"]) if payload["from"] is not None else None
        filters_from = datetime.fromisoformat(filters["from"]) if filters["from"] is not None else None
        position = (datetime.fromisoformat(payload["createdAt"]), payload["id"])
        same_filters = cursor_from == filters_from and payload["eventId"] == filters["eventId"]
    except (binascii.Error, ValueError, TypeError, KeyError):
        raise _invalid_cursor()
    if not isinstance(position[1], str) or not same_filters:
        raise _invalid_cursor()
    return position


async def _events_owned_by(organizer_id: str, event_ids: set[str]) -> set[str]:
    """Ask Catalog who owns each event. A Catalog outage is 503; an unknown event is simply not owned."""
    unavailable = ApiError(503, "SERVICE_UNAVAILABLE",
                           "Order information is temporarily unavailable. Please try again later.")
    limit = asyncio.Semaphore(MAX_CONCURRENT_CATALOG_CALLS)

    async with httpx.AsyncClient(base_url=catalog_settings.url, transport=catalog_settings.transport,
                                 timeout=CATALOG_TIMEOUT_SECONDS) as catalog:
        async def owner_of(event_id: str) -> str | None:
            async with limit:
                try:
                    response = await catalog.get(f"/events/{quote(event_id, safe='')}")
                except httpx.HTTPError:
                    raise unavailable
            if response.status_code == 404:
                return None
            if response.status_code != 200:
                raise unavailable
            try:
                return response.json()["organizerId"]
            except (ValueError, KeyError, TypeError):
                raise unavailable

        ids = sorted(event_ids)
        # Let every call finish before the client closes, then fail if any of them did.
        owners = await asyncio.gather(*(owner_of(event_id) for event_id in ids), return_exceptions=True)
    if any(isinstance(owner, BaseException) for owner in owners):
        raise unavailable
    return {event_id for event_id, owner in zip(ids, owners) if owner == organizer_id}


@app.get("/v1/orders")
async def list_orders(
    request: Request,
    createdAtFrom: str | None = None,
    limit: str | None = None,
    cursor: str | None = None,
    eventId: str | None = None,
) -> JSONResponse:
    claims = require_claims(request)

    if limit is None:
        page_size = DEFAULT_PAGE_LIMIT
    elif WHOLE_NUMBER.match(limit) and 1 <= int(limit) <= MAX_PAGE_LIMIT:
        page_size = int(limit)
    else:
        raise ApiError(400, "INVALID_LIMIT", "The limit must be an integer from 1 to 100.")

    created_at_from = _parse_created_at_from(createdAtFrom)
    event_filter = eventId.strip() if eventId and eventId.strip() else None
    filters = _filters(created_at_from, event_filter)
    after = decode_cursor(cursor, filters) if cursor is not None else None

    # Requested filters, then ownership, then pagination.
    matching = [
        order for order in store.orders
        if (created_at_from is None or datetime.fromisoformat(order["createdAt"]) >= created_at_from)
        and (event_filter is None or order["eventId"] == event_filter)
    ]
    if claims["role"] == "attendee":
        matching = [order for order in matching if order["buyerUserId"] == claims["sub"]]
    else:
        owned = await _events_owned_by(claims["organizerId"], {order["eventId"] for order in matching})
        matching = [order for order in matching if order["eventId"] in owned]

    remaining = [order for order in matching if after is None or _sort_key(order) > after]
    page = remaining[:page_size]
    next_cursor = encode_cursor(filters, page[-1]) if len(remaining) > page_size else None
    return JSONResponse(content={"orders": page, "nextCursor": next_cursor})


@app.get("/v1/orders/{orderId}")
def get_order(orderId: str, request: Request) -> dict:
    claims = require_claims(request)
    if claims["role"] != "attendee":
        raise forbidden()
    order = store.orders_by_id.get(orderId)
    # Another attendee's order looks the same as a missing one.
    if order is None or order["buyerUserId"] != claims["sub"]:
        raise ApiError(404, "ORDER_NOT_FOUND", "The order cannot be found.")
    return order
