"""Core identity, class, topic and session tables (issue #16).

Source: P0-08 canonical schema (issue #9, approved 9 Nov 2026) and the candidate
inventory for USER, CLASS, CLASS_MEMBER, TOPIC, CONCEPT and LEARNING_SESSION.
Dictionary names win (S19). Only these six tables belong to #16; feature issues add
their own tables in later Alembic revisions.

Columns, enums and nullability follow the dictionary. Defaults are limited to
generated identifiers and record-creation timestamps; status values are always
supplied by the application. Row-level security, grants and the role-integrity
triggers live in the migrations, not in these models.
"""

import enum
import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

GENERATED_UUID = text("gen_random_uuid()")
# P0-07 S3a (approved 8 Dec 2026); changing it needs a re-embedding migration.
EMBEDDING_DIMENSION = 2048


class UserRole(enum.StrEnum):
    student = "student"
    teacher = "teacher"


class ClassStatus(enum.StrEnum):
    active = "active"
    archived = "archived"


class MemberStatus(enum.StrEnum):
    # P0-03 Decision B (B3): teacher invites by email; student accepts or declines.
    pending = "pending"
    enrolled = "enrolled"
    declined = "declined"


class SessionStatus(enum.StrEnum):
    active = "active"
    ended = "ended"


def _pg_enum(enum_class: type[enum.StrEnum], name: str) -> Enum:
    return Enum(
        enum_class,
        name=name,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class User(Base):
    """Application profile. ``user_id`` is the Supabase Auth user ID (S1).

    The table is named ``user`` (dictionary name, S19). ``user`` is a reserved word
    in PostgreSQL, so raw SQL must always quote it: ``public."user"``.
    """

    __tablename__ = "user"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    full_name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text, unique=True)
    role: Mapped[UserRole] = mapped_column(_pg_enum(UserRole, "user_role"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Class(Base):
    """A class owned by one teacher. Dissolving it deletes its data (P0-07 S15)."""

    __tablename__ = "class"

    class_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    teacher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user.user_id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(Text)
    join_code: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[ClassStatus] = mapped_column(_pg_enum(ClassStatus, "class_status"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ClassMember(Base):
    """Composite key ``(class_id, student_id)`` with no surrogate key (S2).

    Removing an enrolled student deletes the row; there is no ``removed`` state.
    """

    __tablename__ = "class_member"
    __table_args__ = (
        # "Set once enrolled": joined_at is present exactly when status is enrolled.
        CheckConstraint(
            "(status = 'enrolled') = (joined_at IS NOT NULL)",
            name="joined_at_matches_status",
        ),
    )

    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("class.class_id", ondelete="CASCADE"), primary_key=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user.user_id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    status: Mapped[MemberStatus] = mapped_column(
        _pg_enum(MemberStatus, "class_member_status")
    )
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Topic(Base):
    __tablename__ = "topic"

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("class.class_id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)


class Concept(Base):
    __tablename__ = "concept"

    concept_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("topic.topic_id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text)


class MaterialStatus(enum.StrEnum):
    processing = "processing"
    ready = "ready"
    failed = "failed"


class LearningMaterial(Base):
    """An uploaded material file (issue #27; candidate schema fields only).

    ``file_path`` is ``<class_id>/<topic_id>/<sha256>/<file name>`` in the private
    ``materials`` storage bucket, so an identical re-upload to the topic is found
    by its path prefix.
    """

    __tablename__ = "learning_material"

    material_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("topic.topic_id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(Text)
    file_path: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[MaterialStatus] = mapped_column(
        _pg_enum(MaterialStatus, "material_status")
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class MaterialChunk(Base):
    """A piece of a material's text and its embedding (issue #28).

    Candidate fields only, plus unique ``(material_id, chunk_index)`` (user
    decision, 9 Dec 2026). ``embedding`` is ``extensions.vector(2048)``: the
    approved space ``nvidia/nemotron-3.5-embed-1b:free`` (P0-07 S3a), with no
    index for the pilot.
    """

    __tablename__ = "material_chunk"
    __table_args__ = (
        UniqueConstraint("material_id", "chunk_index"),
        CheckConstraint("chunk_index >= 0", name="chunk_index_not_negative"),
    )

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    material_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learning_material.material_id", ondelete="CASCADE")
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    chunk_text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSION))


class LearningSession(Base):
    """Teacher-controlled class session. Tutoring sessions are separate (S9).

    The number of concurrently active sessions per topic and repeated end handling
    are not decided here (#24), so no uniqueness rule is applied.
    """

    __tablename__ = "learning_session"
    __table_args__ = (
        # "Set on end": ended_at is present exactly when status is ended.
        CheckConstraint(
            "(status = 'ended') = (ended_at IS NOT NULL)",
            name="ended_at_matches_status",
        ),
        CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="ended_after_start",
        ),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("topic.topic_id", ondelete="CASCADE"), index=True
    )
    status: Mapped[SessionStatus] = mapped_column(
        _pg_enum(SessionStatus, "learning_session_status")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Workflow infrastructure (issue #17) -------------------------------------


class JobStatus(enum.StrEnum):
    # Job states named in P0-02 section 7 (approved with Q01, 9 Nov 2026).
    pending = "pending"
    running = "running"
    paused_for_review = "paused_for_review"
    failed = "failed"
    completed = "completed"
    # Stopped by its requester or the class teacher (user decision for #19,
    # 9 Dec 2026). Never run again.
    cancelled = "cancelled"


class ReviewerRole(enum.StrEnum):
    teacher = "teacher"  # the class teacher (recommendations, groups, quizzes)
    learner = "learner"  # the learner (personal tutor board changes, P0-05 PT1)


class ReviewStatus(enum.StrEnum):
    pending = "pending"
    decided = "decided"


class Job(Base):
    """One workflow run (S16, approved in P0-07 S7/S10). ``job_id`` is also the
    LangGraph thread ID, so the run's checkpoints are keyed by it.

    ``idempotency_key`` is a hash of the event type, the actor and the client's
    key (P0-09 C2), so a repeated event finds the existing run.

    Background execution (#19, user decisions of 9 Dec 2026, beyond S16):

    - ``requested_by`` and ``class_id`` say who may see, cancel or retry the job:
      the requester and the class teacher.
    - ``payload`` is the event the job runs (never returned by the API).
    - ``run_after`` delays an automatic retry; ``last_error_code`` is the safe
      code of the latest failure.
    - The worker holds ``lease_expires_at`` while it runs the job; an expired
      lease means the worker stopped, and another one continues the job.
    """

    __tablename__ = "job"
    __table_args__ = (
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        Index("ix_job_due", "status", "run_after"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[JobStatus] = mapped_column(_pg_enum(JobStatus, "job_status"))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str] = mapped_column(Text, unique=True)
    attempts: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user.user_id", ondelete="RESTRICT"), index=True
    )
    class_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("class.class_id", ondelete="CASCADE"), index=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    run_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(Text)


class WorkflowReview(Base):
    """A workflow paused for a human decision (issue #17, decision 8 Dec 2026).

    The decider is checked against this row: the class teacher for
    ``reviewer_role = teacher``, the named learner for ``learner``. The decision
    and its idempotency key are kept, so a repeated decision has no second effect
    and a decision recorded before a crash can still be applied afterwards.
    """

    __tablename__ = "workflow_review"
    __table_args__ = (
        UniqueConstraint("job_id", "review_key", name="uq_workflow_review_job_id"),
        CheckConstraint(
            "reviewer_role <> 'teacher' OR class_id IS NOT NULL",
            name="teacher_review_has_class",
        ),
        CheckConstraint(
            "reviewer_role <> 'learner' OR learner_id IS NOT NULL",
            name="learner_review_has_learner",
        ),
        CheckConstraint(
            "(status = 'decided') = (decision IS NOT NULL AND decided_by IS NOT NULL "
            "AND decided_at IS NOT NULL AND decision_key IS NOT NULL)",
            name="decision_matches_status",
        ),
    )

    review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.job_id", ondelete="CASCADE"), index=True
    )
    review_key: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    reviewer_role: Mapped[ReviewerRole] = mapped_column(
        _pg_enum(ReviewerRole, "workflow_reviewer_role")
    )
    class_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("class.class_id", ondelete="CASCADE"), index=True
    )
    learner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.user_id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[ReviewStatus] = mapped_column(
        _pg_enum(ReviewStatus, "workflow_review_status")
    )
    decision: Mapped[str | None] = mapped_column(Text)
    decision_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    decision_key: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.user_id", ondelete="RESTRICT")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- Tutoring (issue #30) --------------------------------------------------------


class QuizDifficulty(enum.StrEnum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class MessageRole(enum.StrEnum):
    student = "student"
    tutor = "tutor"


class LearnerContext(Base):
    """Per student, topic and class (P0-02 Q01 A3). #30 creates it with the
    candidate tutoring fields; other agents add theirs in their own issues."""

    __tablename__ = "learner_context"
    __table_args__ = (
        UniqueConstraint("student_id", "topic_id", "class_id"),
        CheckConstraint("explanation_level BETWEEN 1 AND 3", name="level_range"),
    )

    context_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user.user_id", ondelete="CASCADE")
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("topic.topic_id", ondelete="CASCADE")
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("class.class_id", ondelete="CASCADE")
    )
    quiz_difficulty: Mapped[QuizDifficulty] = mapped_column(
        _pg_enum(QuizDifficulty, "quiz_difficulty"), server_default="easy"
    )
    explanation_level: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    tutoring_summary: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TutoringSession(Base):
    """A learner's tutoring session (P0-08 S9), optionally inside a class
    session. ``level`` and ``correct_streak`` carry the P0-05 F rules."""

    __tablename__ = "tutoring_session"
    __table_args__ = (
        CheckConstraint("level BETWEEN 1 AND 3", name="level_range"),
        CheckConstraint("correct_streak BETWEEN 0 AND 1", name="streak_range"),
    )

    tutoring_session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    context_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learner_context.context_id", ondelete="CASCADE"), index=True
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("topic.topic_id", ondelete="CASCADE")
    )
    class_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("learning_session.session_id", ondelete="SET NULL")
    )
    level: Mapped[int] = mapped_column(SmallInteger)
    correct_streak: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TutoringInteraction(Base):
    """One explanation with its multiple-choice check question. ``check_answer``
    is the correct option and is never returned before the student answers."""

    __tablename__ = "tutoring_interaction"
    __table_args__ = (
        CheckConstraint("explanation_level BETWEEN 1 AND 3", name="level_range"),
    )

    interaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    context_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learner_context.context_id", ondelete="CASCADE")
    )
    tutoring_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tutoring_session.tutoring_session_id", ondelete="CASCADE"),
        index=True,
    )
    concept_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("concept.concept_id", ondelete="SET NULL")
    )
    explanation_level: Mapped[int] = mapped_column(SmallInteger)
    repeated_confusion: Mapped[bool] = mapped_column(Boolean)
    check_question: Mapped[dict[str, Any]] = mapped_column(JSONB)
    check_answer: Mapped[int] = mapped_column(SmallInteger)
    check_selected: Mapped[int | None] = mapped_column(SmallInteger)
    check_correct: Mapped[bool | None] = mapped_column(Boolean)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TutoringMessage(Base):
    __tablename__ = "tutoring_message"

    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    tutoring_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tutoring_session.tutoring_session_id", ondelete="CASCADE"),
        index=True,
    )
    role: Mapped[MessageRole] = mapped_column(
        _pg_enum(MessageRole, "tutoring_message_role")
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    normalized_question: Mapped[str | None] = mapped_column(Text)
    interaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tutoring_interaction.interaction_id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TutoringFlag(Base):
    """'The material does not cover this' for the class teacher (P0-05 G)."""

    __tablename__ = "tutoring_flag"

    flag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=GENERATED_UUID
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("class.class_id", ondelete="CASCADE"), index=True
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("topic.topic_id", ondelete="CASCADE")
    )
    tutoring_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tutoring_session.tutoring_session_id", ondelete="CASCADE")
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user.user_id", ondelete="CASCADE")
    )
    question: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
