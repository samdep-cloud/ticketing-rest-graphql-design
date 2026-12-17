"""Shared fixtures.

The REST tests call each service app in-process. The gateway tests run the
gateway with httpx transports that route its HTTP requests to the in-process
service apps, so the gateway still talks to the services only through HTTP
requests and responses. Orders reaches Catalog the same way. Every test starts
from freshly seeded data.

Access tokens are signed with a key pair generated for the test session.
"""

from __future__ import annotations

from datetime import datetime

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from ticketing import security
from ticketing.auth.app import app as auth_app, store as auth_store
from ticketing.catalog.app import app as catalog_app, store as catalog_store
from ticketing.common import now_utc, utc
from ticketing.gateway.app import create_app as create_gateway_app
from ticketing.inventory.app import app as inventory_app, store as inventory_store
from ticketing.orders.app import app as orders_app, catalog_settings, store as orders_store
from ticketing.seed import build_world

FIXED_NOW = utc(2026, 11, 24, 12, 0, 0)
SEED_USERS = {u["id"]: u for u in build_world().users}


class Clock:
    """A settable clock, so hold expiry and token expiry are testable."""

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


@pytest.fixture(scope="session", autouse=True)
def signing_keys() -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    security.configure(private_key_pem=private_pem, public_key_pem=public_pem)
    return public_pem


@pytest.fixture
def clock() -> Clock:
    return Clock(FIXED_NOW)


@pytest.fixture(autouse=True)
def reset_seed_data(clock: Clock) -> None:
    catalog_store.reset()
    inventory_store.reset(clock=clock)
    orders_store.reset()
    auth_store.reset()
    catalog_settings.transport = httpx.ASGITransport(app=catalog_app)


def bearer(user_id: str) -> dict[str, str]:
    """An Authorization header with a fresh access token for a seeded user."""
    return {"Authorization": f"Bearer {security.issue_access_token(SEED_USERS[user_id], now_utc())}"}


@pytest.fixture
def auth() -> TestClient:
    return TestClient(auth_app)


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
        orders_url="http://orders",
        catalog_transport=RecordingTransport(catalog_app, upstream_calls),
        inventory_transport=RecordingTransport(inventory_app, upstream_calls),
        orders_transport=RecordingTransport(orders_app, upstream_calls),
    )
    with TestClient(app) as client:
        yield client
