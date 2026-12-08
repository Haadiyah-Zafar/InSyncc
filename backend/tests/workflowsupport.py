"""Test-only agents and workflows for the #17 infrastructure tests.

None of these are the five InSync agents; their names start with ``test_``.
Each node logs its execution in ``insync_test_support.node_run`` (a test-only
schema, outside the application metadata), so tests can prove which steps ran
again after a restart or a repeated event.

Run as a script to dispatch one event in a separate process (restart test):
``python workflowsupport.py <actor_id> <class_id> <idempotency_key>`` with the
database URL in ``INSYNC_WORKFLOW_TEST_URL``. Prints the job ID only.
"""

import os
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from agents.core.base import AgentResult, BaseAgent, Evidence
from agents.core.checkpoint import checkpointer_connection
from agents.core.context import WorkflowContext, workflow_graph
from agents.core.review import ReviewService, register_review_kind, review_node
from agents.core.router import Event, EventRouter
from agents.core.state import InSyncState
from app.db.models import ReviewerRole
from langgraph.graph import END, START
from langgraph.runtime import Runtime
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, make_url, pool, text
from sqlalchemy.orm import Session, sessionmaker

SUPPORT_SQL = """
CREATE SCHEMA IF NOT EXISTS insync_test_support;
CREATE TABLE IF NOT EXISTS insync_test_support.node_run (
  job_id text NOT NULL,
  node text NOT NULL,
  ran_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
"""

BOARD_KIND = "test_board_change"
register_review_kind(BOARD_KIND, {"accept", "decline"})


def log_run(sessions: sessionmaker[Session], job_id: str, node: str) -> None:
    with sessions() as session:
        session.execute(
            text("INSERT INTO insync_test_support.node_run VALUES (:j, :n)"),
            {"j": job_id, "n": node},
        )
        session.commit()


def run_counts(engine: Engine, job_id: uuid.UUID) -> dict[str, int]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT node, count(*) FROM insync_test_support.node_run "
                "WHERE job_id = :j GROUP BY node"
            ),
            {"j": str(job_id)},
        )
        return {node: count for node, count in rows}


class Note(BaseModel):
    note: str


class Applied(BaseModel):
    applied: bool
    decision: str


class PrepareAgent(BaseAgent):
    """Stands in for the agent that produces a recommendation."""

    name = "test_prepare"
    output_model = Note

    def run(self, state: InSyncState) -> AgentResult:
        return AgentResult(
            Note(note=f"prepared {state['event']['type']}"),
            (Evidence(key="weak:loops", kind="weak_concept", data={"n": 1}),),
        )


class ApplyAgent(BaseAgent):
    """Stands in for the agent that runs the approved action."""

    name = "test_apply"
    output_model = Applied

    def run(self, state: InSyncState) -> AgentResult:
        review = state["reviews"]["teacher"]
        return AgentResult(
            Applied(
                applied=review["decision"] == "approve", decision=review["decision"]
            )
        )


class OtherSourceAgent(BaseAgent):
    """Adds evidence with the same key as PrepareAgent, from another source."""

    name = "test_other"
    output_model = Note

    def run(self, state: InSyncState) -> AgentResult:
        return AgentResult(
            Note(note="other"),
            (
                Evidence(key="weak:loops", kind="weak_concept", data={"n": 2}),
                Evidence(key="weak:loops", kind="weak_concept", data={"n": 3}),
            ),
        )


class BrokenAgent(BaseAgent):
    name = "test_broken"
    output_model = Note

    def run(self, state: InSyncState) -> AgentResult:
        raise ValueError("learner answer text that must never be logged")


class BadOutputAgent(BaseAgent):
    name = "test_bad_output"
    output_model = Applied

    def run(self, state: InSyncState) -> AgentResult:
        return AgentResult(Note(note="wrong model"))


def logged(agent: BaseAgent):
    node = agent.node()

    def run(state: InSyncState, runtime: Runtime[WorkflowContext]) -> dict[str, Any]:
        log_run(runtime.context.sessions, state["job_id"], agent.name)
        return node(state)

    run.__name__ = node.__name__
    return run


def review_workflow():
    graph = workflow_graph()
    graph.add_node("prepare", logged(PrepareAgent()))
    graph.add_node(
        "teacher_review",
        review_node(
            key="teacher", kind="recommendation", reviewer_role=ReviewerRole.teacher
        ),
    )
    graph.add_node("apply", logged(ApplyAgent()))
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "teacher_review")
    graph.add_edge("teacher_review", "apply")
    graph.add_edge("apply", END)
    return graph


def learner_scope(state: InSyncState):
    return None, uuid.UUID(state["event"]["student_id"])


def board_workflow():
    graph = workflow_graph()
    graph.add_node(
        "learner_review",
        review_node(
            key="learner",
            kind=BOARD_KIND,
            reviewer_role=ReviewerRole.learner,
            scope=learner_scope,
        ),
    )
    graph.add_edge(START, "learner_review")
    graph.add_edge("learner_review", END)
    return graph


def evidence_workflow():
    graph = workflow_graph()
    graph.add_node("prepare", PrepareAgent().node())
    graph.add_node("other", OtherSourceAgent().node())
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "other")
    graph.add_edge("other", END)
    return graph


def failing_workflow(agent: BaseAgent):
    graph = workflow_graph()
    graph.add_node("prepare", logged(PrepareAgent()))
    graph.add_node("broken", agent.node())
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "broken")
    graph.add_edge("broken", END)
    return graph


def build_router(sessions: sessionmaker[Session], checkpointer) -> EventRouter:
    router = EventRouter(sessions, checkpointer)
    router.add_workflow("test_review", review_workflow())
    router.add_workflow("test_board", board_workflow())
    router.add_workflow("test_evidence", evidence_workflow())
    router.add_workflow("test_broken", failing_workflow(BrokenAgent()))
    router.add_workflow("test_bad_output", failing_workflow(BadOutputAgent()))
    router.route("test.recommend", workflow="test_review", producers={"test_prepare"})
    router.route("test.board_change", workflow="test_board", producers={"api"})
    router.route("test.evidence", workflow="test_evidence", producers={"api"})
    router.route("test.broken", workflow="test_broken", producers={"api"})
    router.route("test.bad_output", workflow="test_bad_output", producers={"api"})
    return router


@contextmanager
def running_router(url) -> Iterator[tuple[EventRouter, ReviewService, Engine]]:
    """A complete, independent runtime: its own engine, sessions and saver."""
    engine = create_engine(url, poolclass=pool.NullPool)
    sessions = sessionmaker(engine, expire_on_commit=False)
    try:
        with checkpointer_connection(url) as checkpointer:
            router = build_router(sessions, checkpointer)
            yield router, ReviewService(sessions, router), engine
    finally:
        engine.dispose()


def recommend_event(
    actor_id: uuid.UUID, class_id: uuid.UUID, key: str, source: str = "test_prepare"
) -> Event:
    return Event(
        type="test.recommend",
        source=source,
        idempotency_key=key,
        actor_id=actor_id,
        class_id=class_id,
    )


if __name__ == "__main__":
    actor, class_id, key = sys.argv[1:4]
    url = make_url(os.environ["INSYNC_WORKFLOW_TEST_URL"])
    with running_router(url) as (router, _, _):
        result = router.dispatch(
            recommend_event(uuid.UUID(actor), uuid.UUID(class_id), key)
        )
    print(result.job_id)
    # The process ends here, with the run paused for the teacher.
