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

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

GENERATED_UUID = text("gen_random_uuid()")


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
