"""GraphQL gateway. It reaches Catalog and Inventory only over HTTP.

Run with: uvicorn ticketing.gateway.app:app --port 8000
The GraphQL endpoint is POST /graphql.

Service locations come from CATALOG_URL and INVENTORY_URL
(defaults: http://127.0.0.1:8001 and http://127.0.0.1:8002).
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from fastapi import FastAPI
from strawberry.fastapi import GraphQLRouter

from ticketing.gateway.schema import GatewayContext, schema

DEFAULT_CATALOG_URL = "http://127.0.0.1:8001"
DEFAULT_INVENTORY_URL = "http://127.0.0.1:8002"
UPSTREAM_TIMEOUT_SECONDS = 5.0


def create_app(
    catalog_url: str | None = None,
    inventory_url: str | None = None,
    catalog_transport: httpx.AsyncBaseTransport | None = None,
    inventory_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the gateway. Tests pass transports; in production the clients use the network."""
    catalog_url = catalog_url or os.environ.get("CATALOG_URL", DEFAULT_CATALOG_URL)
    inventory_url = inventory_url or os.environ.get("INVENTORY_URL", DEFAULT_INVENTORY_URL)
    clients: dict[str, httpx.AsyncClient] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with (
            httpx.AsyncClient(base_url=catalog_url, transport=catalog_transport,
                              timeout=UPSTREAM_TIMEOUT_SECONDS) as catalog,
            httpx.AsyncClient(base_url=inventory_url, transport=inventory_transport,
                              timeout=UPSTREAM_TIMEOUT_SECONDS) as inventory,
        ):
            clients["catalog"], clients["inventory"] = catalog, inventory
            yield

    async def get_context() -> GatewayContext:
        return GatewayContext(catalog=clients["catalog"], inventory=clients["inventory"])

    app = FastAPI(title="GraphQL Gateway", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.include_router(GraphQLRouter(schema, context_getter=get_context), prefix="/graphql")
    return app


app = create_app()
