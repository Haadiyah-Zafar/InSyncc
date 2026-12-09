"""Tutoring sessions, questions, check answers and teacher flags (issue #30).

Access (P0-03 matrix, "own tutoring evidence"): an enrolled student runs their
own sessions; the class teacher reads them and the class's "not covered"
flags. Anyone else gets 404; an invitee 403 ``not_enrolled``. Membership is
checked on every request, so a removed student is stopped at once.

Questions go through the router to the Tutor Agent (``agents.tutor``); clients
never call the agent directly. Every change needs an ``Idempotency-Key``
(P0-09 C2): a repeated question returns the reply already given, and the check
answer is final. The correct option is revealed only after the learner answers
or skips; it is never in a question reply.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from agents.core.router import Event, WorkflowFailed
from agents.tutor import EVENT as QUESTION_EVENT
from agents.tutor import TutorReply, reply_of
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.classes import CLASS_ARCHIVED
from app.api.idempotency import IdempotencyKey, record_id
from app.api.topics import topic_for
from app.auth.access import ClassRelation, ClassTeacher, class_relation
from app.auth.dependencies import CurrentUser, Principal
from app.db.models import (
    Class,
    ClassStatus,
    LearnerContext,
    LearningSession,
    Topic,
    TutoringFlag,
    TutoringInteraction,
    TutoringMessage,
    TutoringSession,
    UserRole,
)
from app.db.session import get_db_session
from app.errors import AppError
from app.services.tutoring import (
    SKIPPED,
    AnswerConflict,
    context_for,
    mark_answer,
    start_level,
)

router = APIRouter(tags=["tutoring"])

DbSession = Annotated[Session, Depends(get_db_session)]
Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]

NOT_FOUND = AppError(404, "tutoring_session_not_found", "Tutoring session not found.")


class StartRequest(BaseModel):
    class_session_id: uuid.UUID | None = None


class SessionOut(BaseModel):
    tutoring_session_id: uuid.UUID
    topic_id: uuid.UUID
    level: int
    started_at: datetime
    ended_at: datetime | None


class MessageOut(BaseModel):
    role: str
    content: dict
    created_at: datetime
    # For tutor answers: the learner's check result, once answered.
    check_selected: int | None = None
    check_correct: bool | None = None
    correct_option: int | None = None


class SessionDetail(SessionOut):
    messages: list[MessageOut]


class QuestionRequest(BaseModel):
    question: Question


class AnswerRequest(BaseModel):
    selected_option: int | None = Field(default=None, ge=0, le=3)  # null skips


class AnswerOut(BaseModel):
    correct: bool | None
    selected_option: int | None
    correct_option: int
    level: int
    correct_streak: int


class FlagOut(BaseModel):
    flag_id: uuid.UUID
    topic_id: uuid.UUID
    topic_name: str
    question: str
    created_at: datetime
    resolved_at: datetime | None


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _session_out(session: TutoringSession) -> SessionOut:
    return SessionOut(
        tutoring_session_id=session.tutoring_session_id,
        topic_id=session.topic_id,
        level=session.level,
        started_at=session.started_at,
        ended_at=session.ended_at,
    )


def _owned_session(
    db: Session, user: Principal, session_id: uuid.UUID, *, teacher_may_read: bool
) -> tuple[TutoringSession, LearnerContext]:
    """The session, if the caller is its (still enrolled) learner, or the class
    teacher when reading."""
    session = db.get(TutoringSession, session_id)
    if session is None:
        raise NOT_FOUND
    context = db.get(LearnerContext, session.context_id)
    assert context is not None
    relation = class_relation(db, user, context.class_id)
    if context.student_id == user.user_id and relation is ClassRelation.ENROLLED:
        return session, context
    if teacher_may_read and relation is ClassRelation.TEACHER:
        return session, context
    if context.student_id == user.user_id and relation is ClassRelation.INVITED:
        raise AppError(403, "not_enrolled", "Accept the class invitation to continue.")
    raise NOT_FOUND


def _active_class(db: Session, class_id: uuid.UUID) -> None:
    cls = db.get(Class, class_id)
    if cls is not None and cls.status is ClassStatus.archived:
        raise CLASS_ARCHIVED


# --- Sessions -------------------------------------------------------------------


@router.post(
    "/topics/{topic_id}/tutoring-sessions", response_model=SessionOut, status_code=201
)
def start_session(
    topic_id: uuid.UUID,
    body: StartRequest,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> SessionOut:
    topic = topic_for(db, user, topic_id, write=False)
    if user.role is not UserRole.student:
        raise AppError(403, "students_only", "Tutoring sessions are for students.")
    _active_class(db, topic.class_id)
    _no_store(response)
    session_id = record_id("tutoring_session", user.user_id, idempotency_key)
    existing = db.get(TutoringSession, session_id)
    if existing is not None:
        response.status_code = 200
        return _session_out(existing)
    if body.class_session_id is not None:
        linked = db.get(LearningSession, body.class_session_id)
        if linked is None or linked.topic_id != topic_id:
            raise AppError(
                422,
                "class_session_mismatch",
                "That class session is not for this topic.",
            )
    context = context_for(db, user.user_id, topic_id, topic.class_id)
    session = TutoringSession(
        tutoring_session_id=session_id,
        context_id=context.context_id,
        topic_id=topic_id,
        class_session_id=body.class_session_id,
        level=start_level(context),
        correct_streak=0,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return _session_out(session)


@router.get("/topics/{topic_id}/tutoring-sessions", response_model=list[SessionOut])
def my_sessions(
    topic_id: uuid.UUID, user: CurrentUser, db: DbSession, response: Response
) -> list[SessionOut]:
    """The caller's own sessions for the topic, newest first."""
    topic_for(db, user, topic_id, write=False)
    _no_store(response)
    sessions = db.scalars(
        select(TutoringSession)
        .join(LearnerContext, LearnerContext.context_id == TutoringSession.context_id)
        .where(
            TutoringSession.topic_id == topic_id,
            LearnerContext.student_id == user.user_id,
        )
        .order_by(TutoringSession.started_at.desc())
    ).all()
    return [_session_out(s) for s in sessions]


@router.get("/tutoring-sessions/{session_id}", response_model=SessionDetail)
def read_session(
    session_id: uuid.UUID, user: CurrentUser, db: DbSession, response: Response
) -> SessionDetail:
    """The session and its history (P0-05 G). Answers are shown only once given."""
    session, _ = _owned_session(db, user, session_id, teacher_may_read=True)
    _no_store(response)
    rows = db.execute(
        select(TutoringMessage, TutoringInteraction)
        .outerjoin(
            TutoringInteraction,
            TutoringInteraction.interaction_id == TutoringMessage.interaction_id,
        )
        .where(TutoringMessage.tutoring_session_id == session_id)
        .order_by(TutoringMessage.created_at, TutoringMessage.message_id)
    ).all()
    messages = []
    for message, interaction in rows:
        out = MessageOut(
            role=message.role.value,
            content=message.content,
            created_at=message.created_at,
        )
        if interaction is not None and interaction.check_selected is not None:
            skipped = interaction.check_selected == SKIPPED
            out.check_selected = None if skipped else interaction.check_selected
            out.check_correct = interaction.check_correct
            out.correct_option = interaction.check_answer
        messages.append(out)
    return SessionDetail(**_session_out(session).model_dump(), messages=messages)


@router.post("/tutoring-sessions/{session_id}/end", response_model=SessionOut)
def end_session(
    session_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> SessionOut:
    session, _ = _owned_session(db, user, session_id, teacher_may_read=False)
    if session.ended_at is None:
        session.ended_at = datetime.now(UTC)
        db.commit()
    _no_store(response)
    return _session_out(session)


# --- Questions and check answers ---------------------------------------------------


@router.post("/tutoring-sessions/{session_id}/questions", response_model=TutorReply)
def ask(
    session_id: uuid.UUID,
    body: QuestionRequest,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> TutorReply:
    session, context = _owned_session(db, user, session_id, teacher_may_read=False)
    if session.ended_at is not None:
        raise AppError(409, "session_ended", "This tutoring session has ended.")
    _active_class(db, context.class_id)
    runtime = getattr(request.app.state, "workflows", None)
    if runtime is None:
        raise AppError(
            503,
            "tutor_unavailable",
            "The tutor is not active right now. Please try again.",
        )
    db.commit()  # release this request's reads before the tutor's own transaction
    _no_store(response)
    try:
        run = runtime.router.dispatch(
            Event(
                type=QUESTION_EVENT,
                source="api",
                idempotency_key=idempotency_key,
                actor_id=user.user_id,
                class_id=context.class_id,
                topic_id=session.topic_id,
                student_id=user.user_id,
                payload={
                    "tutoring_session_id": str(session_id),
                    "question": body.question,
                },
            )
        )
    except WorkflowFailed as failed:
        if failed.code == "session_ended":
            raise AppError(
                409, "session_ended", "This tutoring session has ended."
            ) from None
        raise AppError(
            503,
            "tutor_unavailable",
            "The tutor is not active right now. Please try again.",
        ) from None
    if run.status.value == "failed":
        raise AppError(
            503,
            "tutor_unavailable",
            "The tutor is not active right now. Please try again.",
        )
    reply = reply_of(runtime.router, run.job_id)
    if reply is None:  # a repeat of a question still being answered
        raise AppError(
            409, "question_in_progress", "Your question is still being answered."
        )
    return TutorReply.model_validate(reply)


@router.post("/tutoring-interactions/{interaction_id}/answer", response_model=AnswerOut)
def answer_check(
    interaction_id: uuid.UUID,
    body: AnswerRequest,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> AnswerOut:
    interaction = db.get(TutoringInteraction, interaction_id)
    if interaction is None:
        raise AppError(404, "interaction_not_found", "Check question not found.")
    try:
        _owned_session(
            db, user, interaction.tutoring_session_id, teacher_may_read=False
        )
    except AppError as error:
        if error.code == "tutoring_session_not_found":
            raise AppError(
                404, "interaction_not_found", "Check question not found."
            ) from None
        raise
    options = len(interaction.check_question.get("options", []))
    if body.selected_option is not None and body.selected_option >= options:
        raise AppError(422, "invalid_option", "Choose one of the options shown.")
    try:
        result = mark_answer(db, interaction, body.selected_option)
    except AnswerConflict:
        raise AppError(
            409, "already_answered", "This check question was already answered."
        ) from None
    _no_store(response)
    return AnswerOut(
        correct=result.correct,
        selected_option=result.selected_option,
        correct_option=result.correct_option,
        level=result.level,
        correct_streak=result.correct_streak,
    )


# --- Teacher flags -------------------------------------------------------------------


@router.get("/classes/{class_id}/tutoring-flags", response_model=list[FlagOut])
def class_flags(
    access: ClassTeacher, db: DbSession, response: Response
) -> list[FlagOut]:
    """Questions the material did not cover (P0-05 G), newest first."""
    _no_store(response)
    rows = db.execute(
        select(TutoringFlag, Topic.name)
        .join(Topic, Topic.topic_id == TutoringFlag.topic_id)
        .where(TutoringFlag.class_id == access.class_id)
        .order_by(TutoringFlag.created_at.desc())
    ).all()
    return [
        FlagOut(
            flag_id=flag.flag_id,
            topic_id=flag.topic_id,
            topic_name=name,
            question=flag.question,
            created_at=flag.created_at,
            resolved_at=flag.resolved_at,
        )
        for flag, name in rows
    ]


@router.post("/tutoring-flags/{flag_id}/resolve", response_model=FlagOut)
def resolve_flag(
    flag_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> FlagOut:
    flag = db.get(TutoringFlag, flag_id)
    if (
        flag is None
        or class_relation(db, user, flag.class_id) is not ClassRelation.TEACHER
    ):
        raise AppError(404, "flag_not_found", "Flag not found.")
    if flag.resolved_at is None:
        flag.resolved_at = datetime.now(UTC)
        db.commit()
    topic = db.get(Topic, flag.topic_id)
    _no_store(response)
    return FlagOut(
        flag_id=flag.flag_id,
        topic_id=flag.topic_id,
        topic_name=topic.name if topic else "",
        question=flag.question,
        created_at=flag.created_at,
        resolved_at=flag.resolved_at,
    )
