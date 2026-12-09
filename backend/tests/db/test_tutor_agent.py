"""The Tutor Agent through the real router and workflow (issue #30).

Committed synthetic world on the test database; the model is scripted
(``tutorsupport.ScriptedText``) and retrieval uses exact hand-built vectors.
The real-provider check is separate and labelled as such in the PR notes.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from agents import tutor
from agents.core.checkpoint import checkpointer_connection
from agents.core.router import Event, EventRouter, WorkflowFailed
from app.llm.errors import LEARNER_MESSAGES, LLMUnavailable, Outcome
from app.services.retrieval import Retriever
from dbsupport import World
from sqlalchemy import URL, Engine, create_engine, pool, text
from sqlalchemy.orm import sessionmaker
from tutorsupport import (
    ON_TOPIC,
    SUPPORTED,
    UNSUPPORTED,
    FixedEmbedder,
    ScriptedText,
    answering,
    draft,
    vector_literal,
)

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("quiet_queue")]


@dataclass
class Rig:
    router: EventRouter
    engine: Engine
    text: ScriptedText
    world: World
    protected: list

    def session(self, level: int = 1, topic=None) -> uuid.UUID:
        w = self.world
        with self.engine.begin() as c:
            context = c.execute(
                text(
                    "INSERT INTO public.learner_context (student_id, topic_id, class_id) "
                    "VALUES (:s, :t, :c) ON CONFLICT (student_id, topic_id, class_id) "
                    "DO UPDATE SET updated_at = now() RETURNING context_id"
                ),
                {"s": w.enrolled_a, "t": topic or w.topic_a, "c": w.class_a},
            ).scalar_one()
            return c.execute(
                text(
                    "INSERT INTO public.tutoring_session (context_id, topic_id, level) "
                    "VALUES (:x, :t, :l) RETURNING tutoring_session_id"
                ),
                {"x": context, "t": topic or w.topic_a, "l": level},
            ).scalar_one()

    def material(self, chunks, status="ready", topic=None) -> uuid.UUID:
        material_id = uuid.uuid4()
        with self.engine.begin() as c:
            c.execute(
                text(
                    "INSERT INTO public.learning_material "
                    "(material_id, topic_id, title, file_path, status) VALUES "
                    "(:m, :t, 'Loops notes', :p, CAST(:s AS public.material_status))"
                ),
                {
                    "m": material_id,
                    "t": topic or self.world.topic_a,
                    "p": f"t/{material_id}",
                    "s": status,
                },
            )
            for i, (chunk, similarity) in enumerate(chunks):
                c.execute(
                    text(
                        "INSERT INTO public.material_chunk "
                        "(material_id, chunk_index, chunk_text, embedding) "
                        "VALUES (:m, :i, :t, CAST(:v AS extensions.vector))"
                    ),
                    {
                        "m": material_id,
                        "i": i,
                        "t": chunk,
                        "v": vector_literal(similarity),
                    },
                )
        return material_id

    def ask(self, session_id, question="Why does range(1, 4) stop at 3?", key=None):
        result = self.router.dispatch(
            Event(
                type="tutoring.question_asked",
                source="api",
                idempotency_key=key or str(uuid.uuid4()),
                actor_id=self.world.enrolled_a,
                class_id=self.world.class_a,
                topic_id=self.world.topic_a,
                student_id=self.world.enrolled_a,
                payload={"tutoring_session_id": str(session_id), "question": question},
            )
        )
        return tutor.TutorReply.model_validate(
            tutor.reply_of(self.router, result.job_id)
        )

    def rows(self, sql, **params):
        with self.engine.connect() as c:
            return c.execute(text(sql), params).all()


@pytest.fixture
def rig(test_database_url: URL, committed_world: World) -> Iterator[Rig]:
    engine = create_engine(test_database_url, poolclass=pool.NullPool)
    sessions = sessionmaker(engine, expire_on_commit=False)
    scripted = ScriptedText()
    protected: list = []
    embedder = FixedEmbedder()
    try:
        with checkpointer_connection(test_database_url) as checkpointer:
            router = EventRouter(sessions, checkpointer)
            agent = tutor.TutorAgent(
                sessions,
                Retriever(lambda: embedder),
                lambda: scripted,
                lambda db, student, topic: protected,
            )
            tutor.register(router, agent)
            yield Rig(router, engine, scripted, committed_world, protected)
    finally:
        engine.dispose()


LOOPS = [("range(a, b) excludes b.", 0.6), ("for loops visit items.", 0.4)]


# --- Answers ---------------------------------------------------------------------------


def test_an_on_topic_question_gets_a_grounded_answer(rig: Rig):
    material = rig.material(LOOPS)
    session = rig.session()
    answering(rig.text, draft(sources=["S1", "S2"]))
    reply = rig.ask(session)

    assert (reply.kind, reply.level, reply.ai_generated) == ("answer", 1, True)
    assert reply.explanation and reply.worked_example
    assert reply.check_question.options == ["1, 2, 3, 4", "1, 2, 3", "0, 1, 2, 3"]
    assert (
        "correct_option" not in reply.model_dump_json()
    )  # never sent with the question
    assert [(s.material_id, s.chunk_index) for s in reply.sources] == [
        (str(material), 0),
        (str(material), 1),
    ]
    assert rig.text.calls == [
        "tutor_topic_check",
        "tutor_reply",
        "tutor_relevance_check",
    ]
    # The prompt holds only the retrieved excerpts and the level guidance.
    assert (
        "[S1]" in rig.text.prompts[1]
        and "range(a, b) excludes b." in rig.text.prompts[1]
    )

    [interaction] = rig.rows(
        "SELECT explanation_level, repeated_confusion, check_answer, check_selected "
        "FROM public.tutoring_interaction WHERE tutoring_session_id = :s",
        s=session,
    )
    assert tuple(interaction) == (1, False, 1, None)
    messages = rig.rows(
        "SELECT role::text, content FROM public.tutoring_message "
        "WHERE tutoring_session_id = :s ORDER BY created_at",
        s=session,
    )
    assert [m.role for m in messages] == ["student", "tutor"]
    assert "correct_option" not in str(messages[1].content)


def test_a_repeated_question_lowers_the_level_once_per_repeat(rig: Rig):
    rig.material(LOOPS)
    session = rig.session(level=3)
    with rig.engine.begin() as c:
        c.execute(
            text(
                "UPDATE public.tutoring_session SET correct_streak = 1 "
                "WHERE tutoring_session_id = :s"
            ),
            {"s": session},
        )
    answering(rig.text)
    assert rig.ask(session, "What is a loop?").level == 3
    answering(rig.text)
    second = rig.ask(session, "  what is a LOOP?! ")  # same after normalization
    assert (second.level, second.repeated_question) == (2, True)
    assert (
        rig.rows(
            "SELECT correct_streak FROM public.tutoring_session "
            "WHERE tutoring_session_id = :s",
            s=session,
        )[0][0]
        == 0
    )
    assert "Level 2" in rig.text.prompts[-2]


def test_level_one_stays_at_one_on_a_repeat(rig: Rig):
    rig.material(LOOPS)
    session = rig.session(level=1)
    answering(rig.text)
    rig.ask(session, "What is a loop?")
    answering(rig.text)
    assert rig.ask(session, "What is a loop?").level == 1


# --- Missing material, topic and readiness -------------------------------------------------


@pytest.mark.parametrize(
    "chunks", [[("unrelated", 0.05)], None], ids=["no-match", "no-material"]
)
def test_uncovered_questions_flag_the_teacher_without_any_model_call(rig: Rig, chunks):
    if chunks is not None:
        rig.material(chunks)
    session = rig.session(level=2)
    reply = rig.ask(session, "What is photosynthesis?")
    assert (reply.kind, reply.level) == ("not_covered", 2)  # no level change
    assert "doesn't cover" in reply.message and "off" not in reply.message.lower()
    assert rig.text.calls == []
    [flag] = rig.rows(
        "SELECT class_id, question FROM public.tutoring_flag "
        "WHERE tutoring_session_id = :s",
        s=session,
    )
    assert tuple(flag) == (rig.world.class_a, "What is photosynthesis?")


def test_materials_still_processing_are_reported_without_a_flag(rig: Rig):
    rig.material([], status="processing")
    session = rig.session()
    reply = rig.ask(session)
    assert reply.kind == "not_ready"
    assert (
        rig.rows(
            "SELECT * FROM public.tutoring_flag WHERE tutoring_session_id = :s",
            s=session,
        )
        == []
    )


@pytest.mark.parametrize("verdict", ["off_topic", "unclear"])
def test_off_topic_and_unclear_questions_get_a_message_only(rig: Rig, verdict):
    rig.material(LOOPS)
    session = rig.session(level=2)
    rig.text.add("tutor_topic_check", {"verdict": verdict})
    reply = rig.ask(session)
    assert (reply.kind, reply.level, reply.interaction_id) == (verdict, 2, None)
    assert rig.world.topic_a and "Loops" in reply.message
    assert rig.text.calls == ["tutor_topic_check"]


# --- Validation and failures ------------------------------------------------------------------


def test_an_invalid_draft_is_regenerated_once(rig: Rig):
    rig.material(LOOPS)
    session = rig.session()
    answering(rig.text, draft(sources=["S9"]), draft())  # unknown source, then valid
    assert rig.ask(session).kind == "answer"
    assert rig.text.calls.count("tutor_reply") == 2


def test_two_invalid_drafts_give_the_default_message(rig: Rig):
    rig.material(LOOPS)
    session = rig.session()
    rig.text.add("tutor_topic_check", ON_TOPIC)
    rig.text.add(
        "tutor_reply", draft(answer=3), draft(answer=3)
    )  # option 3 of 3 options
    reply = rig.ask(session)
    assert (reply.kind, reply.message) == (
        "unavailable",
        LEARNER_MESSAGES[Outcome.UNVERIFIED],
    )
    assert (
        rig.rows(
            "SELECT * FROM public.tutoring_interaction WHERE tutoring_session_id = :s",
            s=session,
        )
        == []
    )


def test_an_unsupported_reply_is_regenerated_then_refused(rig: Rig):
    rig.material(LOOPS)
    session = rig.session()
    rig.text.add("tutor_topic_check", ON_TOPIC, ON_TOPIC)
    rig.text.add("tutor_reply", draft(), draft(), draft(), draft())
    rig.text.add("tutor_relevance_check", UNSUPPORTED, SUPPORTED)
    assert rig.ask(session).kind == "answer"  # second draft passed
    rig.text.add("tutor_relevance_check", UNSUPPORTED, UNSUPPORTED)
    reply = rig.ask(session, "Another question?")
    assert (reply.kind, reply.message) == (
        "unavailable",
        LEARNER_MESSAGES[Outcome.UNVERIFIED],
    )


def test_a_provider_outage_keeps_the_history_and_says_so(rig: Rig):
    rig.material(LOOPS)
    session = rig.session()
    rig.text.add("tutor_topic_check", LLMUnavailable("all routes busy"))
    reply = rig.ask(session)
    assert (reply.kind, reply.message) == (
        "unavailable",
        LEARNER_MESSAGES[Outcome.UNAVAILABLE],
    )
    roles = [
        r[0]
        for r in rig.rows(
            "SELECT role::text FROM public.tutoring_message WHERE tutoring_session_id = :s "
            "ORDER BY created_at",
            s=session,
        )
    ]
    assert roles == ["student", "tutor"]  # the question and the notice are kept


# --- Quiz protection and duplicates --------------------------------------------------------------


def test_answers_to_an_ongoing_quiz_are_never_given(rig: Rig):
    rig.material(LOOPS)
    session = rig.session()
    rig.protected.append(("What does range(1, 5) produce", ["1, 2, 3, 4"]))
    reply = rig.ask(session, "What does range(1, 5) produce?")
    assert reply.kind == "quiz_protected" and rig.text.calls == []
    # Another question: a draft that would reveal the quiz answer is rejected twice.
    rig.text.add("tutor_topic_check", ON_TOPIC)
    rig.text.add("tutor_reply", draft(), draft())  # both contain "1, 2, 3, 4"
    reply = rig.ask(session, "How does range work?")
    assert reply.kind == "unavailable"


def test_a_repeated_request_returns_the_same_reply_once(rig: Rig):
    rig.material(LOOPS)
    session = rig.session()
    answering(rig.text)
    first = rig.ask(session, key="same-key")
    again = rig.ask(session, key="same-key")
    assert again == first
    assert (
        len(
            rig.rows(
                "SELECT * FROM public.tutoring_interaction "
                "WHERE tutoring_session_id = :s",
                s=session,
            )
        )
        == 1
    )


def test_an_ended_session_takes_no_questions(rig: Rig):
    session = rig.session()
    with rig.engine.begin() as c:
        c.execute(
            text(
                "UPDATE public.tutoring_session SET ended_at = now() "
                "WHERE tutoring_session_id = :s"
            ),
            {"s": session},
        )
    with pytest.raises(WorkflowFailed) as failed:
        rig.ask(session)
    assert failed.value.code == "session_ended"


def test_an_outage_on_a_repeated_question_does_not_lower_the_level(rig: Rig):
    rig.material(LOOPS)
    session = rig.session(level=2)
    answering(rig.text)
    rig.ask(session, "What is a loop?")
    rig.text.add("tutor_topic_check", ON_TOPIC)
    rig.text.add("tutor_reply", LLMUnavailable("all routes busy"))
    reply = rig.ask(session, "What is a loop?")
    assert (reply.kind, reply.level, reply.repeated_question) == (
        "unavailable",
        2,
        True,
    )
    assert (
        rig.rows(
            "SELECT level FROM public.tutoring_session WHERE tutoring_session_id = :s",
            s=session,
        )[0][0]
        == 2
    )
