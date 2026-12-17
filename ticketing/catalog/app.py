"""Catalog Service: events, venues, and organizers.

Run with: uvicorn ticketing.catalog.app:app --port 8001
"""

from __future__ import annotations

import copy
import json
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import Request

from ticketing.common import ApiError, create_service_app
from ticketing.security import forbidden, require_claims
from ticketing.seed import CITY_TIMEZONES, build_world

EDITABLE_EVENT_FIELDS = {"title", "description"}

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WHOLE_NUMBER = re.compile(r"^\d+$")
DEFAULT_BROWSE_LIMIT = 20
MAX_BROWSE_LIMIT = 20


class CatalogStore:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        world = build_world()
        self.events = {e["id"]: copy.deepcopy(e) for e in world.events}
        self.venues = {v["id"]: copy.deepcopy(v) for v in world.venues}
        self.organizers = {o["id"]: copy.deepcopy(o) for o in world.organizers}


store = CatalogStore()
app = create_service_app("Catalog Service")


def _invalid_query(message: str) -> ApiError:
    return ApiError(400, "INVALID_QUERY", message)


def _parse_date(value: str | None) -> date | None:
    if value is None or not DATE_PATTERN.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _local_date(event: dict) -> date:
    starts_at = datetime.fromisoformat(event["startsAt"])
    zone = ZoneInfo(CITY_TIMEZONES.get(event["city"], "UTC"))
    return starts_at.astimezone(zone).date()


@app.get("/events")
def browse_events(
    city: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: str | None = None,
) -> list[dict]:
    # Validate city, dates, and limit in that order and report the first problem.
    if city is None or not city.strip():
        raise _invalid_query("Provide a non-empty city query parameter.")

    start, end = _parse_date(start_date), _parse_date(end_date)
    if start is None or end is None:
        raise _invalid_query("Provide start_date and end_date as valid YYYY-MM-DD dates.")
    if end < start:
        raise _invalid_query("End date must be on or after start date.")

    if limit is None:
        max_results = DEFAULT_BROWSE_LIMIT
    elif WHOLE_NUMBER.match(limit) and 1 <= int(limit) <= MAX_BROWSE_LIMIT:
        max_results = int(limit)
    else:
        raise _invalid_query("The limit must be an integer from 1 to 20.")

    wanted_city = city.strip().casefold()
    matches = [
        event for event in store.events.values()
        if event["city"].strip().casefold() == wanted_city and start <= _local_date(event) <= end
    ]
    matches.sort(key=lambda e: (datetime.fromisoformat(e["startsAt"]), e["id"]))
    return matches[:max_results]


@app.get("/events/{eventId}")
def get_event(eventId: str) -> dict:
    event = store.events.get(eventId)
    if event is None:
        raise ApiError(404, "EVENT_NOT_FOUND", "The event cannot be found.")
    return event


@app.get("/venues/{venueId}")
def get_venue(venueId: str) -> dict:
    venue = store.venues.get(venueId)
    if venue is None:
        raise ApiError(404, "VENUE_NOT_FOUND", "The venue cannot be found.")
    return venue


@app.get("/organizers/{organizerId}")
def get_organizer(organizerId: str) -> dict:
    organizer = store.organizers.get(organizerId)
    if organizer is None:
        raise ApiError(404, "ORGANIZER_NOT_FOUND", "The organizer cannot be found.")
    return organizer


@app.patch("/events/{eventId}")
async def update_event(eventId: str, request: Request) -> dict:
    # Check order: token (401), role (403), event (404), ownership (403), then body (400).
    claims = require_claims(request)
    if claims["role"] != "organizer":
        raise forbidden()
    event = store.events.get(eventId)
    if event is None:
        raise ApiError(404, "EVENT_NOT_FOUND", "The event cannot be found.")
    if event["organizerId"] != claims["organizerId"]:
        raise forbidden()

    invalid = ApiError(400, "INVALID_REQUEST", "The request body is invalid.")
    try:
        body = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        raise invalid
    if not isinstance(body, dict) or not body or not set(body) <= EDITABLE_EVENT_FIELDS:
        raise invalid
    if not all(isinstance(value, str) and value.strip() for value in body.values()):
        raise invalid

    event.update(body)
    return event
