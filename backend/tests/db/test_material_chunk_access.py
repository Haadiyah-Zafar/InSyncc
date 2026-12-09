"""Who may read material chunks (issue #28): the database rules (RLS, the
second layer) give the class teacher and enrolled students only, like materials."""

import uuid

import pytest
from dbsupport import World, read_ids
from sqlalchemy import Connection, text

pytestmark = pytest.mark.db


def test_only_class_readers_see_chunks(db: Connection, world: World):
    material_id = uuid.uuid4()
    db.execute(
        text(
            "INSERT INTO public.learning_material "
            "(material_id, topic_id, title, file_path, status) "
            "VALUES (:m, :t, 'Loops', :p, 'ready')"
        ),
        {"m": material_id, "t": world.topic_a, "p": f"x/{material_id}/h/a.md"},
    )
    chunk_id = db.execute(
        text(
            "INSERT INTO public.material_chunk "
            "(material_id, chunk_index, chunk_text, embedding) "
            "VALUES (:m, 0, 'A loop repeats.', "
            "CAST(array_fill(0.01::real, ARRAY[2048]) AS extensions.vector)) "
            "RETURNING chunk_id"
        ),
        {"m": material_id},
    ).scalar_one()
    readers = {"teacher_a", "enrolled_a"}
    for name in (
        "teacher_a",
        "teacher_b",
        "enrolled_a",
        "pending_a",
        "declined_a",
        "enrolled_b",
        "unlinked_student",
    ):
        seen = read_ids(db, getattr(world, name), "material_chunk", "chunk_id")
        assert (chunk_id in seen) == (name in readers), name


def test_chunk_positions_are_unique_per_material(db: Connection, world: World):
    material_id = uuid.uuid4()
    db.execute(
        text(
            "INSERT INTO public.learning_material "
            "(material_id, topic_id, title, file_path, status) "
            "VALUES (:m, :t, 'Loops', :p, 'ready')"
        ),
        {"m": material_id, "t": world.topic_a, "p": f"y/{material_id}/h/a.md"},
    )
    insert = text(
        "INSERT INTO public.material_chunk "
        "(material_id, chunk_index, chunk_text, embedding) "
        "VALUES (:m, :i, 't', "
        "CAST(array_fill(0.01::real, ARRAY[:d]) AS extensions.vector))"
    )
    db.execute(insert, {"m": material_id, "i": 0, "d": 2048})
    with pytest.raises(Exception):
        with db.begin_nested():
            db.execute(insert, {"m": material_id, "i": 0, "d": 2048})
    with pytest.raises(Exception):  # the column only takes 2048 dimensions
        with db.begin_nested():
            db.execute(insert, {"m": material_id, "i": 1, "d": 1024})
