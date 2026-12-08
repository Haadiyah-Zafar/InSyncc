"""Settings and application wiring for the model gateway (issue #18)."""

import asyncio

import pytest
from app.config import Settings, _env_name
from app.llm import Gateway, LLMConfigurationError, build_llm_services
from app.llm.errors import EmbeddingCompatibilityError
from app.llm.policy import RouteConfigurationError
from app.llm.transport import GroqTransport, OpenRouterTransport
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr

KEY = "sk-or-test-not-a-real-key"
GROQ_KEY = "gsk-test-not-a-real-key"


def test_key_and_embedding_model_use_the_approved_names(monkeypatch):
    monkeypatch.setenv("INSYNC_ENVIRONMENT", "test")
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("EMBEDDING_MODEL", "nvidia/nemotron-3.5-embed-1b:free")
    settings = Settings(_env_file=None)
    assert settings.openrouter_api_key.get_secret_value() == KEY
    assert settings.groq_api_key.get_secret_value() == GROQ_KEY
    for secret in (KEY, GROQ_KEY):
        assert secret not in repr(settings)
        assert secret not in str(settings.model_dump())


def test_configuration_errors_name_aliased_settings_correctly():
    assert _env_name("OPENROUTER_API_KEY") == "OPENROUTER_API_KEY"
    assert _env_name("GROQ_API_KEY") == "GROQ_API_KEY"
    assert _env_name("EMBEDDING_MODEL") == "EMBEDDING_MODEL"
    assert _env_name("database_url") == "INSYNC_DATABASE_URL"


def test_app_starts_without_a_key_and_reports_not_configured(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = create_app(Settings(environment="test", _env_file=None))
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200
        services = app.state.llm
        assert not services.configured
        with pytest.raises(LLMConfigurationError):
            _ = services.text
        assert len(services.registry.routes) == 11


def test_app_with_a_key_builds_clients_lazily():
    settings = Settings(
        environment="test", _env_file=None, openrouter_api_key=SecretStr(KEY)
    )
    services = build_llm_services(settings)
    assert services.configured
    assert services._transports == {}  # nothing created until first use
    assert services.text is services.text
    assert services.embeddings.space.dimension == 2048
    asyncio.run(services.aclose())


def test_changed_embedding_model_fails_startup():
    settings = Settings(
        environment="test",
        _env_file=None,
        embedding_model="liquid/lfm-2.5-embedding-350m:free",
    )
    with pytest.raises(EmbeddingCompatibilityError):
        create_app(settings)


def test_broken_route_file_fails_startup(tmp_path):
    bad = tmp_path / "routes.toml"
    bad.write_text("[policy]\n", encoding="utf-8")
    settings = Settings(environment="test", _env_file=None, llm_routes_file=bad)
    with pytest.raises(RouteConfigurationError):
        create_app(settings)


def test_groq_key_alone_serves_text_but_not_embeddings(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    settings = Settings(
        environment="test", _env_file=None, groq_api_key=SecretStr(GROQ_KEY)
    )
    services = build_llm_services(settings)
    assert services.gateways == (Gateway.GROQ,)
    assert set(services.text._transports) == {Gateway.GROQ}
    with pytest.raises(LLMConfigurationError, match="OPENROUTER_API_KEY"):
        _ = services.embeddings
    asyncio.run(services.aclose())


def test_both_keys_build_one_transport_per_gateway(monkeypatch):
    settings = Settings(
        environment="test",
        _env_file=None,
        openrouter_api_key=SecretStr(KEY),
        groq_api_key=SecretStr(GROQ_KEY),
    )
    services = build_llm_services(settings)
    assert services.gateways == (Gateway.OPENROUTER, Gateway.GROQ)
    transports = services.text._transports
    assert isinstance(transports[Gateway.OPENROUTER], OpenRouterTransport)
    assert isinstance(transports[Gateway.GROQ], GroqTransport)
    asyncio.run(services.aclose())
