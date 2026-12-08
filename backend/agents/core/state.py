"""``InSyncState``: the shared state of one workflow run (issue #17).

Approved in P0-02 (Q01, 9 Nov 2026):

- One state per workflow run, keyed by the job (``job_id`` is the LangGraph
  thread ID). It is not a long-term store; its durable record is the checkpoint
  written after every graph step (C1).
- Only the owning node writes its keys (Decision B). Each agent writes
  ``outputs[<its name>]`` and evidence tagged with its own name, nothing else.
- Evidence is append-only and source-tagged. An item is identified by its source
  and key: a repeat from the same source is ignored, and items from different
  sources never overwrite each other.
- A checkpoint never writes ``LearnerContext``; each owner writes its own
  records in its own transaction.

The state holds plain JSON values only, so checkpoints never deserialize
arbitrary Python objects.
"""

from typing import Annotated, Any, NotRequired, TypedDict

# The five agents and their ownership (AGENTS.md). Feature issues register the
# real nodes; infrastructure tests use their own test-only names.
AGENT_NAMES = frozenset(
    {"tutor", "quiz", "progress", "teacher_assistant", "discussion"}
)


class OwnershipError(RuntimeError):
    """A node tried to write state it does not own. Never caught silently."""


class EventInfo(TypedDict):
    type: str
    version: int
    source: str
    actor_id: str
    class_id: str | None
    topic_id: str | None
    student_id: str | None
    payload: dict[str, Any]


class EvidenceItem(TypedDict):
    source: str  # the producing agent
    key: str  # unique per source, e.g. an answer event key
    kind: str
    data: dict[str, Any]


class ReviewResult(TypedDict):
    review_id: str
    kind: str
    decision: str
    payload: dict[str, Any] | None


def merge_outputs(
    left: dict[str, dict[str, Any]] | None, right: dict[str, dict[str, Any]] | None
) -> dict[str, dict[str, Any]]:
    """Each producer replaces only its own entry."""
    return {**(left or {}), **(right or {})}


def merge_evidence(
    left: list[EvidenceItem] | None, right: list[EvidenceItem] | None
) -> list[EvidenceItem]:
    """Append-only; the first item for a ``(source, key)`` wins."""
    merged = list(left or [])
    seen = {(item["source"], item["key"]) for item in merged}
    for item in right or []:
        identity = (item["source"], item["key"])
        if identity not in seen:
            seen.add(identity)
            merged.append(item)
    return merged


def merge_reviews(
    left: dict[str, ReviewResult] | None, right: dict[str, ReviewResult] | None
) -> dict[str, ReviewResult]:
    """A recorded decision is final: a later write for the same key is ignored."""
    merged = dict(left or {})
    for key, value in (right or {}).items():
        merged.setdefault(key, value)
    return merged


class InSyncState(TypedDict):
    job_id: str
    workflow: str
    event: EventInfo
    outputs: NotRequired[Annotated[dict[str, dict[str, Any]], merge_outputs]]
    evidence: NotRequired[Annotated[list[EvidenceItem], merge_evidence]]
    reviews: NotRequired[Annotated[dict[str, ReviewResult], merge_reviews]]


def evidence_from(state: InSyncState, *, kind: str | None = None) -> list[EvidenceItem]:
    items = state.get("evidence", [])
    return [item for item in items if kind is None or item["kind"] == kind]


def check_agent_update(agent: str, update: dict[str, Any]) -> dict[str, Any]:
    """Validate an agent node's state update against producer ownership."""
    extra = set(update) - {"outputs", "evidence"}
    if extra:
        raise OwnershipError(f"{agent} may not write {sorted(extra)}")
    outputs = update.get("outputs", {})
    if set(outputs) - {agent}:
        raise OwnershipError(f"{agent} may only write its own output")
    for item in update.get("evidence", []):
        if item.get("source") != agent:
            raise OwnershipError(f"{agent} may only add evidence tagged {agent!r}")
    return update
