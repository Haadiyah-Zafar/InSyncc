"""Topics and concepts of a class (issue #23).

A topic belongs to one class; a concept belongs to one topic. They stay
distinct resources (#23 acceptance; P0-02 keys learner state by topic, and
evidence names concepts). The class teacher manages them; enrolled students
read them. An invitee gets 403 ``not_enrolled``, anyone else 404, as for the
class itself (#21). Nothing can be added or renamed in an archived class.

Names are trimmed, 1-200 characters, and unique within their parent ignoring
case, so a teacher cannot create two "Loops" topics in one class. Deleting a
topic or concept is not offered: learner records and materials will refer to
them, and no deletion rule is approved.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.classes import CLASS_ARCHIVED, Name
from app.api.idempotency import IdempotencyKey, record_id
from app.auth.access import (
    ClassContentReader,
    ClassRelation,
    ClassTeacher,
    can_read_class,
    can_read_class_content,
    class_relation,
)
from app.auth.dependencies import CurrentUser, Principal
from app.db.models import Class, ClassStatus, Concept, Topic
from app.db.session import get_db_session
from app.errors import AppError

router = APIRouter(tags=["topics"])

DbSession = Annotated[Session, Depends(get_db_session)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]

KEY_REUSED = AppError(
    409,
    "idempotency_key_reused",
    "This request key was already used for a different request.",
)


class TopicOut(BaseModel):
    topic_id: UUID
    class_id: UUID
    name: str
    description: str | None


class TopicCreate(BaseModel):
    name: Name
    description: Description | None = None


class TopicUpdate(BaseModel):
    name: Name | None = None
    description: Description | None = None


class ConceptOut(BaseModel):
    concept_id: UUID
    topic_id: UUID
    name: str


class ConceptCreate(BaseModel):
    name: Name


class ConceptUpdate(BaseModel):
    name: Name


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _topic_out(topic: Topic) -> TopicOut:
    return TopicOut(
        topic_id=topic.topic_id,
        class_id=topic.class_id,
        name=topic.name,
        description=topic.description or None,
    )


def _concept_out(concept: Concept) -> ConceptOut:
    return ConceptOut(
        concept_id=concept.concept_id, topic_id=concept.topic_id, name=concept.name
    )


def _ensure_active(db: Session, class_id: UUID) -> None:
    cls = db.get(Class, class_id, with_for_update=True)
    assert cls is not None
    if cls.status is ClassStatus.archived:
        raise CLASS_ARCHIVED


def _topic_for(db: Session, user: Principal, topic_id: UUID, *, write: bool) -> Topic:
    """The topic, if the caller may read it (or change it, with ``write``)."""
    topic = db.get(Topic, topic_id)
    not_found = AppError(404, "topic_not_found", "Topic not found.")
    if topic is None:
        raise not_found
    relation = class_relation(db, user, topic.class_id)
    if not can_read_class(relation):
        raise not_found
    if write and relation is not ClassRelation.TEACHER:
        raise AppError(403, "teacher_only", "Only the class teacher can do this.")
    if not can_read_class_content(relation):
        raise AppError(
            403, "not_enrolled", "Accept the class invitation to see its content."
        )
    return topic


def _concept_for(db: Session, user: Principal, concept_id: UUID) -> Concept:
    concept = db.get(Concept, concept_id)
    if concept is None:
        raise AppError(404, "concept_not_found", "Concept not found.")
    try:
        _topic_for(db, user, concept.topic_id, write=True)
    except AppError as error:
        if error.code == "topic_not_found":
            raise AppError(404, "concept_not_found", "Concept not found.") from None
        raise
    return concept


def _name_taken(db: Session, model, parent, parent_id: UUID, name: str, own_id=None):
    query = select(func.count()).where(
        parent == parent_id, func.lower(model.name) == name.lower()
    )
    if own_id is not None:
        query = query.where(model.__mapper__.primary_key[0] != own_id)
    return db.scalar(query) > 0


# --- Topics --------------------------------------------------------------------


@router.get("/classes/{class_id}/topics", response_model=list[TopicOut])
def list_topics(
    access: ClassContentReader, db: DbSession, response: Response
) -> list[TopicOut]:
    """The class's topics by name; an empty list when there are none."""
    _no_store(response)
    topics = db.scalars(
        select(Topic)
        .where(Topic.class_id == access.class_id)
        .order_by(func.lower(Topic.name), Topic.topic_id)
    ).all()
    return [_topic_out(topic) for topic in topics]


@router.post("/classes/{class_id}/topics", response_model=TopicOut, status_code=201)
def create_topic(
    body: TopicCreate,
    access: ClassTeacher,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> TopicOut:
    _ensure_active(db, access.class_id)
    topic_id = record_id("topic", access.user.user_id, idempotency_key)
    existing = db.get(Topic, topic_id)
    if existing is not None:
        if (existing.class_id, existing.name) != (access.class_id, body.name):
            raise KEY_REUSED
        response.status_code = 200
        _no_store(response)
        return _topic_out(existing)
    if _name_taken(db, Topic, Topic.class_id, access.class_id, body.name):
        raise AppError(
            409, "topic_exists", "This class already has a topic with this name."
        )
    db.execute(
        insert(Topic)
        .values(
            topic_id=topic_id,
            class_id=access.class_id,
            name=body.name,
            description=body.description or None,
        )
        .on_conflict_do_nothing(index_elements=[Topic.topic_id])
    )
    db.commit()
    topic = db.get(Topic, topic_id)
    assert topic is not None
    _no_store(response)
    return _topic_out(topic)


@router.get("/topics/{topic_id}", response_model=TopicOut)
def read_topic(
    topic_id: UUID, user: CurrentUser, db: DbSession, response: Response
) -> TopicOut:
    _no_store(response)
    return _topic_out(_topic_for(db, user, topic_id, write=False))


@router.patch("/topics/{topic_id}", response_model=TopicOut)
def update_topic(
    topic_id: UUID,
    body: TopicUpdate,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> TopicOut:
    topic = _topic_for(db, user, topic_id, write=True)
    _ensure_active(db, topic.class_id)
    if body.name is not None:
        if _name_taken(db, Topic, Topic.class_id, topic.class_id, body.name, topic_id):
            raise AppError(
                409, "topic_exists", "This class already has a topic with this name."
            )
        topic.name = body.name
    if "description" in body.model_fields_set:
        topic.description = body.description or None
    db.commit()
    _no_store(response)
    return _topic_out(topic)


# --- Concepts ------------------------------------------------------------------


@router.get("/topics/{topic_id}/concepts", response_model=list[ConceptOut])
def list_concepts(
    topic_id: UUID, user: CurrentUser, db: DbSession, response: Response
) -> list[ConceptOut]:
    """The topic's concepts by name; an empty list when there are none."""
    _topic_for(db, user, topic_id, write=False)
    _no_store(response)
    concepts = db.scalars(
        select(Concept)
        .where(Concept.topic_id == topic_id)
        .order_by(func.lower(Concept.name), Concept.concept_id)
    ).all()
    return [_concept_out(concept) for concept in concepts]


@router.post("/topics/{topic_id}/concepts", response_model=ConceptOut, status_code=201)
def create_concept(
    topic_id: UUID,
    body: ConceptCreate,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> ConceptOut:
    topic = _topic_for(db, user, topic_id, write=True)
    _ensure_active(db, topic.class_id)
    concept_id = record_id("concept", user.user_id, idempotency_key)
    existing = db.get(Concept, concept_id)
    if existing is not None:
        if (existing.topic_id, existing.name) != (topic_id, body.name):
            raise KEY_REUSED
        response.status_code = 200
        _no_store(response)
        return _concept_out(existing)
    if _name_taken(db, Concept, Concept.topic_id, topic_id, body.name):
        raise AppError(
            409, "concept_exists", "This topic already has a concept with this name."
        )
    db.execute(
        insert(Concept)
        .values(concept_id=concept_id, topic_id=topic_id, name=body.name)
        .on_conflict_do_nothing(index_elements=[Concept.concept_id])
    )
    db.commit()
    concept = db.get(Concept, concept_id)
    assert concept is not None
    _no_store(response)
    return _concept_out(concept)


@router.patch("/concepts/{concept_id}", response_model=ConceptOut)
def rename_concept(
    concept_id: UUID,
    body: ConceptUpdate,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> ConceptOut:
    concept = _concept_for(db, user, concept_id)
    topic = db.get(Topic, concept.topic_id)
    assert topic is not None
    _ensure_active(db, topic.class_id)
    if _name_taken(
        db, Concept, Concept.topic_id, concept.topic_id, body.name, concept_id
    ):
        raise AppError(
            409, "concept_exists", "This topic already has a concept with this name."
        )
    concept.name = body.name
    db.commit()
    _no_store(response)
    return _concept_out(concept)
