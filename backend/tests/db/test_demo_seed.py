"""The demo seed command (issue #27): the twelve pilot materials, run twice.

Uses the rolled-back test transaction, the in-memory Storage stand-in and a
recorded job queue.
"""

import json
import uuid

import pytest
from app.demo_seed import FIXTURES, SeedError, seed_demo
from dbsupport import World
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from storagesupport import FakeStorage

pytestmark = pytest.mark.db


def email_of(db: Connection, user_id: uuid.UUID) -> str:
    return db.execute(
        text('SELECT email FROM public."user" WHERE user_id = :u'), {"u": user_id}
    ).scalar_one()


def count(db: Connection, sql: str, **params) -> int:
    return db.execute(text(sql), params).scalar_one()


def test_seed_creates_the_demo_class_once(db: Connection, world: World):
    storage, events = FakeStorage(), []
    teacher = email_of(db, world.teacher_a)
    with Session(bind=db, join_transaction_mode="create_savepoint") as session:
        first = seed_demo(
            session,
            storage.client(),
            events.append,
            teacher_email=teacher,
            other_teacher_email=email_of(db, world.teacher_b),
            invite=(email_of(db, world.unlinked_student),),
        )
        second = seed_demo(
            session,
            storage.client(),
            events.append,
            teacher_email=teacher.upper(),
            other_teacher_email=email_of(db, world.teacher_b),
        )

    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    assert (first.topics, first.concepts, first.materials_added) == (12, 24, 13)
    assert (second.materials_added, second.materials_existing) == (0, 13)
    assert second.class_id == first.class_id
    # Exactly one class, its twelve topics and their concept units.
    assert (
        count(
            db,
            "SELECT count(*) FROM public.topic WHERE class_id = :c",
            c=first.class_id,
        )
        == 12
    )
    assert (
        count(
            db,
            "SELECT count(*) FROM public.concept c JOIN public.topic t USING (topic_id) "
            "WHERE t.class_id = :c",
            c=first.class_id,
        )
        == 24
    )
    names = db.execute(
        text("SELECT name FROM public.topic WHERE class_id = :c"), {"c": first.class_id}
    ).scalars()
    assert set(names) == {
        e["topic"] for e in manifest["materials"] if e["class"] == "pilot"
    }
    # Every material stored once, queued once, processing.
    assert len(storage.objects) == 13 and len(events) == 13
    assert {e.type for e in events} == {"material.uploaded"}
    assert (
        count(
            db,
            "SELECT count(*) FROM public.learning_material m JOIN public.topic t "
            "USING (topic_id) WHERE t.class_id = :c AND m.status = 'processing'",
            c=first.class_id,
        )
        == 12
    )
    # The isolation material belongs to the other teacher's class only.
    other_paths = [p for p in storage.objects if str(first.other_class_id) in p]
    assert len(other_paths) == 1
    assert b"KESTREL-ISOLATION-7Q4" in storage.objects[other_paths[0]][0]
    # The invited student has a pending invitation.
    assert (
        count(
            db,
            "SELECT count(*) FROM public.class_member WHERE class_id = :c "
            "AND student_id = :s AND status = 'pending'",
            c=first.class_id,
            s=world.unlinked_student,
        )
        == 1
    )


def test_seed_needs_seeded_teacher_and_student_accounts(db: Connection, world: World):
    storage = FakeStorage()
    with Session(bind=db, join_transaction_mode="create_savepoint") as session:
        with pytest.raises(SeedError, match="auth:seed-teacher"):
            seed_demo(
                session,
                storage.client(),
                lambda event: None,
                teacher_email=email_of(db, world.enrolled_a),  # a student
            )
        with pytest.raises(SeedError, match="sign up first"):
            seed_demo(
                session,
                storage.client(),
                lambda event: None,
                teacher_email=email_of(db, world.teacher_a),
                invite=("nobody@example.test",),
            )
