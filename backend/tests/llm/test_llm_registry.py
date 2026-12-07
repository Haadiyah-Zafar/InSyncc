"""Route registry: the shipped file and validation of bad files (issue #18)."""

import pytest
from app.llm.policy import (
    DEFAULT_ROUTES_FILE,
    Mode,
    Operation,
    RouteConfigurationError,
    RouteRegistry,
    load_registry,
)
from llmsupport import registry_data
from pydantic import ValidationError

# P0-07 section 4.1 and 4.6: the nine working free models (5 Nov 2026).
VERIFIED_POOL = {
    "nvidia/nemotron-3.5-super-vl:free",
    "liquid/lfm-2.5-2.6b:free",
    "cohere/north-mini-code:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "dots-studio/dots-3-note-preview:free",
    "xingchen-agi/xing4.0-29b-a4b:free",
    "nvidia/nemotron-3.5-lightning:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "recursive/flint-v1.0:free",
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
    # The verified pool only; the busy Gemma models are not configured.
    assert {route.model for route in registry.routes} == VERIFIED_POOL
    assert all(route.model.endswith(":free") for route in registry.routes)
    assert all(not route.allow_provider_fallbacks for route in registry.routes)
    # The 10-model minimum is not met and is reported, not hidden.
    assert registry.pool_shortfall == 1
    assert set(registry.operations) == set(Operation)
    for operation in Operation:
        assert len(registry.eligible(operation)) == 9
    assert registry.eligible(Operation.DISCUSSION_HINT)[0].model == (
        "cohere/north-mini-code:free"
    )
    assert registry.eligible(Operation.TUTOR_REPLY)[0].model == (
        "nvidia/nemotron-3.5-super-vl:free"
    )


def test_shipped_file_holds_no_secret():
    text = DEFAULT_ROUTES_FILE.read_text(encoding="utf-8")
    assert "sk-or-" not in text
    assert "api_key" not in text.lower().replace("openrouter_api_key", "")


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
