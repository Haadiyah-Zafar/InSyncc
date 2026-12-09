"""The Tutor Agent (issue #30).

A learner asks a question in a tutoring session; the ``tutoring`` workflow
runs this agent once per question (router event ``tutoring.question_asked``).

Approved rules applied here:

- **P0-05 A (LLM matrix).** The model only writes words: an on/off/unclear
  topic check behind a deterministic gate (relevant material must exist), the
  explanation, worked example and check question from the retrieved chunks
  only, and a relevance check of that reply. Levels, counters, retrieval and
  check-answer marking are deterministic.
- **P0-05 F (levels).** Levels 1-3, clamped. Asking the same question again in
  the session lowers the level by one; a wrong check answer lowers it; two
  correct check answers in a row raise it (``tutoring_service``). Counters reset
  whenever the level changes and at the start of each session. Starting level:
  from the learner's quiz difficulty, and 1 for a new learner (user decision,
  9 Dec 2026); the weak-concept override waits for concept mastery (#39).
- **P0-05 G.** "Same question" means the same normalized text in the same
  session. Missing material (no chunk above the threshold): a short "not
  covered" message, no off-topic label, no level change, and a flag for the
  class teacher. Every explanation has a check question; skipping it changes
  nothing. Answers to an in-progress quiz are never revealed or confirmed.
- **Validation.** Output is checked (sources, options, quiz answers, lengths)
  and regenerated once (#18, S9); a failed relevance check also regenerates
  once. After that the learner sees the approved default message (S22).
- **User decision, 9 Dec 2026:** the check question is multiple choice; the
  correct option is stored for the server only.

The agent writes only its own records (P0-02 owner matrix): the session's
level and counter, the interaction, the messages, the flag and its learner
context fields. Model failures become an ``unavailable`` reply, never a
failed job, so the learner's history stays intact.
"""

import functools
import logging
import re
import uuid
from collections.abc import Callable
from typing import Any, Literal

from agents.core.base import AgentFailed, AgentResult, BaseAgent, Evidence
from agents.core.router import EventRouter
from agents.core.state import InSyncState
from app.auth.dependencies import Principal
from app.db.models import (
    Concept,
    LearnerContext,
    MessageRole,
    Topic,
    TutoringFlag,
    TutoringInteraction,
    TutoringMessage,
    TutoringSession,
    User,
)
from app.llm.client import LLMClient
from app.llm.errors import (
    LEARNER_MESSAGES,
    LLMConfigurationError,
    LLMError,
    LLMUnverified,
    Outcome,
    OutputRejected,
)
from app.llm.policy import Operation
from app.llm.transport import ChatMessage
from app.services.retrieval import (
    RetrievalDenied,
    RetrievalStatus,
    RetrievalUnavailable,
    RetrievedChunk,
    Retriever,
)
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("insync.tutor")

NAME = "tutor"
WORKFLOW = "tutoring"
EVENT = "tutoring.question_asked"

ReplyKind = Literal[
    "answer",
    "not_covered",
    "off_topic",
    "unclear",
    "not_ready",
    "unavailable",
    "quiz_protected",
]

MESSAGES = {
    "not_covered": (
        "The course material for this topic doesn't cover this question yet. "
        "Your teacher has been told, so they can add material."
    ),
    "off_topic": (
        "This question isn't about {topic}. Ask something about {topic}, or "
        "start a session for the topic it belongs to."
    ),
    "unclear": (
        "I'm not sure what you'd like to understand. Could you say a bit more "
        "about which part of {topic} you mean?"
    ),
    "not_ready": LEARNER_MESSAGES["material_processing"],
    "quiz_protected": (
        "That question is part of a quiz you are taking, so I can't give or "
        "confirm its answer. I can explain the idea behind it after the quiz."
    ),
}

LEVEL_GUIDE = {
    1: (
        "Level 1 (beginner): use short sentences and everyday words, explain "
        "one idea at a time, and keep the worked example very small."
    ),
    2: (
        "Level 2 (intermediate): use correct terms with a brief meaning, and a "
        "worked example of a few lines with a trace of what happens."
    ),
    3: (
        "Level 3 (advanced): be precise and concise, mention edge cases, and "
        "use a worked example that combines ideas."
    ),
}

# Returns the in-progress quiz questions of a learner in a topic, each with its
# answer texts (P0-05 G). Quiz attempts arrive with #36; until then, none.
ProtectedQuiz = Callable[[Session, uuid.UUID, uuid.UUID], list[tuple[str, list[str]]]]


def no_quiz_in_progress(
    db: Session, student_id: uuid.UUID, topic_id: uuid.UUID
) -> list[tuple[str, list[str]]]:
    return []


# --- Model output schemas ----------------------------------------------------------


class TopicCheck(BaseModel):
    verdict: Literal["on_topic", "off_topic", "unclear"]


class CheckQuestionDraft(BaseModel):
    question: str = Field(min_length=5, max_length=500)
    options: list[str] = Field(min_length=3, max_length=4)
    correct_option: int = Field(ge=0, le=3)

    @field_validator("options")
    @classmethod
    def _options(cls, options: list[str]) -> list[str]:
        cleaned = [option.strip() for option in options]
        if any(not option or len(option) > 200 for option in cleaned):
            raise ValueError("each option needs 1-200 characters")
        if len({option.lower() for option in cleaned}) != len(cleaned):
            raise ValueError("options must differ")
        return cleaned


class TutorDraft(BaseModel):
    explanation: str = Field(min_length=20, max_length=3000)
    worked_example: str = Field(min_length=10, max_length=3000)
    check_question: CheckQuestionDraft
    sources: list[str] = Field(min_length=1, max_length=3)


class RelevanceCheck(BaseModel):
    supported: bool


# --- The agent's output (stored in workflow state, returned by the API) -----------


class SourceRef(BaseModel):
    material_id: str
    material_title: str
    chunk_index: int


class CheckQuestionOut(BaseModel):
    question: str
    options: list[str]


class TutorReply(BaseModel):
    kind: ReplyKind
    level: int
    repeated_question: bool = False
    message: str | None = None
    explanation: str | None = None
    worked_example: str | None = None
    check_question: CheckQuestionOut | None = None
    interaction_id: str | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    ai_generated: bool = False  # P0-05 A label: "AI-generated"


def normalize_question(question: str) -> str:
    """P0-05 G: case, whitespace and punctuation do not make a new question."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", question.lower())).strip()


def _contains(text: str, phrase: str) -> bool:
    phrase = normalize_question(phrase)
    return len(phrase) >= 3 and f" {phrase} " in f" {normalize_question(text)} "


class TutorAgent(BaseAgent):
    name = NAME
    output_model = TutorReply

    def __init__(
        self,
        sessions: sessionmaker[Session],
        retriever: Retriever,
        text_model: Callable[[], LLMClient],
        protected_quiz: ProtectedQuiz = no_quiz_in_progress,
    ):
        self._sessions = sessions
        self._retriever = retriever
        self._text = text_model
        self._protected = protected_quiz

    # --- one question ---------------------------------------------------------------

    def run(self, state: InSyncState) -> AgentResult:
        payload = state["event"]["payload"]
        session_id = uuid.UUID(payload["tutoring_session_id"])
        student_id = uuid.UUID(state["event"]["actor_id"])
        question = str(payload["question"]).strip()
        request_id = f"tutor-{state['job_id']}"
        with self._sessions() as db:
            session = db.get(TutoringSession, session_id, with_for_update=True)
            context = db.get(LearnerContext, session.context_id) if session else None
            if session is None or context is None or context.student_id != student_id:
                raise AgentFailed(NAME, "session_not_found")
            if session.ended_at is not None:
                raise AgentFailed(NAME, "session_ended")
            topic = db.get(Topic, session.topic_id)
            user = db.get(User, student_id)
            normalized = normalize_question(question)
            repeated = (
                db.scalar(
                    select(TutoringMessage.message_id).where(
                        TutoringMessage.tutoring_session_id == session_id,
                        TutoringMessage.role == MessageRole.student,
                        TutoringMessage.normalized_question == normalized,
                    )
                )
                is not None
            )
            db.add(
                TutoringMessage(
                    tutoring_session_id=session_id,
                    role=MessageRole.student,
                    content={"text": question},
                    normalized_question=normalized,
                )
            )
            db.commit()
            reply, interaction = self._answer(
                db, session, context, topic, user, question, repeated, request_id
            )
            content = reply.model_dump(mode="json")
            db.add(
                TutoringMessage(
                    tutoring_session_id=session_id,
                    role=MessageRole.tutor,
                    content=content,
                    interaction_id=interaction.interaction_id if interaction else None,
                )
            )
            db.commit()
        evidence = ()
        if interaction is not None:
            evidence = (
                Evidence(
                    key=str(interaction.interaction_id),
                    kind="tutoring_interaction",
                    data={"level": reply.level, "repeated_question": repeated},
                ),
            )
        return AgentResult(reply, evidence)

    def _answer(
        self,
        db: Session,
        session: TutoringSession,
        context: LearnerContext,
        topic: Topic,
        user: User,
        question: str,
        repeated: bool,
        request_id: str,
    ) -> tuple[TutorReply, TutoringInteraction | None]:
        level = session.level

        def simple(kind: str, message: str | None = None) -> TutorReply:
            # No answer was given, so the level does not change (P0-05 G for
            # missing material; also for outages, so learners are never moved
            # down because the provider failed).
            text = message or MESSAGES[kind].format(topic=topic.name)
            return TutorReply(
                kind=kind, level=session.level, repeated_question=repeated, message=text
            )

        protected = self._protected(db, user.user_id, topic.topic_id)
        if any(_contains(question, q) or _contains(q, question) for q, _ in protected):
            return simple("quiz_protected"), None

        principal = Principal(user.user_id, user.role, user.full_name, user.email, 0)
        try:
            found = self._retriever.retrieve(
                db, principal, topic.topic_id, question, request_id=request_id
            )
        except RetrievalDenied:
            raise AgentFailed(NAME, "not_enrolled") from None
        except RetrievalUnavailable:
            return simple("unavailable", LEARNER_MESSAGES[Outcome.UNAVAILABLE]), None
        if found.status is RetrievalStatus.NOT_READY:
            return simple("not_ready"), None
        if found.status in (RetrievalStatus.NO_MATCH, RetrievalStatus.NO_MATERIAL):
            self._flag(db, session, topic, user, question)
            return simple("not_covered"), None

        try:
            client = self._text()
            verdict = self._topic_check(client, topic, db, question, request_id)
            if verdict != "on_topic":
                return simple(verdict), None
            if repeated and level > 1:
                level -= 1  # P0-05 F: the same question again (applied on answer)
            answers = [a for _, texts in protected for a in texts]
            draft = self._draft(
                client, topic, question, found.chunks, level, answers, request_id
            )
        except LLMConfigurationError:
            return simple("unavailable", LEARNER_MESSAGES[Outcome.CONFIGURATION]), None
        except LLMUnverified:
            return simple("unavailable", LEARNER_MESSAGES[Outcome.UNVERIFIED]), None
        except LLMError:
            return simple("unavailable", LEARNER_MESSAGES[Outcome.UNAVAILABLE]), None

        if draft is None:  # failed the relevance check twice
            return simple("unavailable", LEARNER_MESSAGES[Outcome.UNVERIFIED]), None
        if level != session.level:
            session.level = level
            session.correct_streak = 0  # counters reset when the level changes
        labels = {f"S{i + 1}": chunk for i, chunk in enumerate(found.chunks)}
        check = draft.check_question
        interaction = TutoringInteraction(
            interaction_id=uuid.uuid4(),
            context_id=context.context_id,
            tutoring_session_id=session.tutoring_session_id,
            explanation_level=level,
            repeated_confusion=repeated,
            check_question={"question": check.question, "options": check.options},
            check_answer=check.correct_option,
            summary=draft.explanation[:300],
        )
        db.add(interaction)
        context.explanation_level = level
        context.tutoring_summary = draft.explanation[:300]
        db.flush()
        sources = [
            SourceRef(
                material_id=str(labels[label].material_id),
                material_title=labels[label].material_title,
                chunk_index=labels[label].chunk_index,
            )
            for label in dict.fromkeys(draft.sources)
        ]
        reply = TutorReply(
            kind="answer",
            level=level,
            repeated_question=repeated,
            explanation=draft.explanation,
            worked_example=draft.worked_example,
            check_question=CheckQuestionOut(
                question=check.question, options=check.options
            ),
            interaction_id=str(interaction.interaction_id),
            sources=sources,
            ai_generated=True,
        )
        return reply, interaction

    # --- model calls ----------------------------------------------------------------

    def _call(self, client: LLMClient, **kwargs):
        return BaseAgent.call_async(functools.partial(client.generate, **kwargs)).value

    def _topic_check(
        self, client: LLMClient, topic: Topic, db: Session, question: str, rid: str
    ) -> str:
        concepts = db.scalars(
            select(Concept.name).where(Concept.topic_id == topic.topic_id)
        ).all()
        result = self._call(
            client,
            operation=Operation.TUTOR_TOPIC_CHECK,
            request_id=f"{rid}-topic",
            schema=TopicCheck,
            messages=[
                ChatMessage(
                    "system",
                    "You classify a student's question for a programming tutor. "
                    'Reply with JSON only: {"verdict": "on_topic" | "off_topic" | '
                    '"unclear"}. on_topic: it asks about the session topic or its '
                    "concepts. off_topic: it is about something else. unclear: you "
                    "cannot tell what is being asked.",
                ),
                ChatMessage(
                    "user",
                    f"Session topic: {topic.name}\n"
                    f"Concepts: {', '.join(concepts) or 'none listed'}\n"
                    f"Question: {question}",
                ),
            ],
        )
        return result.verdict

    def _draft(
        self,
        client: LLMClient,
        topic: Topic,
        question: str,
        chunks: tuple[RetrievedChunk, ...],
        level: int,
        protected_answers: list[str],
        rid: str,
    ) -> TutorDraft | None:
        labels = {f"S{i + 1}" for i in range(len(chunks))}
        excerpts = "\n\n".join(
            f"[S{i + 1}] (from '{chunk.material_title}')\n{chunk.text}"
            for i, chunk in enumerate(chunks)
        )

        def validate(draft: TutorDraft) -> None:
            if not set(draft.sources) <= labels:
                raise OutputRejected("unknown_source")
            if draft.check_question.correct_option >= len(draft.check_question.options):
                raise OutputRejected("answer_out_of_range")
            text = " ".join(
                [draft.explanation, draft.worked_example, draft.check_question.question]
                + draft.check_question.options
            )
            if any(_contains(text, answer) for answer in protected_answers):
                raise OutputRejected("reveals_quiz_answer")

        messages = [
            ChatMessage(
                "system",
                "You are InSync's tutor for a Programming Fundamentals course. Answer "
                "the student's question using ONLY the course excerpts given. Do not "
                "add facts that are not in them. Python is the only programming "
                "language. "
                + LEVEL_GUIDE[level]
                + ' Reply with JSON only: {"explanation": str, "worked_example": str, '
                '"check_question": {"question": str, "options": [3 or 4 short '
                'strings], "correct_option": index of the right option from 0}, '
                '"sources": ["S1", ...the excerpts you used]}. The check question '
                "tests the idea you explained and has exactly one correct option.",
            ),
            ChatMessage(
                "user",
                f"Topic: {topic.name}\n\nCourse excerpts:\n{excerpts}\n\n"
                f"Student question: {question}",
            ),
        ]
        for attempt in (1, 2):
            draft = self._call(
                client,
                operation=Operation.TUTOR_REPLY,
                request_id=f"{rid}-reply-{attempt}",
                schema=TutorDraft,
                validator=validate,
                messages=messages,
            )
            supported = self._call(
                client,
                operation=Operation.TUTOR_RELEVANCE_CHECK,
                request_id=f"{rid}-check-{attempt}",
                schema=RelevanceCheck,
                messages=[
                    ChatMessage(
                        "system",
                        "You check a tutor's reply. Reply with JSON only: "
                        '{"supported": true | false}. true only if the reply answers '
                        "the question and everything in it is supported by the "
                        "excerpts.",
                    ),
                    ChatMessage(
                        "user",
                        f"Excerpts:\n{excerpts}\n\nQuestion: {question}\n\n"
                        f"Reply: {draft.model_dump_json()}",
                    ),
                ],
            ).supported
            if supported:
                return draft
            logger.info(
                "tutor_reply_unsupported request_id=%s attempt=%d", rid, attempt
            )
        return None

    def _flag(
        self,
        db: Session,
        session: TutoringSession,
        topic: Topic,
        user: User,
        question: str,
    ) -> None:
        db.add(
            TutoringFlag(
                class_id=topic.class_id,
                topic_id=topic.topic_id,
                tutoring_session_id=session.tutoring_session_id,
                student_id=user.user_id,
                question=question[:1000],
            )
        )
        db.flush()


def tutoring_graph(agent: TutorAgent):
    from agents.core.context import workflow_graph
    from langgraph.graph import END, START

    graph = workflow_graph()
    graph.add_node(NAME, agent.node())
    graph.add_edge(START, NAME)
    graph.add_edge(NAME, END)
    return graph


def register(router: EventRouter, agent: TutorAgent) -> None:
    router.add_workflow(WORKFLOW, tutoring_graph(agent))
    router.route(EVENT, workflow=WORKFLOW, producers={"api"})


def reply_of(router: EventRouter, job_id: uuid.UUID) -> dict[str, Any] | None:
    outputs = router.state_of(WORKFLOW, job_id).get("outputs", {})
    return outputs.get(NAME)
