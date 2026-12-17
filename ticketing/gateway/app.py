"""GraphQL gateway. It reaches Catalog, Inventory, and Orders only over HTTP.

Run with: uvicorn ticketing.gateway.app:app --port 8000
The GraphQL endpoint is POST /graphql.

Service locations come from CATALOG_URL, INVENTORY_URL, and ORDERS_URL
(defaults: http://127.0.0.1:8001, :8002, and :8003). The gateway verifies
access tokens with the public key only (see ticketing.security).
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from fastapi import FastAPI, Request
from strawberry.fastapi import GraphQLRouter

from ticketing.gateway.schema import GatewayContext, schema
from ticketing.security import InvalidToken, bearer_token, verify_access_token

DEFAULT_CATALOG_URL = "http://127.0.0.1:8001"
DEFAULT_INVENTORY_URL = "http://127.0.0.1:8002"
DEFAULT_ORDERS_URL = "http://127.0.0.1:8003"
UPSTREAM_TIMEOUT_SECONDS = 5.0


def create_app(
    catalog_url: str | None = None,
    inventory_url: str | None = None,
    catalog_transport: httpx.AsyncBaseTransport | None = None,
    inventory_transport: httpx.AsyncBaseTransport | None = None,
    orders_url: str | None = None,
    orders_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the gateway. Tests pass transports; in production the clients use the network."""
    catalog_url = catalog_url or os.environ.get("CATALOG_URL", DEFAULT_CATALOG_URL)
    inventory_url = inventory_url or os.environ.get("INVENTORY_URL", DEFAULT_INVENTORY_URL)
    orders_url = orders_url or os.environ.get("ORDERS_URL", DEFAULT_ORDERS_URL)
    clients: dict[str, httpx.AsyncClient] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with (
            httpx.AsyncClient(base_url=catalog_url, transport=catalog_transport,
                              timeout=UPSTREAM_TIMEOUT_SECONDS) as catalog,
            httpx.AsyncClient(base_url=inventory_url, transport=inventory_transport,
                              timeout=UPSTREAM_TIMEOUT_SECONDS) as inventory,
            httpx.AsyncClient(base_url=orders_url, transport=orders_transport,
                              timeout=UPSTREAM_TIMEOUT_SECONDS) as orders,
        ):
            clients["catalog"], clients["inventory"], clients["orders"] = catalog, inventory, orders
            yield

    async def get_context(request: Request) -> GatewayContext:
        # A missing or invalid token leaves the caller anonymous: public fields still
        # work, and protected fields return UNAUTHORIZED.
        token = bearer_token(request.headers.get("Authorization"))
        claims = None
        if token is not None:
            try:
                claims = verify_access_token(token)
            except InvalidToken:
                token = None
        return GatewayContext(catalog=clients["catalog"], inventory=clients["inventory"],
                              orders=clients["orders"], access_token=token, claims=claims)

    app = FastAPI(title="GraphQL Gateway", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.include_router(GraphQLRouter(schema, context_getter=get_context), prefix="/graphql")
    return app


app = create_app()
