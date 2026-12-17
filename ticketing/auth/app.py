"""Auth Service: users and refresh tokens.

Run with: uvicorn ticketing.auth.app:app --port 8004

Passwords are hashed with Argon2 (argon2-cffi). Access tokens are RS256 JWTs
signed with PyJWT (see ticketing.security). Refresh tokens are random strings
from `secrets`; Auth stores only their SHA-256 hash.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
import threading
import uuid
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any, Callable

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from ticketing.common import ApiError, create_service_app, now_utc
from ticketing.security import issue_access_token
from ticketing.seed import SEED_PASSWORD, build_world

SESSION_LIFETIME = timedelta(days=7)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_EMAIL_LENGTH = 254

password_hasher = PasswordHasher()


@lru_cache(maxsize=1)
def _seed_password_hash() -> str:
    # Hashing takes a few hundred milliseconds, so every seeded user shares one
    # hash, computed once per process.
    return password_hasher.hash(SEED_PASSWORD)


def _hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _invalid_request() -> ApiError:
    return ApiError(400, "INVALID_REQUEST", "The request body is invalid.")


def _invalid_credentials() -> ApiError:
    return ApiError(401, "INVALID_CREDENTIALS", "Invalid email or password.")


def _invalid_refresh_token() -> ApiError:
    return ApiError(401, "INVALID_REFRESH_TOKEN", "Invalid or expired session. Please log in again.")


def normalize_email(email: str) -> str:
    return email.strip().lower()


class AuthStore:
    def __init__(self, clock: Callable[[], datetime] = now_utc) -> None:
        self.lock = threading.Lock()
        self.reset(clock)

    def reset(self, clock: Callable[[], datetime] = now_utc) -> None:
        with self.lock:
            self.clock = clock
            self.users: dict[str, dict] = {}
            for user in build_world().users:
                self.users[user["id"]] = {**copy.deepcopy(user), "passwordHash": _seed_password_hash()}
            self.user_ids_by_email = {normalize_email(u["email"]): u["id"] for u in self.users.values()}
            self.refresh_tokens: dict[str, dict] = {}  # keyed by tokenHash

    # Sessions and token pairs

    def _issue_pair(self, user: dict, session_id: str, expires_at: datetime) -> dict:
        refresh_token = secrets.token_urlsafe(32)
        self.refresh_tokens[_hash_refresh_token(refresh_token)] = {
            "tokenHash": _hash_refresh_token(refresh_token),
            "userId": user["id"],
            "sessionId": session_id,
            "expiresAt": expires_at,
            "usedAt": None,
            "revokedAt": None,
        }
        return {"accessToken": issue_access_token(user, self.clock()), "refreshToken": refresh_token}

    def _start_session(self, user: dict) -> dict:
        return self._issue_pair(user, uuid.uuid4().hex, self.clock() + SESSION_LIFETIME)

    def _revoke_session(self, session_id: str) -> None:
        now = self.clock()
        for record in self.refresh_tokens.values():
            if record["sessionId"] == session_id and record["revokedAt"] is None:
                record["revokedAt"] = now

    # Endpoint operations

    def signup(self, email: str, password: str) -> dict:
        password_hash = password_hasher.hash(password)  # outside the lock: it is slow
        with self.lock:
            key = normalize_email(email)
            if key in self.user_ids_by_email:
                raise ApiError(409, "EMAIL_ALREADY_EXISTS",
                               "The supplied email is already a registered user. "
                               "Please login or supply a new email.")
            user = {"id": f"user_{uuid.uuid4().hex}", "email": key, "passwordHash": password_hash,
                    "role": "attendee", "organizerId": None}
            self.users[user["id"]] = user
            self.user_ids_by_email[key] = user["id"]
            return self._start_session(user)

    def login(self, email: str, password: str) -> dict:
        with self.lock:
            user_id = self.user_ids_by_email.get(normalize_email(email))
            user = self.users.get(user_id) if user_id else None
        # Verify against a real hash even for an unknown email, so both failures take the same time.
        stored_hash = user["passwordHash"] if user else _seed_password_hash()
        try:
            password_hasher.verify(stored_hash, password)
        except (VerificationError, InvalidHashError):
            raise _invalid_credentials()
        if user is None:
            raise _invalid_credentials()
        with self.lock:
            return self._start_session(user)

    def _usable_record(self, refresh_token: str) -> dict:
        """The stored record for a refresh token that is unknown, revoked, used or expired raises 401."""
        record = self.refresh_tokens.get(_hash_refresh_token(refresh_token))
        if record is None or record["revokedAt"] is not None:
            raise _invalid_refresh_token()
        if record["usedAt"] is not None:
            raise _invalid_refresh_token()
        if self.clock() >= record["expiresAt"]:
            raise _invalid_refresh_token()
        return record

    def refresh(self, refresh_token: str) -> dict:
        with self.lock:
            record = self.refresh_tokens.get(_hash_refresh_token(refresh_token))
            if record is not None and record["usedAt"] is not None and record["revokedAt"] is None:
                # Reuse of an exchanged token: end the whole session.
                self._revoke_session(record["sessionId"])
                raise _invalid_refresh_token()
            record = self._usable_record(refresh_token)
            record["usedAt"] = self.clock()
            user = self.users[record["userId"]]
            # The replacement keeps the session's original 7-day deadline.
            return self._issue_pair(user, record["sessionId"], record["expiresAt"])

    def logout(self, refresh_token: str) -> None:
        with self.lock:
            record = self._usable_record(refresh_token)
            self._revoke_session(record["sessionId"])


store = AuthStore()
app = create_service_app("Auth Service")


async def _read_body(request: Request, fields: set[str]) -> dict[str, Any]:
    """A JSON object with exactly the given fields, each a string. Anything else is 400 INVALID_REQUEST."""
    try:
        body = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        raise _invalid_request()
    if not isinstance(body, dict) or set(body) != fields:
        raise _invalid_request()
    if not all(isinstance(body[field], str) and body[field] for field in fields):
        raise _invalid_request()
    return body


@app.post("/auth/signup", status_code=201)
async def signup(request: Request) -> JSONResponse:
    body = await _read_body(request, {"email", "password"})
    email = normalize_email(body["email"])
    if len(email) > MAX_EMAIL_LENGTH or not EMAIL_PATTERN.match(email):
        raise _invalid_request()
    # Argon2 is slow by design, so run it off the event loop.
    pair = await run_in_threadpool(store.signup, email, body["password"])
    return JSONResponse(status_code=201, content=pair)


@app.post("/auth/login")
async def login(request: Request) -> dict:
    body = await _read_body(request, {"email", "password"})
    return await run_in_threadpool(store.login, body["email"], body["password"])


@app.post("/auth/refresh")
async def refresh(request: Request) -> dict:
    body = await _read_body(request, {"refreshToken"})
    return store.refresh(body["refreshToken"])


@app.post("/auth/logout", status_code=204)
async def logout(request: Request) -> Response:
    body = await _read_body(request, {"refreshToken"})
    store.logout(body["refreshToken"])
    return Response(status_code=204)
