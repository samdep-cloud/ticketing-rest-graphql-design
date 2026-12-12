"""HTTP calls from the gateway to the REST services, with REST errors mapped to GraphQL errors."""

from __future__ import annotations

from typing import Any

import httpx
from graphql import GraphQLError


class UpstreamError(GraphQLError):
    """A GraphQL error carrying the REST error code (and any extra fields) in `extensions`."""

    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message, extensions={"code": code, **extra})


async def call(client: httpx.AsyncClient, method: str, path: str, **kwargs: Any) -> Any:
    """Send one request and return the parsed JSON on 2xx, or raise an UpstreamError."""
    try:
        response = await client.request(method, path, **kwargs)
    except httpx.HTTPError:
        raise UpstreamError("SERVICE_UNAVAILABLE", f"{client.base_url} could not be reached.")

    try:
        body = response.json()
    except ValueError:
        body = None

    if response.is_success:
        return body

    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict) and "code" in error:
        extra = {k: v for k, v in error.items() if k not in ("code", "message")}
        raise UpstreamError(error["code"], error.get("message", ""), **extra)
    raise UpstreamError("UPSTREAM_ERROR", f"{method} {path} returned HTTP {response.status_code}.")
