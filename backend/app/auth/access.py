"""Reusable class permission checks, matching the #16 row-level security.

P0-03 Decision D2: FastAPI is the main check and RLS the second layer. The
backend's own database connection bypasses RLS, so these checks must give the
same answers as the policies in ``0002_core_access_policies`` (tests compare the
two for every user and class):

- **class row** (name, status, invitation): the owning teacher, or a student
  with a ``pending`` or ``enrolled`` membership (``is_class_invitee_or_member``).
- **class content** (topics, concepts, sessions, and later materials): the
  owning teacher or an ``enrolled`` student (``can_read_class_content``).
- **teacher actions**: the owning teacher only (``is_class_teacher``).

Membership is read on every request, so removal ends access at once (P0-03 E).
A class the caller has no relation to is reported as not found (404), so its
existence is not revealed. A class they can see, but not act on, is 403.
Group checks arrive with the group tables (P0-06 issues); there are none yet.
"""

import enum
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import CurrentUser, Principal
from app.db.models import Class, ClassMember, MemberStatus
from app.db.session import get_db_session
from app.errors import AppError


class ClassRelation(enum.StrEnum):
    TEACHER = "teacher"  # owns the class
    ENROLLED = "enrolled"
    INVITED = "invited"  # pending invitation (P0-03 B3)
    NONE = "none"  # no relation, declined, or another teacher's class


def class_relation(db: Session, user: Principal, class_id: UUID) -> ClassRelation:
    teacher_id = db.scalar(select(Class.teacher_id).where(Class.class_id == class_id))
    if teacher_id is None:
        return ClassRelation.NONE
    if teacher_id == user.user_id:
        return ClassRelation.TEACHER
    status = db.scalar(
        select(ClassMember.status).where(
            ClassMember.class_id == class_id, ClassMember.student_id == user.user_id
        )
    )
    if status is MemberStatus.enrolled:
        return ClassRelation.ENROLLED
    if status is MemberStatus.pending:
        return ClassRelation.INVITED
    return ClassRelation.NONE


def can_read_class(relation: ClassRelation) -> bool:
    return relation is not ClassRelation.NONE


def can_read_class_content(relation: ClassRelation) -> bool:
    return relation in (ClassRelation.TEACHER, ClassRelation.ENROLLED)


def can_teach_class(relation: ClassRelation) -> bool:
    return relation is ClassRelation.TEACHER


CLASS_NOT_FOUND = AppError(404, "class_not_found", "Class not found.")


@dataclass(frozen=True)
class ClassAccess:
    class_id: UUID
    user: Principal
    relation: ClassRelation


def _access(db: Session, user: Principal, class_id: UUID) -> ClassAccess:
    relation = class_relation(db, user, class_id)
    if not can_read_class(relation):
        raise CLASS_NOT_FOUND
    return ClassAccess(class_id, user, relation)


def class_reader(
    class_id: UUID,
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db_session)],
) -> ClassAccess:
    """Path parameter ``class_id``: teacher, enrolled student or invitee."""
    return _access(db, user, class_id)


def class_content_reader(
    class_id: UUID,
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db_session)],
) -> ClassAccess:
    """Path parameter ``class_id``: the owning teacher or an enrolled student."""
    access = _access(db, user, class_id)
    if not can_read_class_content(access.relation):
        raise AppError(
            403, "not_enrolled", "Accept the class invitation to see its content."
        )
    return access


def class_teacher(
    class_id: UUID,
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db_session)],
) -> ClassAccess:
    """Path parameter ``class_id``: only the teacher who owns the class."""
    access = _access(db, user, class_id)
    if not can_teach_class(access.relation):
        raise AppError(403, "teacher_only", "Only the class teacher can do this.")
    return access


ClassReader = Annotated[ClassAccess, Depends(class_reader)]
ClassContentReader = Annotated[ClassAccess, Depends(class_content_reader)]
ClassTeacher = Annotated[ClassAccess, Depends(class_teacher)]
