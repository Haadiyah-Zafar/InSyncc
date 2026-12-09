"""InSyncState merge and ownership rules (issue #17), without a database."""

import asyncio

import pytest
from agents.core.base import AgentFailed, AgentResult, BaseAgent, Evidence
from agents.core.state import (
    OwnershipError,
    check_agent_update,
    merge_evidence,
    merge_outputs,
    merge_reviews,
)
from agents.core.worker import workflow_runtime
from pydantic import BaseModel
from sqlalchemy import make_url
from sqlalchemy.orm import sessionmaker


def item(source: str, key: str, n: int) -> dict:
    return {"source": source, "key": key, "kind": "weak_concept", "data": {"n": n}}


def test_evidence_is_append_only_and_source_tagged():
    left = [item("quiz", "loops", 1)]
    merged = merge_evidence(
        left,
        [item("quiz", "loops", 2), item("tutor", "loops", 3), item("quiz", "if", 4)],
    )
    assert [(e["source"], e["key"], e["data"]["n"]) for e in merged] == [
        ("quiz", "loops", 1),  # a repeat from the same source is ignored
        ("tutor", "loops", 3),  # another source's item is kept alongside
        ("quiz", "if", 4),
    ]
    assert left == [item("quiz", "loops", 1)]  # inputs are not mutated


def test_outputs_replace_only_the_producers_own_entry():
    merged = merge_outputs({"quiz": {"a": 1}, "tutor": {"b": 2}}, {"quiz": {"a": 3}})
    assert merged == {"quiz": {"a": 3}, "tutor": {"b": 2}}


def test_a_recorded_review_decision_is_final():
    first = {
        "teacher": {
            "review_id": "r",
            "kind": "k",
            "decision": "approve",
            "payload": None,
        }
    }
    later = {
        "teacher": {
            "review_id": "r",
            "kind": "k",
            "decision": "dismiss",
            "payload": None,
        }
    }
    assert merge_reviews(first, later) == first


@pytest.mark.parametrize(
    "update",
    [
        {"outputs": {"tutor": {}}},  # another agent's output
        {"evidence": [item("tutor", "x", 1)]},  # evidence tagged as another agent
        {"reviews": {}},  # review results belong to the review node
        {"event": {}},
    ],
)
def test_agents_may_only_write_what_they_own(update):
    with pytest.raises(OwnershipError):
        check_agent_update("quiz", update)


def test_an_agent_may_write_its_own_output_and_evidence():
    update = {"outputs": {"quiz": {"x": 1}}, "evidence": [item("quiz", "k", 1)]}
    assert check_agent_update("quiz", update) is update


class Out(BaseModel):
    value: int


class Good(BaseAgent):
    name = "test_good"
    output_model = Out

    def run(self, state):
        return AgentResult(Out(value=2), (Evidence("k", "kind", {"a": 1}),))


def test_agent_node_validates_output_and_tags_evidence():
    update = Good().node()({"job_id": "j", "workflow": "w", "event": {}})  # type: ignore[typeddict-item]
    assert update == {
        "outputs": {"test_good": {"value": 2}},
        "evidence": [
            {"source": "test_good", "key": "k", "kind": "kind", "data": {"a": 1}}
        ],
    }


def test_agent_errors_keep_only_a_safe_code():
    class Boom(Good):
        name = "test_boom"

        def run(self, state):
            raise RuntimeError("secret learner text")

    with pytest.raises(AgentFailed) as raised:
        Boom().node()({})  # type: ignore[typeddict-item]
    assert raised.value.code == "agent_error"
    assert "secret" not in str(raised.value)
    assert raised.value.__cause__ is None


def test_call_async_works_outside_the_application_loop():
    async def double(x: int) -> int:
        await asyncio.sleep(0)
        return x * 2

    assert BaseAgent.call_async(double, 4) == 8


def test_without_registered_workflows_the_runtime_opens_no_connections():
    # Port 1 is closed: any connection attempt would fail or hang.
    url = make_url("postgresql+psycopg://nobody:unused@127.0.0.1:1/none")
    with workflow_runtime(url, sessionmaker(), lambda router: None) as runtime:
        assert runtime is None
