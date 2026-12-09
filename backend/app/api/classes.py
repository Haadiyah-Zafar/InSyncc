"""Classes, invitations and membership (issue #23).

Approved rules:

- **Teachers** are seeded accounts (P0-03 A1). A teacher owns the classes they
  create; only that teacher may change a class or its membership.
- **Enrollment** is P0-03 B3 (approved 7 Nov 2026): the teacher invites a
  student by email, and the student accepts or declines. ``pending`` is an open
  invitation; a declined invitation is kept as ``declined``. Removing an
  enrolled student deletes the membership and ends access at once (P0-03 E).
- **User decisions for #23 (9 Dec 2026):** only an existing student account can
  be invited (an unknown email is refused); a declined student may be invited
  again; archiving needs the class name typed again, and an archived class is
  read-only for everyone who could read it before.
- **Access** follows ``app.auth.access`` (the #16 RLS rules): a class someone
  has no relation to is 404; a class they can see but not act on is 403.

The class's ``join_code`` column (S2) is not used by the approved B3 flow; it is
filled with a random value and never returned.
"""

import secrets
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.idempotency import IdempotencyKey, record_id
from app.auth.access import ClassAccess, ClassReader, ClassRelation, ClassTeacher
from app.auth.dependencies import CurrentUser, TeacherUser
from app.db.models import (
    Class,
    ClassMember,
    ClassStatus,
    MemberStatus,
    User,
    UserRole,
)
from app.db.session import get_db_session
from app.errors import AppError

router = APIRouter(tags=["classes"])

DbSession = Annotated[Session, Depends(get_db_session)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]

CLASS_ARCHIVED = AppError(
    409, "class_archived", "This class is archived and can no longer be changed."
)


# --- Response and request models ---------------------------------------------


class ClassOut(BaseModel):
    class_id: UUID
    name: str
    status: ClassStatus
    teacher_name: str
    # The caller's relation: their own class, enrolled, or invited.
    relation: Literal["teacher", "enrolled", "invited"]
    created_at: datetime


class ClassCreate(BaseModel):
    name: Name


class ClassUpdate(BaseModel):
    name: Name


class ArchiveRequest(BaseModel):
    # The class name typed again (user decision, 9 Dec 2026).
    confirm_name: str = Field(max_length=200)


class MemberOut(BaseModel):
    student_id: UUID
    full_name: str
    email: str
    status: MemberStatus
    joined_at: datetime | None


class InviteRequest(BaseModel):
    email: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=320)
    ]


class InvitationOut(BaseModel):
    class_id: UUID
    class_name: str
    teacher_name: str


# --- Helpers ---------------------------------------------------------------


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _class_out(db: Session, cls: Class, relation: ClassRelation) -> ClassOut:
    teacher_name = db.scalar(
        select(User.full_name).where(User.user_id == cls.teacher_id)
    )
    return ClassOut(
        class_id=cls.class_id,
        name=cls.name,
        status=cls.status,
        teacher_name=teacher_name or "",
        relation=relation.value,  # type: ignore[arg-type]
        created_at=cls.created_at,
    )


def _class(db: Session, access: ClassAccess, *, lock: bool = False) -> Class:
    cls = db.get(Class, access.class_id, with_for_update=lock)
    assert cls is not None  # the access check found it
    return cls


def _writable(db: Session, access: ClassAccess) -> Class:
    cls = _class(db, access, lock=True)
    if cls.status is ClassStatus.archived:
        raise CLASS_ARCHIVED
    return cls


def _member_out(db: Session, member: ClassMember) -> MemberOut:
    user = db.get(User, member.student_id)
    assert user is not None
    return MemberOut(
        student_id=member.student_id,
        full_name=user.full_name,
        email=user.email,
        status=member.status,
        joined_at=member.joined_at,
    )


# --- Classes -----------------------------------------------------------------


@router.post("/classes", response_model=ClassOut, status_code=201)
def create_class(
    body: ClassCreate,
    teacher: TeacherUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> ClassOut:
    class_id = record_id("class", teacher.user_id, idempotency_key)
    created = db.scalar(
        insert(Class)
        .values(
            class_id=class_id,
            teacher_id=teacher.user_id,
            name=body.name,
            join_code=secrets.token_urlsafe(12),
            status=ClassStatus.active,
        )
        .on_conflict_do_nothing(index_elements=[Class.class_id])
        .returning(Class.class_id)
    )
    db.commit()
    cls = db.get(Class, class_id)
    assert cls is not None
    if created is None:
        if cls.name != body.name:
            raise AppError(
                409,
                "idempotency_key_reused",
                "This request key was already used for a different request.",
            )
        response.status_code = 200  # the class this key already created
    _no_store(response)
    return _class_out(db, cls, ClassRelation.TEACHER)


@router.get("/classes", response_model=list[ClassOut])
def list_classes(
    user: CurrentUser, db: DbSession, response: Response
) -> list[ClassOut]:
    """The teacher's own classes, or the student's enrolled and invited ones
    (declined invitations are not listed). Archived classes are included."""
    _no_store(response)
    if user.is_teacher:
        classes = db.scalars(
            select(Class)
            .where(Class.teacher_id == user.user_id)
            .order_by(Class.created_at.desc(), Class.class_id)
        ).all()
        return [_class_out(db, cls, ClassRelation.TEACHER) for cls in classes]
    rows = db.execute(
        select(Class, ClassMember.status)
        .join(ClassMember, ClassMember.class_id == Class.class_id)
        .where(
            ClassMember.student_id == user.user_id,
            ClassMember.status.in_((MemberStatus.enrolled, MemberStatus.pending)),
        )
        .order_by(Class.created_at.desc(), Class.class_id)
    ).all()
    return [
        _class_out(
            db,
            cls,
            ClassRelation.ENROLLED
            if status is MemberStatus.enrolled
            else ClassRelation.INVITED,
        )
        for cls, status in rows
    ]


@router.get("/classes/{class_id}", response_model=ClassOut)
def read_class(access: ClassReader, db: DbSession, response: Response) -> ClassOut:
    _no_store(response)
    return _class_out(db, _class(db, access), access.relation)


@router.patch("/classes/{class_id}", response_model=ClassOut)
def rename_class(
    body: ClassUpdate,
    access: ClassTeacher,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> ClassOut:
    cls = _writable(db, access)
    cls.name = body.name
    db.commit()
    _no_store(response)
    return _class_out(db, cls, access.relation)


@router.post("/classes/{class_id}/archive", response_model=ClassOut)
def archive_class(
    body: ArchiveRequest,
    access: ClassTeacher,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> ClassOut:
    """Archive after the class name is typed again. Every record is kept; the
    class becomes read-only. Archiving an archived class changes nothing."""
    cls = _class(db, access, lock=True)
    if cls.status is ClassStatus.active:
        if body.confirm_name.strip() != cls.name:
            raise AppError(
                422,
                "archive_not_confirmed",
                "Type the class name exactly to archive it.",
            )
        cls.status = ClassStatus.archived
    db.commit()
    _no_store(response)
    return _class_out(db, cls, access.relation)


# --- Membership (teacher) ----------------------------------------------------


@router.get("/classes/{class_id}/members", response_model=list[MemberOut])
def list_members(
    access: ClassTeacher, db: DbSession, response: Response
) -> list[MemberOut]:
    """Invited, enrolled and declined students. Teacher only: students do not
    see their classmates' names or emails."""
    _no_store(response)
    members = db.scalars(
        select(ClassMember)
        .join(User, User.user_id == ClassMember.student_id)
        .where(ClassMember.class_id == access.class_id)
        .order_by(User.full_name, User.user_id)
    ).all()
    return [_member_out(db, member) for member in members]


@router.post("/classes/{class_id}/invitations", response_model=MemberOut)
def invite_student(
    body: InviteRequest,
    access: ClassTeacher,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> MemberOut:
    """Invite an existing student account by email (P0-03 B3).

    A repeat for an invited or enrolled student changes nothing; a student who
    declined is invited again."""
    _writable(db, access)
    student = db.scalar(
        select(User).where(
            func.lower(User.email) == body.email.lower(),
            User.role == UserRole.student,
        )
    )
    if student is None:
        raise AppError(
            404, "student_not_found", "No student account uses this email address."
        )
    member = db.get(
        ClassMember, (access.class_id, student.user_id), with_for_update=True
    )
    if member is None:
        member = ClassMember(
            class_id=access.class_id,
            student_id=student.user_id,
            status=MemberStatus.pending,
            joined_at=None,
        )
        db.add(member)
        response.status_code = 201
    elif member.status is MemberStatus.declined:
        member.status = MemberStatus.pending
        response.status_code = 201
    db.commit()
    _no_store(response)
    return _member_out(db, member)


@router.delete("/classes/{class_id}/members/{student_id}", status_code=204)
def remove_member(
    student_id: UUID,
    access: ClassTeacher,
    db: DbSession,
    idempotency_key: IdempotencyKey,
) -> Response:
    """Withdraw an invitation or remove an enrolled student. Access ends at once.
    A declined invitation is kept as a record (P0-03 B3) and cannot be removed.
    Removing someone already removed changes nothing."""
    _writable(db, access)
    member = db.get(ClassMember, (access.class_id, student_id), with_for_update=True)
    if member is not None:
        if member.status is MemberStatus.declined:
            raise AppError(
                409,
                "invitation_declined",
                "A declined invitation is kept as a record and cannot be removed.",
            )
        db.delete(member)
    db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


# --- Invitations (student) ---------------------------------------------------


@router.get("/invitations", response_model=list[InvitationOut])
def my_invitations(
    user: CurrentUser, db: DbSession, response: Response
) -> list[InvitationOut]:
    """The caller's open invitations."""
    _no_store(response)
    rows = db.execute(
        select(Class, User.full_name)
        .join(ClassMember, ClassMember.class_id == Class.class_id)
        .join(User, User.user_id == Class.teacher_id)
        .where(
            ClassMember.student_id == user.user_id,
            ClassMember.status == MemberStatus.pending,
        )
        .order_by(Class.created_at.desc(), Class.class_id)
    ).all()
    return [
        InvitationOut(class_id=cls.class_id, class_name=cls.name, teacher_name=name)
        for cls, name in rows
    ]


def _own_invitation(db: Session, user_id: UUID, class_id: UUID) -> ClassMember:
    member = db.get(ClassMember, (class_id, user_id), with_for_update=True)
    if member is None:
        raise AppError(404, "invitation_not_found", "Invitation not found.")
    cls = db.get(Class, class_id)
    assert cls is not None
    if cls.status is ClassStatus.archived:
        raise CLASS_ARCHIVED
    return member


@router.post("/classes/{class_id}/invitation/accept", response_model=ClassOut)
def accept_invitation(
    class_id: UUID,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> ClassOut:
    member = _own_invitation(db, user.user_id, class_id)
    if member.status is MemberStatus.declined:
        raise AppError(
            409,
            "invitation_declined",
            "You declined this invitation. Ask the teacher to invite you again.",
        )
    if member.status is MemberStatus.pending:
        member.status = MemberStatus.enrolled
        member.joined_at = datetime.now(UTC)
    db.commit()
    _no_store(response)
    cls = db.get(Class, class_id)
    assert cls is not None
    return _class_out(db, cls, ClassRelation.ENROLLED)


@router.post("/classes/{class_id}/invitation/decline", status_code=204)
def decline_invitation(
    class_id: UUID,
    user: CurrentUser,
    db: DbSession,
    idempotency_key: IdempotencyKey,
) -> Response:
    member = _own_invitation(db, user.user_id, class_id)
    if member.status is MemberStatus.enrolled:
        raise AppError(409, "already_enrolled", "You have already joined this class.")
    member.status = MemberStatus.declined
    db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
