"""``BaseAgent``: shared execution, output validation and error handling (#17).

An agent implements :meth:`BaseAgent.run`, returning its output model and any
evidence. :meth:`BaseAgent.node` turns it into a LangGraph node that:

- validates the output against the agent's ``output_model`` (stored as JSON);
- tags every evidence item with the agent's own name;
- refuses any write the agent does not own (``OwnershipError``);
- wraps unexpected failures in ``AgentFailed`` with a safe code only, so no
  exception text (which could hold learner data) reaches logs or clients. A
  model gateway failure (#18) keeps its outcome as ``model_<outcome>``, so the
  background worker (#19) can tell a temporary outage (``model_unavailable``)
  from a failure that a retry would repeat.

Nodes run synchronously in a worker thread (database sessions are sync, see
``app/db/session.py``). ``call_async`` runs an async call, such as the #18 model
gateway, on the application's event loop from that thread.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar, TypeVar

import anyio.from_thread
from agents.core.state import EvidenceItem, InSyncState, check_agent_update
from app.llm.errors import LLMError
from pydantic import BaseModel, ValidationError

T = TypeVar("T")


class AgentFailed(RuntimeError):
    """An agent step failed. ``code`` is safe to log; details are not kept."""

    def __init__(self, agent: str, code: str):
        super().__init__(f"{agent}: {code}")
        self.agent = agent
        self.code = code


@dataclass(frozen=True)
class Evidence:
    key: str
    kind: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentResult:
    output: BaseModel
    evidence: tuple[Evidence, ...] = ()


class BaseAgent(ABC):
    name: ClassVar[str]
    output_model: ClassVar[type[BaseModel]]

    @abstractmethod
    def run(self, state: InSyncState) -> AgentResult: ...

    def node(self) -> Callable[[InSyncState], dict[str, Any]]:
        def run_node(state: InSyncState) -> dict[str, Any]:
            try:
                result = self.run(state)
                output = self.output_model.model_validate(
                    result.output.model_dump(mode="python")
                )
            except AgentFailed:
                raise
            except LLMError as error:
                raise AgentFailed(self.name, f"model_{error.outcome}") from None
            except ValidationError:
                raise AgentFailed(self.name, "invalid_output") from None
            except Exception:
                raise AgentFailed(self.name, "agent_error") from None
            evidence: list[EvidenceItem] = [
                {"source": self.name, "key": e.key, "kind": e.kind, "data": e.data}
                for e in result.evidence
            ]
            update: dict[str, Any] = {
                "outputs": {self.name: output.model_dump(mode="json")}
            }
            if evidence:
                update["evidence"] = evidence
            return check_agent_update(self.name, update)

        run_node.__name__ = f"{self.name}_node"
        return run_node

    @staticmethod
    def call_async(func: Callable[..., Awaitable[T]], *args: Any) -> T:
        """Run an async call from a node (a worker thread)."""
        if getattr(anyio.from_thread.threadlocals, "current_token", None) is None:
            # Not an AnyIO worker thread of the application (scripts, tests).
            return asyncio.run(func(*args))  # type: ignore[arg-type]
        return anyio.from_thread.run(func, *args)
