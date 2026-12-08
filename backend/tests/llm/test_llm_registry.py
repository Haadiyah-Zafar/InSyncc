"""Route registry: the shipped file and validation of bad files (issue #18)."""

import pytest
from app.llm.policy import (
    DEFAULT_ROUTES_FILE,
    Gateway,
    Mode,
    Operation,
    RouteConfigurationError,
    RouteRegistry,
    load_registry,
)
from llmsupport import registry_data
from pydantic import ValidationError

# P0-07 section 10 (approved 8 Dec 2026): 6 OpenRouter + 5 Groq models.
OPENROUTER_POOL = {
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "recursive/flint-v1.1:free",
    "liquid/lfm-3-1.7b:free",
    "nvidia/nemotron-3.5-lightning:free",
}
GROQ_POOL = {
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "llama-3.1-8b-instant",
}


def test_shipped_registry_matches_the_approved_decisions():
    registry = load_registry(DEFAULT_ROUTES_FILE)
    policy = registry.policy
    # S8, S8a, S9.
    assert policy.attempt_timeout_s == 20
    assert policy.max_models_per_operation == 3
    assert policy.max_regenerations == 1
    assert policy.deadline_s(Mode.INTERACTIVE) == 45
    assert policy.deadline_s(Mode.BACKGROUND) == 300
    by_gateway = {
        gateway: {route.model for route in registry.routes if route.gateway is gateway}
        for gateway in Gateway
    }
    assert by_gateway == {Gateway.OPENROUTER: OPENROUTER_POOL, Gateway.GROQ: GROQ_POOL}
    for route in registry.routes:
        if route.gateway is Gateway.OPENROUTER:
            assert route.model.endswith(":free")
            assert route.quota_domain == "openrouter-free"
            assert not route.allow_provider_fallbacks
        else:
            assert route.quota_domain == "groq-free"
    # 11 distinct models meet the 10-15 requirement.
    assert len(registry.routes) == 11
    assert registry.pool_shortfall == 0
    assert set(registry.operations) == set(Operation)
    for operation in Operation:
        ranked = registry.eligible(operation)
        assert len(ranked) == 11
        assert ranked[0].model == "llama-3.3-70b-versatile"
        # The first three attempts reach both independent accounts.
        assert {route.gateway for route in ranked[:3]} == set(Gateway)
    assert registry.eligible(Operation.TUTOR_REPLY)[-1].model == (
        "nvidia/nemotron-3.5-lightning:free"
    )


def test_shipped_file_holds_no_secret():
    text = DEFAULT_ROUTES_FILE.read_text(encoding="utf-8")
    assert "sk-or-" not in text and "gsk_" not in text
    lowered = text.lower().replace("openrouter_api_key", "").replace("groq_api_key", "")
    assert "api_key" not in lowered


def broken(change) -> dict:
    data = registry_data()
    change(data)
    return data


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["routes"].append(dict(d["routes"][0], rank=99)),  # same model twice
        lambda d: d["routes"][1].update(rank=1),  # duplicate rank
        lambda d: d["routes"][0].update(quota_domain="nowhere"),
        lambda d: d["operations"].pop("quiz_draft"),
        lambda d: d["operations"]["quiz_draft"].update(prefer=["unknown"]),
        lambda d: d["operations"]["quiz_draft"].update(prefer=["m1"], exclude=["m1"]),
        lambda d: d["operations"]["quiz_draft"].update(
            exclude=["m1", "m2", "m3", "m4", "m5"]
        ),
        lambda d: d["routes"][0].update(gateway="groq"),  # one domain, two gateways
        lambda d: d["routes"][0].update(gateway="kimi"),
        lambda d: d["policy"].update(max_models_per_operation=0),
        lambda d: d["policy"].update(attempt_timeout_s=-1),
        lambda d: d["policy"].update(unknown_setting=1),
        lambda d: d.update(
            routes=[
                {"model": f"m{i}", "rank": i, "quota_domain": "shared"}
                for i in range(1, 17)
            ]
        ),  # more than 15 models
    ],
)
def test_invalid_registries_are_rejected(change):
    with pytest.raises(ValidationError):
        RouteRegistry.model_validate(broken(change))


def test_load_errors_are_reported_safely(tmp_path):
    with pytest.raises(RouteConfigurationError, match="not found"):
        load_registry(tmp_path / "missing.toml")
    bad = tmp_path / "bad.toml"
    bad.write_text("[policy\n", encoding="utf-8")
    with pytest.raises(RouteConfigurationError, match="not valid TOML"):
        load_registry(bad)
    wrong = tmp_path / "wrong.toml"
    wrong.write_text("[policy]\nattempt_timeout_s = 'x'\n", encoding="utf-8")
    with pytest.raises(RouteConfigurationError, match="Invalid route file"):
        load_registry(wrong)
