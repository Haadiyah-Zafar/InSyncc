"""Embedding adapter: one approved vector space, no cross-model fallback (#18)."""

import asyncio

import pytest
from app.llm.embeddings import APPROVED_EMBEDDING_SPACE, EmbeddingClient
from app.llm.errors import (
    EmbeddingCompatibilityError,
    EmbeddingError,
    FailureKind,
    ProviderError,
)
from app.llm.policy import Mode
from app.llm.testing import FakeClock, ScriptedEmbeddingTransport

MODEL = APPROVED_EMBEDDING_SPACE.model


def make(clock, steps, make_registry, model=MODEL):
    transport = ScriptedEmbeddingTransport(clock, steps)
    client = EmbeddingClient(
        transport,
        make_registry().policy,
        configured_model=model,
        clock=clock,
        sleep=clock.sleep,
    )
    return client, transport


def embed(client, texts=("a list", "a loop"), mode=Mode.BACKGROUND):
    return asyncio.run(client.embed(list(texts), request_id="emb-1", mode=mode))


def test_approved_space_is_nemotron_2048():
    assert APPROVED_EMBEDDING_SPACE.model == "nvidia/nemotron-3.5-embed-1b:free"
    assert APPROVED_EMBEDDING_SPACE.dimension == 2048


def test_embeds_with_the_approved_model(make_registry):
    clock = FakeClock()
    client, transport = make(clock, [], make_registry)
    result = embed(client)
    assert len(result.vectors) == 2
    assert all(len(vector) == 2048 for vector in result.vectors)
    assert transport.calls == [(MODEL, 2)]


def test_variant_suffix_in_reply_is_the_same_model(make_registry):
    client, _ = make(
        FakeClock(), [("nvidia/nemotron-3.5-embed-1b", 2048)], make_registry
    )
    assert len(embed(client).vectors[0]) == 2048


@pytest.mark.parametrize(
    "model",
    [
        "nvidia/nemotron-3-embed-1b:free",  # withdrawn S3 model (P0-07 section 10)
        "nvidia/nemotron-3.5-embed-8b:free",  # 4096 dimensions
        "liquid/lfm-2.5-embedding-350m:free",
    ],
)
def test_configuring_another_model_is_refused(make_registry, model):
    with pytest.raises(EmbeddingCompatibilityError):
        make(FakeClock(), [], make_registry, model=model)


def test_wrong_dimension_is_rejected(make_registry):
    client, _ = make(FakeClock(), [(MODEL, 1024)], make_registry)
    with pytest.raises(EmbeddingCompatibilityError, match="1024 != 2048"):
        embed(client)


def test_reply_from_another_model_is_rejected(make_registry):
    client, _ = make(FakeClock(), [("other/embedder", 2048)], make_registry)
    with pytest.raises(EmbeddingCompatibilityError):
        embed(client)


def test_transient_failures_retry_the_same_model_only(make_registry):
    clock = FakeClock()
    steps = [
        ProviderError(FailureKind.RATE_LIMITED, 429, retry_after_s=5),
        ProviderError(FailureKind.SERVER_ERROR, 503),
    ]
    client, transport = make(clock, steps, make_registry)
    result = embed(client)
    assert len(result.vectors) == 2
    assert [model for model, _ in transport.calls] == [MODEL, MODEL, MODEL]


def test_exhausted_retries_report_unavailable(make_registry):
    steps = [ProviderError(FailureKind.SERVER_ERROR, 503)] * 3
    client, transport = make(FakeClock(), steps, make_registry)
    with pytest.raises(EmbeddingError) as caught:
        embed(client)
    assert caught.value.kind is FailureKind.SERVER_ERROR
    assert len(transport.calls) == 3


def test_non_transient_failure_stops_at_once(make_registry):
    steps = [ProviderError(FailureKind.AUTHENTICATION, 401)]
    client, transport = make(FakeClock(), steps, make_registry)
    with pytest.raises(EmbeddingError) as caught:
        embed(client)
    assert caught.value.kind is FailureKind.AUTHENTICATION
    assert len(transport.calls) == 1


def test_retry_after_beyond_the_deadline_gives_up(make_registry):
    steps = [ProviderError(FailureKind.RATE_LIMITED, 429, retry_after_s=120)]
    client, transport = make(FakeClock(), steps, make_registry)
    with pytest.raises(EmbeddingError):
        embed(client, mode=Mode.INTERACTIVE)
    assert len(transport.calls) == 1


@pytest.mark.parametrize("texts", [(), ("ok", "  "), tuple(["x"] * 65)])
def test_bad_input_is_rejected_before_any_call(make_registry, texts):
    client, transport = make(FakeClock(), [], make_registry)
    with pytest.raises(EmbeddingError):
        embed(client, texts)
    assert transport.calls == []
