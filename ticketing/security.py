"""Access-token signing and verification, shared by Auth, the REST services, and the gateway.

Access tokens are RS256 JWTs signed with PyJWT. Only the Auth Service loads the
private key. Every other process loads only the public key, so a compromised
Catalog, Inventory, Orders, or gateway process cannot mint tokens.

Key files come from JWT_PRIVATE_KEY_FILE and JWT_PUBLIC_KEY_FILE
(defaults: .keys/jwt_private.pem and .keys/jwt_public.pem in the project root).
Create them with: python scripts/generate_keys.py
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import jwt
from fastapi import Request

from ticketing.common import ApiError

ALGORITHM = "RS256"
ISSUER = "ticketing-auth"
AUDIENCE = "ticketing-api"
ACCESS_TOKEN_TTL = timedelta(minutes=15)
ROLES = ("attendee", "organizer")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_keys: dict[str, bytes] = {}


def configure(private_key_pem: bytes | None = None, public_key_pem: bytes | None = None) -> None:
    """Set keys directly instead of reading files (used by the tests)."""
    _keys.clear()
    if private_key_pem is not None:
        _keys["private"] = private_key_pem
    if public_key_pem is not None:
        _keys["public"] = public_key_pem


def _load(kind: str, env_var: str, default_name: str) -> bytes:
    if kind not in _keys:
        path = Path(os.environ.get(env_var, _PROJECT_ROOT / ".keys" / default_name))
        if not path.is_file():
            raise RuntimeError(f"JWT {kind} key not found at {path}. Run: python scripts/generate_keys.py")
        _keys[kind] = path.read_bytes()
    return _keys[kind]


def _private_key() -> bytes:
    return _load("private", "JWT_PRIVATE_KEY_FILE", "jwt_private.pem")


def _public_key() -> bytes:
    return _load("public", "JWT_PUBLIC_KEY_FILE", "jwt_public.pem")


def issue_access_token(user: dict, now: datetime) -> str:
    """Sign an access token with exactly the claims in the design."""
    issued_at = int(now.timestamp())
    claims = {
        "sub": user["id"],
        "role": user["role"],
        "organizerId": user["organizerId"],
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": issued_at,
        "exp": issued_at + int(ACCESS_TOKEN_TTL.total_seconds()),
    }
    return jwt.encode(claims, _private_key(), algorithm=ALGORITHM)


class InvalidToken(Exception):
    pass


def verify_access_token(token: str) -> dict[str, Any]:
    """Check the signature, issuer, audience, expiry, and claim shapes. Raise InvalidToken on any failure."""
    try:
        claims = jwt.decode(
            token,
            _public_key(),
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["sub", "role", "iss", "aud", "iat", "exp"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidToken(str(exc)) from exc

    role, organizer_id = claims.get("role"), claims.get("organizerId", ...)
    if not isinstance(claims["sub"], str) or not claims["sub"] or role not in ROLES:
        raise InvalidToken("bad sub or role")
    if role == "organizer" and not (isinstance(organizer_id, str) and organizer_id):
        raise InvalidToken("organizer token without organizerId")
    if role == "attendee" and organizer_id is not None:
        raise InvalidToken("attendee token must carry organizerId: null")
    return claims


def bearer_token(authorization: str | None) -> str | None:
    """Return the token from an `Authorization: Bearer <token>` header, or None if it is absent or malformed."""
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    token = token.strip()
    return token if scheme.lower() == "bearer" and token else None


def unauthorized() -> ApiError:
    return ApiError(401, "UNAUTHORIZED", "A valid access token is required.")


def forbidden() -> ApiError:
    return ApiError(403, "FORBIDDEN", "You do not have permission to perform this action.")


def require_claims(request: Request) -> dict[str, Any]:
    """The verified claims for a REST request, or 401 UNAUTHORIZED."""
    token = bearer_token(request.headers.get("Authorization"))
    if token is None:
        raise unauthorized()
    try:
        return verify_access_token(token)
    except InvalidToken:
        raise unauthorized()
