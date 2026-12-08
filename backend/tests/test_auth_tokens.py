"""Local Supabase token verification (issue #21): valid, expired, malformed,
wrong-audience and other unusable credentials, plus signing-key caching."""

import asyncio
import base64
import json
import time
import uuid

import jwt
import pytest
from app.auth.tokens import InvalidToken, TokenVerifier, VerifierUnavailable
from authsupport import ISSUER, SUPABASE_URL, FakeSupabase, signing_key
from pydantic import SecretStr

HS_SECRET = "synthetic-legacy-secret-for-tests-only-0123456789"


def run(coroutine):
    return asyncio.run(coroutine)


def verify(verifier: TokenVerifier, token: str):
    async def go():
        try:
            return await verifier.verify(token)
        finally:
            await verifier.aclose()

    return run(go())


def reason(verifier: TokenVerifier, token: str) -> str:
    with pytest.raises(InvalidToken) as raised:
        verify(verifier, token)
    return raised.value.reason


def test_valid_es256_token_gives_the_user_id_and_expiry():
    supabase = FakeSupabase()
    user_id = uuid.uuid4()
    token = supabase.token(user_id)
    verified = verify(supabase.verifier(), token)
    assert verified.user_id == user_id
    assert (
        verified.expires_at
        == jwt.decode(token, options={"verify_signature": False})["exp"]
    )


def test_valid_hs256_token_with_the_legacy_secret():
    user_id = uuid.uuid4()
    token = FakeSupabase().token(user_id, key=HS_SECRET, algorithm="HS256")
    verifier = TokenVerifier(SUPABASE_URL, jwt_secret=SecretStr(HS_SECRET))
    assert verify(verifier, token).user_id == user_id


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"lifetime_s": -120}, "expired"),
        ({"aud": "someone-else"}, "wrong_audience"),
        ({"iss": "http://other.test/auth/v1"}, "wrong_issuer"),
        ({"omit": ("exp",)}, "missing_claim"),
        ({"omit": ("sub",)}, "missing_claim"),
        ({"omit": ("aud",)}, "missing_claim"),
        ({"role": "anon"}, "not_a_user_token"),
        ({"role": "service_role"}, "not_a_user_token"),
        ({"sub": "not-a-uuid"}, "bad_subject"),
    ],
)
def test_unusable_claims_are_refused(change, expected):
    supabase = FakeSupabase()
    assert reason(supabase.verifier(), supabase.token(**change)) == expected


def test_expiry_has_only_a_small_leeway():
    supabase = FakeSupabase()
    # 5 s past expiry is inside the 10 s leeway; 30 s is not.
    assert verify(supabase.verifier(), supabase.token(lifetime_s=-5))
    assert reason(supabase.verifier(), supabase.token(lifetime_s=-30)) == "expired"


@pytest.mark.parametrize(
    "token", ["", "abc", "a.b.c", "Bearer x.y.z", "\x00\x01", "e30.e30.e30"]
)
def test_malformed_tokens_are_refused(token):
    assert reason(FakeSupabase().verifier(), token) in {
        "malformed",
        "missing_key_id",
        "algorithm_not_allowed",
    }


def test_tampered_payload_fails_the_signature_check():
    supabase = FakeSupabase()
    header, payload, signature = supabase.token().split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["sub"] = str(uuid.uuid4())
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
    token = f"{header}.{forged.decode()}.{signature}"
    assert reason(supabase.verifier(), token) == "bad_signature"


def test_token_signed_by_another_key_with_a_known_key_id_is_refused():
    supabase = FakeSupabase()
    other, _ = signing_key(supabase.kid)
    assert reason(supabase.verifier(), supabase.token(key=other)) == "bad_signature"


def test_alg_none_is_refused():
    supabase = FakeSupabase()
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "aud": "authenticated", "iss": ISSUER},
        None,
        algorithm="none",
    )
    assert reason(supabase.verifier(), token) == "algorithm_not_allowed"
    assert supabase.fetches == 0


def test_hs256_is_refused_without_a_configured_secret():
    # Prevents signing with a guessed secret, or with the public key as an HMAC key.
    supabase = FakeSupabase()
    token = supabase.token(key=HS_SECRET, algorithm="HS256")
    assert reason(supabase.verifier(), token) == "algorithm_not_allowed"


def test_header_algorithm_must_match_the_published_key():
    supabase = FakeSupabase()
    token = supabase.token(key=HS_SECRET, algorithm="HS384")
    assert reason(supabase.verifier(), token) == "algorithm_not_allowed"


def test_unknown_key_id_is_refused():
    supabase = FakeSupabase()
    stranger, _ = signing_key("stranger")
    token = supabase.token(kid="stranger", key=stranger)
    assert reason(supabase.verifier(), token) == "unknown_key"


def test_missing_key_id_is_refused():
    supabase = FakeSupabase()
    token = jwt.encode(
        {"sub": str(uuid.uuid4())}, supabase.keys[supabase.kid], algorithm="ES256"
    )
    assert reason(supabase.verifier(), token) == "missing_key_id"


def test_errors_never_contain_the_token():
    supabase = FakeSupabase()
    token = supabase.token(lifetime_s=-600)
    with pytest.raises(InvalidToken) as raised:
        verify(supabase.verifier(), token)
    assert token not in str(raised.value) and token not in repr(raised.value)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__


class Clock:
    def __init__(self) -> None:
        self.now = time.time()

    def __call__(self) -> float:
        return self.now


def test_signing_keys_are_cached_and_refreshed_after_the_ttl():
    supabase = FakeSupabase()
    clock = Clock()
    verifier = supabase.verifier(clock=clock, jwks_ttl_s=600)

    async def go():
        for _ in range(5):
            await verifier.verify(supabase.token())
        assert supabase.fetches == 1
        clock.now += 601
        await verifier.verify(supabase.token())
        assert supabase.fetches == 2
        await verifier.aclose()

    run(go())


def test_rotated_key_is_fetched_early_but_rate_limited():
    supabase = FakeSupabase()
    clock = Clock()
    verifier = supabase.verifier(clock=clock, refetch_min_interval_s=30)

    async def go():
        await verifier.verify(supabase.token())
        supabase.rotate("local-key-2")
        new_token = supabase.token()
        # Within 30 s of the last fetch an unknown key ID does not trigger a fetch.
        with pytest.raises(InvalidToken):
            await verifier.verify(new_token)
        assert supabase.fetches == 1
        clock.now += 31
        assert await verifier.verify(new_token)
        assert supabase.fetches == 2
        await verifier.aclose()

    run(go())


def test_unreachable_keys_without_a_cache_mean_unavailable_not_invalid():
    supabase = FakeSupabase(available=False)
    with pytest.raises(VerifierUnavailable):
        verify(supabase.verifier(), supabase.token())


def test_cached_keys_keep_working_while_supabase_is_unreachable():
    supabase = FakeSupabase()
    clock = Clock()
    verifier = supabase.verifier(clock=clock, jwks_ttl_s=600, refetch_min_interval_s=30)

    async def go():
        await verifier.verify(supabase.token())
        supabase.available = False
        clock.now += 601
        assert await verifier.verify(supabase.token())
        assert supabase.fetches == 2
        # The failed refresh is retried after the short interval, not every request.
        clock.now += 5
        await verifier.verify(supabase.token())
        assert supabase.fetches == 2
        clock.now += 30
        await verifier.verify(supabase.token())
        assert supabase.fetches == 3
        await verifier.aclose()

    run(go())


def test_concurrent_first_requests_fetch_the_keys_once():
    supabase = FakeSupabase()
    verifier = supabase.verifier()

    async def go():
        tokens = [supabase.token() for _ in range(10)]
        await asyncio.gather(*(verifier.verify(token) for token in tokens))
        await verifier.aclose()

    run(go())
    assert supabase.fetches == 1
