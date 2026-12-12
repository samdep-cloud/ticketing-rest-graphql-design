"""Orders Service: the partner nightly sync.

Run with: uvicorn ticketing.orders.app:app --port 8003
"""

from __future__ import annotations

import base64
import binascii
import copy
import json
import re
from datetime import datetime, timezone

from fastapi.responses import JSONResponse

from ticketing.common import ApiError, create_service_app, to_iso
from ticketing.seed import build_world

WHOLE_NUMBER = re.compile(r"^\d+$")
UTC_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]00:00)$")
DEFAULT_PAGE_LIMIT = 100
MAX_PAGE_LIMIT = 100


class OrdersStore:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        orders = [copy.deepcopy(o) for o in build_world().orders]
        # Keep orders in sync order: createdAt, then id.
        self.orders = sorted(orders, key=_sort_key)


def _sort_key(order: dict) -> tuple[datetime, str]:
    return datetime.fromisoformat(order["createdAt"]), order["id"]


store = OrdersStore()
app = create_service_app("Orders Service")


def _invalid_cursor() -> ApiError:
    return ApiError(400, "INVALID_CURSOR",
                    "Use the nextCursor from the previous response with the same createdAtFrom value.")


def _parse_created_at_from(value: str | None) -> datetime:
    if value is not None and UTC_TIMESTAMP.match(value):
        try:
            return datetime.fromisoformat(value).astimezone(timezone.utc)
        except ValueError:
            pass
    raise ApiError(400, "INVALID_CREATED_AT_FROM",
                   "createdAtFrom must be a valid UTC timestamp, such as 2026-11-20T08:00:00Z.")


def encode_cursor(created_at_from: datetime, last_order: dict) -> str:
    payload = {"from": created_at_from.isoformat(), "createdAt": last_order["createdAt"], "id": last_order["id"]}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str, created_at_from: datetime) -> tuple[datetime, str]:
    """Return the (createdAt, id) position after which the next page starts."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        payload = json.loads(raw)
        cursor_from = datetime.fromisoformat(payload["from"])
        position = (datetime.fromisoformat(payload["createdAt"]), payload["id"])
    except (binascii.Error, ValueError, TypeError, KeyError):
        raise _invalid_cursor()
    if not isinstance(position[1], str) or cursor_from != created_at_from:
        raise _invalid_cursor()
    return position


@app.get("/v1/orders")
def list_orders(createdAtFrom: str | None = None, limit: str | None = None, cursor: str | None = None) -> JSONResponse:
    if limit is None:
        page_size = DEFAULT_PAGE_LIMIT
    elif WHOLE_NUMBER.match(limit) and 1 <= int(limit) <= MAX_PAGE_LIMIT:
        page_size = int(limit)
    else:
        raise ApiError(400, "INVALID_LIMIT", "The limit must be an integer from 1 to 100.")

    created_at_from = _parse_created_at_from(createdAtFrom)
    after = decode_cursor(cursor, created_at_from) if cursor is not None else None

    remaining = [
        order for order in store.orders
        if datetime.fromisoformat(order["createdAt"]) >= created_at_from
        and (after is None or _sort_key(order) > after)
    ]
    page = remaining[:page_size]
    next_cursor = encode_cursor(created_at_from, page[-1]) if len(remaining) > page_size else None
    return JSONResponse(content={"orders": page, "nextCursor": next_cursor})
