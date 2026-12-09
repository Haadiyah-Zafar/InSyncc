"""Seed the demo class from the synthetic pilot materials (issue #27).

    npm run demo:seed -- --teacher-email teacher@example.test
    npm run demo:seed -- --teacher-email t@example.test \\
        --other-teacher-email t2@example.test --invite student@example.test

User decision of 9 Dec 2026: the demo is set up by one command that uses the
same upload path as the API. For the seeded teacher it creates (or finds):

- the class "InSync demo: Programming Fundamentals";
- the twelve syllabus topics and their two concept units each, from
  ``fixtures/materials/manifest.json`` (P0-01 D2);
- one material per topic, stored and queued for processing exactly like an API
  upload (``app.services.material_upload``); the running backend's worker
  processes them;
- with ``--other-teacher-email``, a second class owned by that teacher with the
  isolation material (``other-class/``), for retrieval-isolation demos;
- with ``--invite``, pending invitations for existing student accounts, who
  accept them in the app (P0-03 B3).

Running it again changes nothing that already exists. Teachers must already be
seeded (``npm run auth:seed-teacher``). It prints names and counts only, never
keys. The materials are synthetic and labelled as such.
"""

import argparse
import json
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agents import materials as ingestion
from agents.core.checkpoint import checkpointer_connection
from agents.core.router import Event, EventRouter
from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.api.idempotency import record_id
from app.config import ConfigurationError, load_settings
from app.db.models import (
    Class,
    ClassMember,
    ClassStatus,
    Concept,
    MemberStatus,
    Topic,
    User,
    UserRole,
)
from app.db.session import to_sqlalchemy_url
from app.services.material_storage import MaterialStorage
from app.services.material_upload import ingestion_event, store_material

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "materials"
PILOT_CLASS = "InSync demo: Programming Fundamentals"
OTHER_CLASS = "InSync demo: other class (isolation checks)"

Submit = Callable[[Event], None]


class SeedError(RuntimeError):
    """Safe to print."""


@dataclass
class SeedReport:
    class_id: uuid.UUID | None = None
    other_class_id: uuid.UUID | None = None
    topics: int = 0
    concepts: int = 0
    materials_added: int = 0
    materials_existing: int = 0
    invited: list[str] = field(default_factory=list)


def _teacher(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(func.lower(User.email) == email.lower()))
    if user is None or user.role is not UserRole.teacher:
        raise SeedError(
            f"No teacher account for {email}. Run npm run auth:seed-teacher first."
        )
    return user


def _class(db: Session, teacher: User, name: str, key: str) -> Class:
    class_id = record_id("class", teacher.user_id, key)
    db.execute(
        insert(Class)
        .values(
            class_id=class_id,
            teacher_id=teacher.user_id,
            name=name,
            join_code=f"demo-{class_id.hex[:12]}",
            status=ClassStatus.active,
        )
        .on_conflict_do_nothing(index_elements=[Class.class_id])
    )
    db.commit()
    cls = db.get(Class, class_id)
    assert cls is not None
    if cls.status is ClassStatus.archived:
        raise SeedError(f"The demo class '{name}' is archived; nothing was changed.")
    return cls


def _topic(db: Session, teacher: User, cls: Class, entry: dict, key: str) -> Topic:
    topic_id = record_id("topic", teacher.user_id, key)
    db.execute(
        insert(Topic)
        .values(
            topic_id=topic_id,
            class_id=cls.class_id,
            name=entry["topic"],
            description="Concept units: " + "; ".join(entry["concepts"]),
        )
        .on_conflict_do_nothing(index_elements=[Topic.topic_id])
    )
    for concept in entry["concepts"]:
        db.execute(
            insert(Concept)
            .values(
                concept_id=record_id("concept", teacher.user_id, f"{key}:{concept}"),
                topic_id=topic_id,
                name=concept,
            )
            .on_conflict_do_nothing(index_elements=[Concept.concept_id])
        )
    db.commit()
    topic = db.get(Topic, topic_id)
    assert topic is not None
    return topic


def _title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def _material(
    db: Session,
    storage: MaterialStorage,
    submit: Submit,
    teacher: User,
    topic: Topic,
    entry: dict,
    report: SeedReport,
) -> None:
    path = FIXTURES / entry["file"]
    stored = store_material(
        db,
        storage,
        topic,
        material_id=record_id(
            "material", teacher.user_id, f"demo-seed:{entry['file']}"
        ),
        file_name=path.name,
        content=path.read_bytes(),
        title=_title(path),
    )
    if stored.created:
        report.materials_added += 1
        material_id = stored.material.material_id
        submit(
            ingestion_event(
                stored.material, topic, teacher.user_id, f"material:{material_id}"
            )
        )
    else:
        report.materials_existing += 1


def seed_demo(
    db: Session,
    storage: MaterialStorage,
    submit: Submit,
    *,
    teacher_email: str,
    other_teacher_email: str | None = None,
    invite: tuple[str, ...] = (),
) -> SeedReport:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    report = SeedReport()
    teacher = _teacher(db, teacher_email)
    pilot = _class(db, teacher, PILOT_CLASS, "demo-seed:pilot")
    report.class_id = pilot.class_id
    for entry in manifest["materials"]:
        if entry["class"] != "pilot":
            continue
        topic = _topic(db, teacher, pilot, entry, f"demo-seed:{entry['file']}")
        report.topics += 1
        report.concepts += len(entry["concepts"])
        _material(db, storage, submit, teacher, topic, entry, report)

    if other_teacher_email:
        other_teacher = _teacher(db, other_teacher_email)
        if other_teacher.user_id == teacher.user_id:
            raise SeedError("The other class needs a different teacher.")
        other = _class(db, other_teacher, OTHER_CLASS, "demo-seed:other")
        report.other_class_id = other.class_id
        for entry in manifest["materials"]:
            if entry["class"] == "other":
                topic = _topic(
                    db, other_teacher, other, entry, f"demo-seed:{entry['file']}"
                )
                _material(db, storage, submit, other_teacher, topic, entry, report)

    for email in invite:
        student = db.scalar(
            select(User).where(
                func.lower(User.email) == email.lower(), User.role == UserRole.student
            )
        )
        if student is None:
            raise SeedError(f"No student account for {email}; they must sign up first.")
        db.execute(
            insert(ClassMember)
            .values(
                class_id=pilot.class_id,
                student_id=student.user_id,
                status=MemberStatus.pending,
                joined_at=None,
            )
            .on_conflict_do_nothing()
        )
        db.commit()
        report.invited.append(email)
    return report


def _no_embedder():
    raise RuntimeError("the seed command never processes materials itself")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="demo:seed", description="Create the demo class from the pilot materials."
    )
    parser.add_argument("--teacher-email", required=True)
    parser.add_argument("--other-teacher-email")
    parser.add_argument("--invite", action="append", default=[], metavar="EMAIL")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 2
    missing = [
        name
        for name, value in (
            ("INSYNC_DATABASE_URL", settings.database_url),
            ("INSYNC_SUPABASE_URL", settings.supabase_url),
            ("INSYNC_SUPABASE_SERVICE_ROLE_KEY", settings.supabase_service_role_key),
        )
        if not value
    ]
    if missing:
        print("Set " + ", ".join(missing) + " in backend/.env.", file=sys.stderr)
        return 2
    url = to_sqlalchemy_url(settings.database_url.get_secret_value())
    engine = create_engine(url)
    sessions = sessionmaker(engine, expire_on_commit=False)
    storage = MaterialStorage(
        settings.supabase_url, settings.supabase_service_role_key.get_secret_value()
    )
    try:
        with checkpointer_connection(url) as checkpointer, sessions() as db:
            router = EventRouter(sessions, checkpointer)
            # Only submits jobs here; the backend's worker runs them.
            ingestion.register(router, sessions, storage, _no_embedder)
            report = seed_demo(
                db,
                storage,
                router.submit,
                teacher_email=args.teacher_email,
                other_teacher_email=args.other_teacher_email,
                invite=tuple(args.invite),
            )
    except SeedError as error:
        print(f"Not done: {error}", file=sys.stderr)
        return 1
    finally:
        storage.close()
        engine.dispose()
    print(f"Demo class: {PILOT_CLASS} ({report.class_id})")
    print(f"Topics: {report.topics}, concept units: {report.concepts}")
    print(
        f"Materials uploaded: {report.materials_added}, "
        f"already there: {report.materials_existing}"
    )
    if report.other_class_id:
        print(f"Other class: {OTHER_CLASS} ({report.other_class_id})")
    for email in report.invited:
        print(f"Invited: {email}")
    if report.materials_added:
        print("Start the backend so its worker processes the new materials.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
