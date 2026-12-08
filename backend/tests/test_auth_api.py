"""Authentication at the HTTP boundary without a database (issue #21).

Credential failures are one generic 401 in the P0-09 C1 envelope; nothing from
the token appears in the response or the logs.
"""

import logging

import pytest
from app.config import Settings
from app.main import create_app
from authsupport import SUPABASE_URL, FakeSupabase
from fastapi.testclient import TestClient

UNAUTHENTICATED = {
    "error": {"code": "not_authenticated", "message": "Sign in to continue."}
}


@pytest.fixture
def supabase() -> FakeSupabase:
    return FakeSupabase()


@pytest.fixture
def auth_client(supabase: FakeSupabase):
    app = create_app(
        Settings(environment="test", supabase_url=SUPABASE_URL, _env_file=None)
    )
    with TestClient(app) as client:
        app.state.auth = supabase.verifier()
        yield client


def assert_unauthenticated(response) -> None:
    assert response.status_code == 401
    assert response.json() == UNAUTHENTICATED
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": ""},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Token abc.def.ghi"},
        {"Authorization": "Bearer a.b.c extra"},
    ],
)
def test_missing_or_non_bearer_credentials_are_refused(auth_client, headers):
    assert_unauthenticated(auth_client.get("/me", headers=headers))


def test_two_authorization_headers_are_refused(auth_client, supabase):
    token = supabase.token()
    response = auth_client.get(
        "/me",
        headers=[("Authorization", f"Bearer {token}"), ("Authorization", "Bearer x")],
    )
    assert_unauthenticated(response)


@pytest.mark.parametrize(
    "change",
    [
        {"lifetime_s": -600},
        {"aud": "wrong"},
        {"role": "service_role"},
        {"role": "anon"},
    ],
)
def test_unusable_tokens_get_the_same_generic_answer(
    auth_client, supabase, caplog, change
):
    token = supabase.token(**change)
    with caplog.at_level(logging.INFO, logger="insync.auth"):
        response = auth_client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert_unauthenticated(response)
    # Neither the response nor the logs carry the token or its claims.
    for text in (response.text, caplog.text, str(response.headers)):
        assert token not in text
        assert "synthetic@example.test" not in text
    assert "auth_rejected" in caplog.text


def test_malformed_token_is_refused(auth_client):
    assert_unauthenticated(
        auth_client.get("/me", headers={"Authorization": "Bearer not-a-jwt"})
    )


def test_valid_token_without_a_database_is_unavailable_not_authorized(
    auth_client, supabase
):
    response = auth_client.get(
        "/me", headers={"Authorization": f"Bearer {supabase.token()}"}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"


def test_unreachable_signing_keys_give_503_not_401(auth_client, supabase):
    supabase.available = False
    response = auth_client.get(
        "/me", headers={"Authorization": f"Bearer {supabase.token()}"}
    )
    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "auth_unavailable",
            "message": "Sign-in is temporarily unavailable. Please try again shortly.",
        }
    }


def test_without_supabase_settings_signed_in_endpoints_are_unavailable(client):
    response = client.get("/me", headers={"Authorization": "Bearer a.b.c"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "auth_unavailable"


def test_public_endpoints_need_no_token(auth_client):
    assert auth_client.get("/health").status_code == 200


def test_settings_keep_supabase_secrets_hidden():
    settings = Settings(
        environment="test",
        supabase_url=SUPABASE_URL,
        supabase_jwt_secret="legacy-secret-value",
        supabase_service_role_key="service-role-value",
        _env_file=None,
    )
    rendered = repr(settings) + str(settings.model_dump())
    assert "legacy-secret-value" not in rendered
    assert "service-role-value" not in rendered
