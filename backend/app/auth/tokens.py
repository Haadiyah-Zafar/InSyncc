"""Supabase access-token verification, done locally (issue #21).

Decision (8 Dec 2026, #21): verify each token's signature here instead of asking
Supabase Auth per request. Supabase publishes its signing keys at
``<project>/auth/v1/.well-known/jwks.json`` (the local stack signs with ES256).
Projects still on the legacy shared secret use HS256 with
``INSYNC_SUPABASE_JWT_SECRET``. Removal from a class still takes effect on the
next request because membership is read from the database each time (P0-03 E).

Checks: an allowed algorithm for the key type (never ``none``, never HS256
without a configured secret), signature, ``exp`` (small leeway), ``aud`` =
``authenticated``, ``iss`` = ``<project>/auth/v1``, ``role`` = ``authenticated``
(rejects anon and service-role keys) and a UUID ``sub``. Errors carry a reason
code only, never the token or its claims.
"""

import asyncio
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import jwt
from pydantic import SecretStr

AUDIENCE = "authenticated"
ASYMMETRIC = frozenset({"ES256", "RS256", "EdDSA"})
LEEWAY_S = 10


@dataclass(frozen=True)
class VerifiedToken:
    user_id: uuid.UUID
    expires_at: int  # Unix seconds; WebSocket endpoints close the socket then (E)


class InvalidToken(Exception):
    """The credential is unusable. ``reason`` is a short code, safe to log."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class VerifierUnavailable(Exception):
    """The signing keys could not be fetched; not the caller's fault."""


class TokenVerifier:
    def __init__(
        self,
        supabase_url: str,
        *,
        jwt_secret: SecretStr | None = None,
        http: httpx.AsyncClient | None = None,
        clock: Callable[[], float] = time.time,
        jwks_ttl_s: float = 600.0,
        refetch_min_interval_s: float = 30.0,
    ):
        base = supabase_url.rstrip("/")
        self.issuer = f"{base}/auth/v1"
        self._jwks_url = f"{self.issuer}/.well-known/jwks.json"
        self._secret = jwt_secret
        self._http = http or httpx.AsyncClient()
        self._clock = clock
        self._ttl = jwks_ttl_s
        self._refetch_min = refetch_min_interval_s
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None
        self._lock = asyncio.Lock()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def verify(self, token: str) -> VerifiedToken:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise InvalidToken("malformed") from None
        algorithm = header.get("alg")
        if algorithm == "HS256":
            if self._secret is None:
                raise InvalidToken("algorithm_not_allowed")
            key: object = self._secret.get_secret_value()
        elif algorithm in ASYMMETRIC:
            kid = header.get("kid")
            if not isinstance(kid, str) or not kid:
                raise InvalidToken("missing_key_id")
            jwk = await self._key(kid)
            if jwk.algorithm_name != algorithm:
                raise InvalidToken("algorithm_mismatch")
            key = jwk.key
        else:
            raise InvalidToken("algorithm_not_allowed")

        try:
            claims = jwt.decode(
                token,
                key,  # type: ignore[arg-type]
                algorithms=[algorithm],
                audience=AUDIENCE,
                issuer=self.issuer,
                leeway=LEEWAY_S,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        except jwt.ExpiredSignatureError:
            raise InvalidToken("expired") from None
        except jwt.InvalidAudienceError:
            raise InvalidToken("wrong_audience") from None
        except jwt.InvalidIssuerError:
            raise InvalidToken("wrong_issuer") from None
        except jwt.InvalidSignatureError:
            raise InvalidToken("bad_signature") from None
        except jwt.MissingRequiredClaimError:
            raise InvalidToken("missing_claim") from None
        except jwt.PyJWTError:
            raise InvalidToken("invalid") from None

        if claims.get("role") != AUDIENCE:
            raise InvalidToken("not_a_user_token")
        try:
            user_id = uuid.UUID(str(claims["sub"]))
        except ValueError:
            raise InvalidToken("bad_subject") from None
        expires_at = claims["exp"]
        if not isinstance(expires_at, int):
            raise InvalidToken("invalid")
        return VerifiedToken(user_id, expires_at)

    def _needs_fetch(self, kid: str) -> bool:
        if self._fetched_at is None:
            return True
        age = self._clock() - self._fetched_at
        # Refresh on expiry, or early (rate-limited) when a new key ID appears
        # after a key rotation.
        return age > self._ttl or (kid not in self._keys and age > self._refetch_min)

    async def _key(self, kid: str) -> jwt.PyJWK:
        if self._needs_fetch(kid):
            async with self._lock:
                # Another request may have refreshed while this one waited.
                if self._needs_fetch(kid):
                    await self._fetch()
        jwk = self._keys.get(kid)
        if jwk is None:
            raise InvalidToken("unknown_key")
        return jwk

    async def _fetch(self) -> None:
        try:
            response = await self._http.get(self._jwks_url, timeout=5.0)
            response.raise_for_status()
            entries = response.json().get("keys", [])
        except (httpx.HTTPError, ValueError, AttributeError):
            if not self._keys:
                raise VerifierUnavailable("signing keys unavailable") from None
            # Keep serving the cached keys; try again after the short interval.
            self._fetched_at = self._clock() - self._ttl + self._refetch_min
            return
        keys: dict[str, jwt.PyJWK] = {}
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("use", "sig") != "sig":
                continue
            kid = entry.get("kid")
            try:
                jwk = jwt.PyJWK(entry)
            except jwt.PyJWTError:
                continue
            if isinstance(kid, str) and jwk.algorithm_name in ASYMMETRIC:
                keys[kid] = jwk
        self._keys = keys
        self._fetched_at = self._clock()
