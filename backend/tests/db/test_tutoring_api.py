"""Tutoring API (issue #30): sessions, history, check answers, teacher flags.

Most tests run in a rolled-back transaction on the synthetic world. The last
one starts the real app with its workflow runtime on committed data, with the
scripted model, to cover ``POST /questions`` end to end.
"""

import uuid
from collections.abc import Iterator

import pytest
from agents import tutor
from app.config import Settings
from app.db.session import get_db_session
from app.main import create_app
from app.services.retrieval import Retriever
from authsupport import SUPABASE_URL, FakeSupabase
from dbsupport import World
from fastapi.testclient import TestClient
from sqlalchemy import URL, Connection, Engine, create_engine, pool, text
from sqlalchemy.orm import Session, sessionmaker
from tutorsupport import FixedEmbedder, ScriptedText, answering, vector_literal

pytestmark = pytest.mark.db


@pytest.fixture
def supabase() -> FakeSupabase:
    return FakeSupabase()


@pytest.fixture
def api(db: Connection, supabase: FakeSupabase) -> Iterator[TestClient]:
    app = create_app(
        Settings(environment="test", supabase_url=SUPABASE_URL, _env_file=None)
    )

    def session_in_test_transaction() -> Iterator[Session]:
        with Session(bind=db, join_transaction_mode="create_savepoint") as session:
            yield session

    app.dependency_overrides[get_db_session] = session_in_test_transaction
    with TestClient(app) as client:
        app.state.auth = supabase.verifier()
        yield client


def as_(api, supabase, user_id):
    headers = {"Authorization": f"Bearer {supabase.token(user_id)}"}

    def call(method, path, json=None, key=None):
        h = dict(headers)
        if method != "GET":
            h["Idempotency-Key"] = key or str(uuid.uuid4())
        return api.request(method, path, headers=h, json=json)

    return call


def code(response) -> str:
    return response.json()["error"]["code"]


def add_interaction(db: Connection, session_id, answer=1, level=1) -> uuid.UUID:
    context = db.execute(
        text(
            "SELECT context_id FROM public.tutoring_session WHERE tutoring_session_id = :s"
        ),
        {"s": session_id},
    ).scalar_one()
    interaction = uuid.uuid4()
    db.execute(
        text(
            "INSERT INTO public.tutoring_interaction (interaction_id, context_id, "
            "tutoring_session_id, explanation_level, repeated_confusion, check_question, "
            "check_answer, summary) VALUES (:i, :c, :s, :l, false, "
            "CAST(:q AS jsonb), :a, 'summary')"
        ),
        {
            "i": interaction,
            "c": context,
            "s": session_id,
            "l": level,
            "a": answer,
            "q": '{"question": "Q?", "options": ["a", "b", "c"]}',
        },
    )
    db.execute(
        text(
            "INSERT INTO public.tutoring_message (tutoring_session_id, role, content, "
            "interaction_id) VALUES (:s, 'tutor', CAST('{\"kind\": \"answer\"}' AS jsonb), :i)"
        ),
        {"s": session_id, "i": interaction},
    )
    return interaction


# --- Sessions -------------------------------------------------------------------------


def test_an_enrolled_student_starts_a_session_at_level_one(api, supabase, world: World):
    student = as_(api, supabase, world.enrolled_a)
    started = student(
        "POST", f"/topics/{world.topic_a}/tutoring-sessions", {}, key="s1"
    )
    assert started.status_code == 201
    body = started.json()
    assert (body["level"], body["ended_at"]) == (1, None)
    again = student("POST", f"/topics/{world.topic_a}/tutoring-sessions", {}, key="s1")
    assert (again.status_code, again.json()["tutoring_session_id"]) == (
        200,
        body["tutoring_session_id"],
    )
    listed = student("GET", f"/topics/{world.topic_a}/tutoring-sessions").json()
    assert [s["tutoring_session_id"] for s in listed] == [body["tutoring_session_id"]]


def test_a_session_can_link_to_a_class_session_of_its_topic(
    api, supabase, world: World
):
    student = as_(api, supabase, world.enrolled_a)
    ok = student(
        "POST",
        f"/topics/{world.topic_a}/tutoring-sessions",
        {"class_session_id": str(world.session_a)},
    )
    assert ok.status_code == 201
    wrong = student(
        "POST",
        f"/topics/{world.topic_a}/tutoring-sessions",
        {"class_session_id": str(world.session_b)},
    )
    assert (wrong.status_code, code(wrong)) == (422, "class_session_mismatch")


@pytest.mark.parametrize(
    "who, status, error",
    [
        ("teacher_a", 403, "students_only"),
        ("pending_a", 403, "not_enrolled"),
        ("enrolled_b", 404, "topic_not_found"),
        ("unlinked_student", 404, "topic_not_found"),
    ],
)
def test_only_enrolled_students_start_sessions(
    api, supabase, world: World, who, status, error
):
    response = as_(api, supabase, getattr(world, who))(
        "POST", f"/topics/{world.topic_a}/tutoring-sessions", {}
    )
    assert (response.status_code, code(response)) == (status, error)


def test_history_is_for_the_learner_and_the_class_teacher(
    api, supabase, db, world: World
):
    session = as_(api, supabase, world.enrolled_a)(
        "POST", f"/topics/{world.topic_a}/tutoring-sessions", {}
    ).json()["tutoring_session_id"]
    path = f"/tutoring-sessions/{session}"
    assert as_(api, supabase, world.enrolled_a)("GET", path).status_code == 200
    assert as_(api, supabase, world.teacher_a)("GET", path).status_code == 200
    for other in ("teacher_b", "enrolled_b", "unlinked_student"):
        assert as_(api, supabase, getattr(world, other))("GET", path).status_code == 404
    # The teacher reads but cannot ask or end.
    teacher = as_(api, supabase, world.teacher_a)
    assert teacher("POST", f"{path}/questions", {"question": "Hi"}).status_code == 404
    assert teacher("POST", f"{path}/end").status_code == 404
    # A removed student loses the session at once.
    db.execute(
        text("DELETE FROM public.class_member WHERE class_id = :c AND student_id = :s"),
        {"c": world.class_a, "s": world.enrolled_a},
    )
    assert as_(api, supabase, world.enrolled_a)("GET", path).status_code == 404


def test_ending_is_idempotent_and_stops_questions(api, supabase, world: World):
    student = as_(api, supabase, world.enrolled_a)
    session = student("POST", f"/topics/{world.topic_a}/tutoring-sessions", {}).json()
    path = f"/tutoring-sessions/{session['tutoring_session_id']}"
    first = student("POST", f"{path}/end").json()["ended_at"]
    assert first is not None
    assert student("POST", f"{path}/end").json()["ended_at"] == first
    asked = student("POST", f"{path}/questions", {"question": "What is a loop?"})
    assert (asked.status_code, code(asked)) == (409, "session_ended")


def test_questions_need_the_tutor_runtime(api, supabase, world: World):
    student = as_(api, supabase, world.enrolled_a)
    session = student("POST", f"/topics/{world.topic_a}/tutoring-sessions", {}).json()
    asked = student(
        "POST",
        f"/tutoring-sessions/{session['tutoring_session_id']}/questions",
        {"question": "What is a loop?"},
    )
    assert (asked.status_code, code(asked)) == (503, "tutor_unavailable")


# --- Check answers and levels (P0-05 F) -------------------------------------------------------


def test_check_answers_move_the_level_by_the_approved_rules(
    api, supabase, db, world: World
):
    student = as_(api, supabase, world.enrolled_a)
    session = student("POST", f"/topics/{world.topic_a}/tutoring-sessions", {}).json()
    sid = session["tutoring_session_id"]

    def answer(selected, correct_option=1):
        interaction = add_interaction(db, sid, answer=correct_option)
        return student(
            "POST",
            f"/tutoring-interactions/{interaction}/answer",
            {"selected_option": selected},
        ).json()

    assert answer(1)["correct"] is True  # streak 1
    second = answer(1)  # two correct in a row: level 1 -> 2
    assert (second["level"], second["correct_streak"]) == (2, 0)
    wrong = answer(0)  # incorrect: level 2 -> 1
    assert (wrong["correct"], wrong["level"], wrong["correct_option"]) == (False, 1, 1)
    floor = answer(2)  # incorrect at level 1 stays at 1
    assert (floor["level"], floor["correct_streak"]) == (1, 0)
    skipped = answer(None)  # a skip changes nothing
    assert (skipped["correct"], skipped["level"]) == (None, 1)


def test_level_three_stays_at_three(api, supabase, db, world: World):
    student = as_(api, supabase, world.enrolled_a)
    sid = student("POST", f"/topics/{world.topic_a}/tutoring-sessions", {}).json()[
        "tutoring_session_id"
    ]
    db.execute(
        text(
            "UPDATE public.tutoring_session SET level = 3 "
            "WHERE tutoring_session_id = :s"
        ),
        {"s": sid},
    )
    for _ in range(2):
        result = student(
            "POST",
            f"/tutoring-interactions/{add_interaction(db, sid)}/answer",
            {"selected_option": 1},
        ).json()
    assert result["level"] == 3


def test_an_answer_is_final_and_revealed_only_after(api, supabase, db, world: World):
    student = as_(api, supabase, world.enrolled_a)
    sid = student("POST", f"/topics/{world.topic_a}/tutoring-sessions", {}).json()[
        "tutoring_session_id"
    ]
    interaction = add_interaction(db, sid, answer=2)
    history = student("GET", f"/tutoring-sessions/{sid}").json()["messages"]
    assert history[0]["correct_option"] is None  # not before answering

    path = f"/tutoring-interactions/{interaction}/answer"
    assert student("POST", path, {"selected_option": 0}).json()["correct"] is False
    assert student("POST", path, {"selected_option": 0}).status_code == 200  # repeat
    changed = student("POST", path, {"selected_option": 2})
    assert (changed.status_code, code(changed)) == (409, "already_answered")
    out_of_range = student(
        "POST",
        f"/tutoring-interactions/{add_interaction(db, sid)}/answer",
        {"selected_option": 3},
    )
    assert (out_of_range.status_code, code(out_of_range)) == (422, "invalid_option")
    history = student("GET", f"/tutoring-sessions/{sid}").json()["messages"]
    answered = [m for m in history if m["check_selected"] is not None]
    assert [(m["check_selected"], m["correct_option"]) for m in answered] == [(0, 2)]
    other = as_(api, supabase, world.enrolled_b)("POST", path, {"selected_option": 0})
    assert (other.status_code, code(other)) == (404, "interaction_not_found")


# --- Teacher flags ---------------------------------------------------------------------------------


def test_only_the_class_teacher_sees_and_resolves_flags(
    api, supabase, db, world: World
):
    sid = as_(api, supabase, world.enrolled_a)(
        "POST", f"/topics/{world.topic_a}/tutoring-sessions", {}
    ).json()["tutoring_session_id"]
    flag = db.execute(
        text(
            "INSERT INTO public.tutoring_flag (class_id, topic_id, tutoring_session_id, "
            "student_id, question) VALUES (:c, :t, :s, :u, 'What is a tuple?') "
            "RETURNING flag_id"
        ),
        {"c": world.class_a, "t": world.topic_a, "s": sid, "u": world.enrolled_a},
    ).scalar_one()
    teacher = as_(api, supabase, world.teacher_a)
    [listed] = teacher("GET", f"/classes/{world.class_a}/tutoring-flags").json()
    assert (listed["question"], listed["topic_name"], listed["resolved_at"]) == (
        "What is a tuple?",
        "Loops",
        None,
    )
    assert (
        as_(api, supabase, world.enrolled_a)(
            "GET", f"/classes/{world.class_a}/tutoring-flags"
        ).status_code
        == 403
    )
    assert (
        as_(api, supabase, world.teacher_b)(
            "POST", f"/tutoring-flags/{flag}/resolve"
        ).status_code
        == 404
    )
    resolved = teacher("POST", f"/tutoring-flags/{flag}/resolve").json()
    assert resolved["resolved_at"] is not None


# --- The real app ---------------------------------------------------------------------------------


@pytest.mark.usefixtures("quiet_queue")
def test_a_question_through_the_real_app(
    test_database_url: URL,
    support: Engine,
    committed_world: World,
    supabase: FakeSupabase,
):
    w = committed_world
    engine = create_engine(test_database_url, poolclass=pool.NullPool)
    sessions = sessionmaker(engine, expire_on_commit=False)
    scripted = answering(ScriptedText())
    material = uuid.uuid4()
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO public.learning_material (material_id, topic_id, title, "
                "file_path, status) VALUES (:m, :t, 'Loops notes', :p, 'ready')"
            ),
            {"m": material, "t": w.topic_a, "p": f"api/{material}"},
        )
        c.execute(
            text(
                "INSERT INTO public.material_chunk (material_id, chunk_index, "
                "chunk_text, embedding) VALUES (:m, 0, 'range excludes stop', "
                "CAST(:v AS extensions.vector))"
            ),
            {"m": material, "v": vector_literal(0.6)},
        )
    embedder = FixedEmbedder()
    app = create_app(
        Settings(
            environment="test",
            database_url=test_database_url.render_as_string(hide_password=False),
            supabase_url=SUPABASE_URL,
            worker_enabled=False,
            _env_file=None,
        ),
        workflows=lambda router: tutor.register(
            router,
            tutor.TutorAgent(sessions, Retriever(lambda: embedder), lambda: scripted),
        ),
    )
    try:
        with TestClient(app) as client:
            app.state.auth = supabase.verifier()
            student = as_(client, supabase, w.enrolled_a)
            sid = student("POST", f"/topics/{w.topic_a}/tutoring-sessions", {}).json()[
                "tutoring_session_id"
            ]
            reply = student(
                "POST",
                f"/tutoring-sessions/{sid}/questions",
                {"question": "Why does range stop early?"},
                key="q1",
            )
            assert reply.status_code == 200, reply.json()
            body = reply.json()
            assert (body["kind"], body["level"], body["ai_generated"]) == (
                "answer",
                1,
                True,
            )
            assert body["sources"][0]["material_title"] == "Loops notes"
            repeat = student(
                "POST",
                f"/tutoring-sessions/{sid}/questions",
                {"question": "Why does range stop early?"},
                key="q1",
            )
            assert repeat.json() == body  # same key: the same reply, no new interaction
            checked = student(
                "POST",
                f"/tutoring-interactions/{body['interaction_id']}/answer",
                {"selected_option": 1},
            ).json()
            assert (checked["correct"], checked["correct_streak"]) == (True, 1)
            history = student("GET", f"/tutoring-sessions/{sid}").json()["messages"]
            assert [m["role"] for m in history] == ["student", "tutor"]
    finally:
        engine.dispose()
