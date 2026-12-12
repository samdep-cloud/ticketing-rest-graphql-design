"""Shared fixtures.

The REST tests call each service app in-process. The gateway tests run the
gateway with httpx transports that route its HTTP requests to the in-process
service apps, so the gateway still talks to the services only through HTTP
requests and responses. Every test starts from freshly seeded data.
"""

from __future__ import annotations

from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from ticketing.catalog.app import app as catalog_app, store as catalog_store
from ticketing.common import utc
from ticketing.gateway.app import create_app as create_gateway_app
from ticketing.inventory.app import app as inventory_app, store as inventory_store
from ticketing.orders.app import app as orders_app, store as orders_store

FIXED_NOW = utc(2026, 11, 24, 12, 0, 0)


class Clock:
    """A settable clock for the Inventory Service, so hold expiry is testable."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class RecordingTransport(httpx.ASGITransport):
    """Routes gateway requests to a service app and records each method and path."""

    def __init__(self, app, calls: list[str]) -> None:
        super().__init__(app=app)
        self.calls = calls

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        query = f"?{request.url.query.decode()}" if request.url.query else ""
        self.calls.append(f"{request.method} {request.url.path}{query}")
        return await super().handle_async_request(request)


@pytest.fixture
def clock() -> Clock:
    return Clock(FIXED_NOW)


@pytest.fixture(autouse=True)
def reset_seed_data(clock: Clock) -> None:
    catalog_store.reset()
    inventory_store.reset(clock=clock)
    orders_store.reset()


@pytest.fixture
def catalog() -> TestClient:
    return TestClient(catalog_app)


@pytest.fixture
def inventory() -> TestClient:
    return TestClient(inventory_app)


@pytest.fixture
def orders() -> TestClient:
    return TestClient(orders_app)


@pytest.fixture
def upstream_calls() -> list[str]:
    return []


@pytest.fixture
def gateway(upstream_calls: list[str]):
    app = create_gateway_app(
        catalog_url="http://catalog",
        inventory_url="http://inventory",
        catalog_transport=RecordingTransport(catalog_app, upstream_calls),
        inventory_transport=RecordingTransport(inventory_app, upstream_calls),
    )
    with TestClient(app) as client:
        yield client
