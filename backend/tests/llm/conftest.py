"""Fixtures for the model-gateway tests (issue #18). No network, no quota."""

import pytest
from app.llm.client import LLMClient
from app.llm.policy import RouteRegistry
from app.llm.testing import FakeClock, ScriptedChatTransport
from llmsupport import registry_data


@pytest.fixture
def make_registry():
    def build(models=("m1", "m2", "m3", "m4", "m5"), **policy) -> RouteRegistry:
        return RouteRegistry.model_validate(registry_data(models, **policy))

    return build


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def transport(clock) -> ScriptedChatTransport:
    return ScriptedChatTransport(clock)


@pytest.fixture
def llm(make_registry, transport, clock) -> LLMClient:
    return LLMClient(make_registry(), transport, clock=clock, sleep=clock.sleep)
