"""Storing an uploaded material (issue #27), shared by the API and the demo seed.

The caller has already checked that the user is the class teacher and the class
is active. This module checks the file, stores it, records the material as
``processing`` and builds its ingestion event; the caller submits the event.

- An identical file already in the topic is returned as is (decision 9 Dec 2026:
  same file, same material). The topic row lock serializes uploads to a topic.
- The file goes to Storage before the row is committed, so a material never
  points at a file that was not stored.
"""

import uuid
from dataclasses import dataclass

from agents.core.router import Event
from agents.materials import EVENT
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import LearningMaterial, MaterialStatus, Topic
from app.services.material_files import check_file, default_title
from app.services.material_storage import MaterialStorage


class KeyReused(RuntimeError):
    """The material ID chosen by the request key already belongs to another file."""


class ConcurrentUpload(RuntimeError):
    """The same file was stored for this topic by a concurrent request."""


@dataclass(frozen=True)
class StoredMaterial:
    material: LearningMaterial
    created: bool


def store_material(
    db: Session,
    storage: MaterialStorage,
    topic: Topic,
    *,
    material_id: uuid.UUID,
    file_name: str | None,
    content: bytes,
    title: str | None = None,
) -> StoredMaterial:
    """Raises ``RejectedFile`` (bad file), ``StorageUnavailable``,
    ``KeyReused`` or ``ConcurrentUpload``."""
    checked = check_file(file_name, content)
    db.execute(
        select(Topic.topic_id).where(Topic.topic_id == topic.topic_id).with_for_update()
    )
    prefix = f"{topic.class_id}/{topic.topic_id}/{checked.sha256}/"
    existing = db.scalars(
        select(LearningMaterial).where(
            LearningMaterial.topic_id == topic.topic_id,
            LearningMaterial.file_path.startswith(prefix, autoescape=True),
        )
    ).first()
    if existing is not None:
        return StoredMaterial(existing, created=False)
    if db.get(LearningMaterial, material_id) is not None:
        raise KeyReused(str(material_id))

    path = prefix + checked.file_name
    storage.upload(path, content, checked.content_type)
    material = LearningMaterial(
        material_id=material_id,
        topic_id=topic.topic_id,
        title=(title or "").strip()[:200] or default_title(checked.file_name),
        file_path=path,
        status=MaterialStatus.processing,
    )
    db.add(material)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConcurrentUpload(path) from None
    db.refresh(material)
    return StoredMaterial(material, created=True)


def ingestion_event(
    material: LearningMaterial, topic: Topic, teacher_id: uuid.UUID, key: str
) -> Event:
    return Event(
        type=EVENT,
        source="api",
        idempotency_key=key,
        actor_id=teacher_id,
        class_id=topic.class_id,
        topic_id=topic.topic_id,
        payload={"material_id": str(material.material_id)},
    )
