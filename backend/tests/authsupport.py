"""Synthetic Supabase signing keys and access tokens for the #21 tests.

Keys are generated per test run; nothing here is a real Supabase credential.
"""

import json
import time
import uuid
from dataclasses import dataclass, field

import httpx
import jwt
from app.auth.tokens import TokenVerifier
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

SUPABASE_URL = "http://supabase.test"
ISSUER = f"{SUPABASE_URL}/auth/v1"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"


def signing_key(kid: str) -> tuple[ec.EllipticCurvePrivateKey, dict]:
    private = ec.generate_private_key(ec.SECP256R1())
    public = json.loads(ECAlgorithm.to_jwk(private.public_key()))
    public.update({"kid": kid, "alg": "ES256", "use": "sig"})
    return private, public


@dataclass
class FakeSupabase:
    """Serves a JWKS document and issues ES256 tokens like local Supabase."""

    kid: str = "local-key-1"
    available: bool = True
    fetches: int = 0
    keys: dict[str, ec.EllipticCurvePrivateKey] = field(default_factory=dict)
    published: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.rotate(self.kid)

    def rotate(self, kid: str, *, keep_old: bool = True) -> None:
        private, public = signing_key(kid)
        self.kid = kid
        self.keys[kid] = private
        self.published = [*self.published, public] if keep_old else [public]

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == JWKS_URL
        self.fetches += 1
        if not self.available:
            return httpx.Response(503)
        return httpx.Response(200, json={"keys": self.published})

    def verifier(self, **kwargs) -> TokenVerifier:
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.handler))
        return TokenVerifier(SUPABASE_URL, http=http, **kwargs)

    def token(
        self,
        user_id: uuid.UUID | str | None = None,
        *,
        kid: str | None = None,
        key: object = None,
        algorithm: str = "ES256",
        lifetime_s: int = 3600,
        omit: tuple[str, ...] = (),
        headers: dict | None = None,
        **claims,
    ) -> str:
        now = int(time.time())
        payload = {
            "sub": str(user_id or uuid.uuid4()),
            "aud": "authenticated",
            "iss": ISSUER,
            "role": "authenticated",
            "iat": now,
            "exp": now + lifetime_s,
            "email": "synthetic@example.test",
            "app_metadata": {"provider": "email"},
            **claims,
        }
        for name in omit:
            payload.pop(name, None)
        kid = kid or self.kid
        signing = key if key is not None else self.keys[kid]
        return jwt.encode(
            payload,
            signing,  # type: ignore[arg-type]
            algorithm=algorithm,
            headers={"kid": kid, **(headers or {})},
        )
