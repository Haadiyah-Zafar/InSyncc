"""Learning-material upload and access (issue #27).

Approved: Supabase Storage (P0-07 S4); PDF, DOCX, Markdown and TXT up to 10 MB
(S5); the class teacher uploads, and the teacher and enrolled students read
class materials (P0-03 matrix). User decisions of 9 Dec 2026: only the
candidate-schema fields; an identical file uploaded again to the same topic is
the same material; to change a material the teacher deletes it and uploads the
new file; the teacher and enrolled students may download originals through a
short-lived private link.

- Upload stores the file at ``<class>/<topic>/<sha256>/<file name>``, records the
  material as ``processing`` and submits a ``material.uploaded`` job for the
  background worker (#19). The job's code says why processing failed.
- Access follows topics (#23): no relation is 404, an invitee 403
  ``not_enrolled``, a student trying to change something 403 ``teacher_only``.
  Nothing can be uploaded to or deleted from an archived class.
- Every change needs an ``Idempotency-Key`` (P0-09 C2).
"""

import logging
import uuid
from datetime import datetime
from typing import Annotated, Literal

from agents.core import jobs
from agents.materials import WORKFLOW
from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.classes import CLASS_ARCHIVED
from app.api.idempotency import IdempotencyKey, record_id
from app.api.topics import topic_for
from app.auth.access import ClassRelation, class_relation
from app.auth.dependencies import CurrentUser, Principal
from app.db.models import (
    Class,
    ClassStatus,
    Job,
    JobStatus,
    LearningMaterial,
    MaterialStatus,
    Topic,
)
from app.db.session import get_db_session
from app.errors import AppError
from app.services.material_files import RejectedFile
from app.services.material_storage import (
    MAX_BYTES,
    MaterialStorage,
    ObjectMissing,
    StorageUnavailable,
)
from app.services.material_upload import (
    ConcurrentUpload,
    KeyReused,
    ingestion_event,
    store_material,
)

logger = logging.getLogger("insync.materials")

router = APIRouter(tags=["materials"])

DbSession = Annotated[Session, Depends(get_db_session)]

FILE_TYPES = {
    "pdf": "pdf",
    "docx": "docx",
    "md": "markdown",
    "markdown": "markdown",
    "txt": "text",
}

STORAGE_DOWN = AppError(
    503,
    "storage_unavailable",
    "File storage is not available right now. Please try again shortly.",
)


class MaterialOut(BaseModel):
    material_id: uuid.UUID
    topic_id: uuid.UUID
    title: str
    status: MaterialStatus
    file_name: str
    file_type: Literal["pdf", "docx", "markdown", "text"]
    uploaded_at: datetime
    # Teacher only: the processing job and the safe code of its latest failure.
    job_id: uuid.UUID | None = None
    processing_error: str | None = None


class DownloadLink(BaseModel):
    url: str
    expires_in: int


# --- Helpers ---------------------------------------------------------------


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _storage(request: Request) -> MaterialStorage:
    storage = getattr(request.app.state, "material_storage", None)
    if storage is None:
        raise STORAGE_DOWN
    return storage


def _file_name(material: LearningMaterial) -> str:
    return material.file_path.rsplit("/", 1)[-1]


def _latest_job(db: Session, material_id: uuid.UUID) -> Job | None:
    return db.scalars(
        select(Job)
        .where(
            Job.kind == WORKFLOW,
            Job.payload["payload"]["material_id"].astext == str(material_id),
        )
        .order_by(Job.created_at.desc())
        .limit(1)
    ).first()


def _out(db: Session, material: LearningMaterial, *, teacher: bool) -> MaterialOut:
    name = _file_name(material)
    extension = name.rpartition(".")[2].lower()
    out = MaterialOut(
        material_id=material.material_id,
        topic_id=material.topic_id,
        title=material.title,
        status=material.status,
        file_name=name,
        file_type=FILE_TYPES.get(extension, "text"),  # type: ignore[arg-type]
        uploaded_at=material.uploaded_at,
    )
    if teacher:
        job = _latest_job(db, material.material_id)
        if job is not None:
            out.job_id = job.job_id
            if material.status is MaterialStatus.failed:
                out.processing_error = job.last_error_code or "not_queued"
        elif material.status is MaterialStatus.failed:
            out.processing_error = "not_queued"
    return out


def _is_teacher(db: Session, user: Principal, topic: Topic) -> bool:
    return class_relation(db, user, topic.class_id) is ClassRelation.TEACHER


def _ensure_active(db: Session, class_id: uuid.UUID) -> None:
    cls = db.get(Class, class_id, with_for_update=True)
    assert cls is not None
    if cls.status is ClassStatus.archived:
        raise CLASS_ARCHIVED


def _material_for(
    db: Session, user: Principal, material_id: uuid.UUID, *, write: bool
) -> tuple[LearningMaterial, Topic]:
    material = db.get(LearningMaterial, material_id)
    if material is None:
        raise AppError(404, "material_not_found", "Material not found.")
    try:
        topic = topic_for(db, user, material.topic_id, write=write)
    except AppError as error:
        if error.code == "topic_not_found":
            raise AppError(404, "material_not_found", "Material not found.") from None
        raise
    return material, topic


def _submit_ingestion(
    request: Request,
    db: Session,
    material: LearningMaterial,
    topic: Topic,
    teacher: Principal,
    key: str,
) -> None:
    """Queue processing. If the queue is unavailable the material is marked
    ``failed`` (``not_queued``) so the teacher can retry it."""
    runtime = getattr(request.app.state, "workflows", None)
    try:
        if runtime is None:
            raise RuntimeError("no workflow runtime")
        runtime.router.submit(ingestion_event(material, topic, teacher.user_id, key))
    except Exception as error:
        logger.warning(
            "material_not_queued material_id=%s error=%s",
            material.material_id,
            type(error).__name__,
        )
        material.status = MaterialStatus.failed
        db.commit()


# --- Endpoints -------------------------------------------------------------


@router.post(
    "/topics/{topic_id}/materials", response_model=MaterialOut, status_code=201
)
def upload_material(
    topic_id: uuid.UUID,
    request: Request,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    idempotency_key: IdempotencyKey,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form(max_length=200)] = None,
) -> MaterialOut:
    topic = topic_for(db, user, topic_id, write=True)
    _ensure_active(db, topic.class_id)
    storage = _storage(request)
    _no_store(response)
    try:
        stored = store_material(
            db,
            storage,
            topic,
            material_id=record_id("material", user.user_id, idempotency_key),
            file_name=file.filename,
            content=file.file.read(MAX_BYTES + 1),
            title=title,
        )
    except RejectedFile as rejected:
        status = 413 if rejected.code == "file_too_large" else 422
        raise AppError(status, rejected.code, rejected.message) from None
    except StorageUnavailable as error:
        logger.warning("material_upload_failed reason=%s", error.reason)
        raise STORAGE_DOWN from None
    except KeyReused:
        raise AppError(
            409,
            "idempotency_key_reused",
            "This request key was already used for a different request.",
        ) from None
    except ConcurrentUpload:
        raise AppError(
            409, "material_exists", "This file was just uploaded to this topic."
        ) from None
    if not stored.created:
        response.status_code = 200
        return _out(db, stored.material, teacher=True)
    _submit_ingestion(
        request,
        db,
        stored.material,
        topic,
        user,
        f"material:{stored.material.material_id}",
    )
    return _out(db, stored.material, teacher=True)


@router.get("/topics/{topic_id}/materials", response_model=list[MaterialOut])
def list_materials(
    topic_id: uuid.UUID, user: CurrentUser, db: DbSession, response: Response
) -> list[MaterialOut]:
    """The topic's materials, newest first; ``[]`` when there are none."""
    topic = topic_for(db, user, topic_id, write=False)
    teacher = _is_teacher(db, user, topic)
    _no_store(response)
    materials = db.scalars(
        select(LearningMaterial)
        .where(LearningMaterial.topic_id == topic_id)
        .order_by(LearningMaterial.uploaded_at.desc(), LearningMaterial.material_id)
    ).all()
    return [_out(db, material, teacher=teacher) for material in materials]


@router.get("/materials/{material_id}", response_model=MaterialOut)
def read_material(
    material_id: uuid.UUID, user: CurrentUser, db: DbSession, response: Response
) -> MaterialOut:
    material, topic = _material_for(db, user, material_id, write=False)
    _no_store(response)
    return _out(db, material, teacher=_is_teacher(db, user, topic))


@router.get("/materials/{material_id}/download", response_model=DownloadLink)
def download_material(
    material_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    response: Response,
) -> DownloadLink:
    """A private link to the original file, valid for 5 minutes."""
    material, _ = _material_for(db, user, material_id, write=False)
    storage = _storage(request)
    _no_store(response)
    try:
        link = storage.signed_link(material.file_path, _file_name(material))
    except ObjectMissing:
        raise AppError(
            410, "file_missing", "The original file is no longer available."
        ) from None
    except StorageUnavailable as error:
        logger.warning("material_link_failed reason=%s", error.reason)
        raise STORAGE_DOWN from None
    return DownloadLink(url=link.url, expires_in=link.expires_in)


@router.delete("/materials/{material_id}", status_code=204)
def delete_material(
    material_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    idempotency_key: IdempotencyKey,
) -> Response:
    """Remove the material and its file, so the tutor stops using it. Its
    processing job is cancelled. Deleting a deleted material changes nothing."""
    material = db.get(LearningMaterial, material_id)
    if material is not None:
        material, topic = _material_for(db, user, material_id, write=True)
        _ensure_active(db, topic.class_id)
        storage = _storage(request)
        try:
            storage.delete(material.file_path)
        except StorageUnavailable as error:
            logger.warning("material_delete_failed reason=%s", error.reason)
            raise STORAGE_DOWN from None
        job = _latest_job(db, material_id)
        db.delete(material)
        db.commit()
        if job is not None:
            jobs.cancel(db, job.job_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/materials/{material_id}/retry", response_model=MaterialOut)
def retry_material(
    material_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> MaterialOut:
    """Process a failed material again. A repeat while it is processing changes
    nothing."""
    material, topic = _material_for(db, user, material_id, write=True)
    _ensure_active(db, topic.class_id)
    _no_store(response)
    if material.status is MaterialStatus.processing:
        return _out(db, material, teacher=True)
    if material.status is not MaterialStatus.failed:
        raise AppError(
            409, "material_not_failed", "Only a material that failed can be retried."
        )
    job = _latest_job(db, material_id)
    material.status = MaterialStatus.processing
    db.commit()
    requeued = (
        job is not None
        and job.status is JobStatus.failed
        and jobs.retry(db, job.job_id, after_attempt=job.attempts)
    )
    if not requeued:
        _submit_ingestion(
            request,
            db,
            material,
            topic,
            user,
            f"material:{material_id}:retry:{idempotency_key}",
        )
    db.refresh(material)
    return _out(db, material, teacher=True)
