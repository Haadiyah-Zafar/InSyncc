"""Authorized top-three retrieval (issue #29).

Vectors are built by hand so every similarity is exact: the question is the unit
vector ``e0``, and a chunk at ``cos·e0 + sin·e1`` scores exactly ``cos``. The
embedder is a stand-in that returns the question vector; the real-provider
check is separate (PR notes). Runs in a rolled-back transaction on the
synthetic world (class A: topic A; class B: topic B).
"""

import math
import uuid
from dataclasses import dataclass

import pytest
from app.auth.dependencies import Principal
from app.db.models import UserRole
from app.llm.errors import (
    EmbeddingCompatibilityError,
    EmbeddingError,
    FailureKind,
    LLMConfigurationError,
)
from app.services.retrieval import (
    MIN_SIMILARITY,
    TOP_K,
    Retrieval,
    RetrievalDenied,
    RetrievalStatus,
    RetrievalUnavailable,
    Retriever,
)
from dbsupport import World
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.db

DIM = 2048


def at(similarity: float) -> list[float]:
    """A unit vector whose cosine with the question (e0) is ``similarity``."""
    vector = [0.0] * DIM
    vector[0] = similarity
    vector[1] = math.sqrt(max(0.0, 1 - similarity**2))
    return vector


QUESTION = at(1.0)


@dataclass
class Reply:
    vectors: tuple


class FakeClient:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls: list[tuple[list[str], str, str]] = []

    async def embed(self, texts, *, request_id, mode):
        self.calls.append((list(texts), request_id, mode.value))
        if self.error is not None:
            raise self.error
        return Reply((tuple(QUESTION),))


def retriever(client: FakeClient | None = None) -> tuple[Retriever, FakeClient]:
    client = client or FakeClient()
    return Retriever(lambda: client), client


def person(user_id: uuid.UUID, role=UserRole.student) -> Principal:
    return Principal(user_id, role, "Synthetic", "x@example.test", 0)


def add_topic(db: Connection, class_id: uuid.UUID, name: str) -> uuid.UUID:
    topic_id = uuid.uuid4()
    db.execute(
        text("INSERT INTO public.topic (topic_id, class_id, name) VALUES (:t, :c, :n)"),
        {"t": topic_id, "c": class_id, "n": name},
    )
    return topic_id


def add_material(
    db: Connection,
    topic_id: uuid.UUID,
    chunks: list[tuple[str, float]],
    *,
    status: str = "ready",
    title: str = "Loops notes",
) -> uuid.UUID:
    material_id = uuid.uuid4()
    db.execute(
        text(
            "INSERT INTO public.learning_material "
            "(material_id, topic_id, title, file_path, status) "
            "VALUES (:m, :t, :title, :p, CAST(:s AS public.material_status))"
        ),
        {
            "m": material_id,
            "t": topic_id,
            "title": title,
            "p": f"x/{material_id}",
            "s": status,
        },
    )
    for index, (chunk, similarity) in enumerate(chunks):
        db.execute(
            text(
                "INSERT INTO public.material_chunk "
                "(material_id, chunk_index, chunk_text, embedding) "
                "VALUES (:m, :i, :c, CAST(:v AS extensions.vector))"
            ),
            {
                "m": material_id,
                "i": index,
                "c": chunk,
                "v": "[" + ",".join(map(str, at(similarity))) + "]",
            },
        )
    return material_id


def ask(
    db: Connection, user: Principal, topic_id: uuid.UUID, r: Retriever | None = None
) -> Retrieval:
    r = r or retriever()[0]
    with Session(bind=db, join_transaction_mode="create_savepoint") as session:
        return r.retrieve(
            session, user, topic_id, "Why does range stop early?", request_id="test"
        )


# --- Selection ---------------------------------------------------------------------


def test_the_three_closest_chunks_of_the_topic_are_returned_in_order(
    db: Connection, world: World
):
    material = add_material(
        db,
        world.topic_a,
        [
            ("range excludes stop", 0.9),
            ("for loops", 0.6),
            ("while loops", 0.4),
            ("accumulators", 0.3),
            ("break", 0.2),
        ],
    )
    result = ask(db, person(world.enrolled_a), world.topic_a)
    assert result.status is RetrievalStatus.FOUND
    assert [c.text for c in result.chunks] == [
        "range excludes stop",
        "for loops",
        "while loops",
    ]
    assert len(result.chunks) == TOP_K
    assert [round(c.similarity, 3) for c in result.chunks] == [0.9, 0.6, 0.4]
    # Each chunk is traceable to its material and position.
    assert {c.material_id for c in result.chunks} == {material}
    assert [c.chunk_index for c in result.chunks] == [0, 1, 2]
    assert result.chunks[0].material_title == "Loops notes"


def test_chunks_under_the_threshold_are_not_returned(db: Connection, world: World):
    # pgvector stores 32-bit floats, so scores sit a hair either side of 0.15.
    assert MIN_SIMILARITY == 0.15
    add_material(
        db,
        world.topic_a,
        [("relevant", 0.5), ("just over", 0.151), ("just under", 0.149)],
    )
    result = ask(db, person(world.enrolled_a), world.topic_a)
    assert result.status is RetrievalStatus.FOUND
    assert [c.text for c in result.chunks] == [
        "relevant",
        "just over",
    ]  # fewer than 3


def test_no_relevant_chunk_is_a_no_match(db: Connection, world: World):
    add_material(db, world.topic_a, [("unrelated", 0.1), ("also unrelated", 0.05)])
    result = ask(db, person(world.enrolled_a), world.topic_a)
    assert (result.status, result.chunks) == (RetrievalStatus.NO_MATCH, ())


def test_a_closer_chunk_from_another_class_is_never_returned(
    db: Connection, world: World
):
    add_material(db, world.topic_a, [("class A loops", 0.3)])
    # Class B's material matches the question exactly, and class A has another
    # topic with a perfect match: neither is the student's current topic.
    add_material(db, world.topic_b, [("KESTREL-ISOLATION-7Q4", 1.0)] * 3)
    other_topic = add_topic(db, world.class_a, "Recursion")
    add_material(db, other_topic, [("other topic", 1.0)])

    result = ask(db, person(world.enrolled_a), world.topic_a)
    assert [c.text for c in result.chunks] == ["class A loops"]
    # The other class's teacher gets their own material, never class A's.
    teacher_b = ask(db, person(world.teacher_b, UserRole.teacher), world.topic_b)
    assert {c.text for c in teacher_b.chunks} == {"KESTREL-ISOLATION-7Q4"}


def test_only_ready_materials_are_searched(db: Connection, world: World):
    add_material(db, world.topic_a, [("ready text", 0.4)])
    add_material(db, world.topic_a, [("processing text", 0.99)], status="processing")
    add_material(db, world.topic_a, [("failed text", 0.99)], status="failed")
    result = ask(db, person(world.enrolled_a), world.topic_a)
    assert [c.text for c in result.chunks] == ["ready text"]
    assert (result.materials_processing, result.materials_failed) == (1, 1)


# --- Distinguishable outcomes ------------------------------------------------------------


def test_a_topic_without_materials_is_no_material(db: Connection, world: World):
    r, client = retriever()
    result = ask(db, person(world.enrolled_a), world.topic_a, r)
    assert result.status is RetrievalStatus.NO_MATERIAL
    assert client.calls == []  # no provider call needed


def test_materials_still_processing_or_failed_are_not_ready(
    db: Connection, world: World
):
    add_material(db, world.topic_a, [], status="processing")
    add_material(db, world.topic_a, [], status="failed")
    r, client = retriever()
    result = ask(db, person(world.enrolled_a), world.topic_a, r)
    assert (result.status, result.materials_processing, result.materials_failed) == (
        RetrievalStatus.NOT_READY,
        1,
        1,
    )
    assert client.calls == []


@pytest.mark.parametrize(
    "error, code",
    [
        (EmbeddingError("down", FailureKind.SERVER_ERROR), "embedding_unavailable"),
        (EmbeddingCompatibilityError("other model"), "embedding_mismatch"),
    ],
    ids=["provider-down", "mismatch"],
)
def test_provider_failures_are_errors_not_no_match(
    db: Connection, world: World, error, code
):
    add_material(db, world.topic_a, [("text", 0.9)])
    r, _ = retriever(FakeClient(error))
    with pytest.raises(RetrievalUnavailable) as failed:
        ask(db, person(world.enrolled_a), world.topic_a, r)
    assert failed.value.code == code


def test_missing_embedding_key_is_reported(db: Connection, world: World):
    add_material(db, world.topic_a, [("text", 0.9)])

    def no_key():
        raise LLMConfigurationError("OPENROUTER_API_KEY is not set")

    with pytest.raises(RetrievalUnavailable) as failed:
        ask(db, person(world.enrolled_a), world.topic_a, Retriever(no_key))
    assert failed.value.code == "embeddings_not_configured"


def test_the_question_is_embedded_once_in_interactive_mode(
    db: Connection, world: World
):
    add_material(db, world.topic_a, [("text", 0.9)])
    r, client = retriever()
    ask(db, person(world.enrolled_a), world.topic_a, r)
    assert client.calls == [(["Why does range stop early?"], "test", "interactive")]


# --- Access ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "who, reason",
    [
        ("pending_a", "not_enrolled"),
        ("declined_a", "not_found"),
        ("enrolled_b", "not_found"),
        ("unlinked_student", "not_found"),
        ("teacher_b", "not_found"),
    ],
)
def test_only_the_class_teacher_and_enrolled_students_may_retrieve(
    db: Connection, world: World, who, reason
):
    add_material(db, world.topic_a, [("text", 0.9)])
    r, client = retriever()
    with pytest.raises(RetrievalDenied) as denied:
        ask(db, person(getattr(world, who)), world.topic_a, r)
    assert denied.value.reason == reason
    assert client.calls == []  # refused before any provider call
    teacher = ask(db, person(world.teacher_a, UserRole.teacher), world.topic_a)
    assert teacher.status is RetrievalStatus.FOUND


def test_a_removed_student_loses_retrieval_at_once(db: Connection, world: World):
    add_material(db, world.topic_a, [("text", 0.9)])
    student = person(world.enrolled_a)
    assert ask(db, student, world.topic_a).status is RetrievalStatus.FOUND
    db.execute(
        text("DELETE FROM public.class_member WHERE class_id = :c AND student_id = :s"),
        {"c": world.class_a, "s": world.enrolled_a},
    )
    with pytest.raises(RetrievalDenied):
        ask(db, student, world.topic_a)


def test_unknown_topic_and_empty_question(db: Connection, world: World):
    with pytest.raises(RetrievalDenied):
        ask(db, person(world.enrolled_a), uuid.uuid4())
    with Session(bind=db, join_transaction_mode="create_savepoint") as session:
        with pytest.raises(ValueError):
            retriever()[0].retrieve(
                session,
                person(world.enrolled_a),
                world.topic_a,
                "   ",
                request_id="t",
            )
