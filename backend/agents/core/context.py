"""Per-run services handed to graph nodes, and the graph builder (issue #17).

The context is never stored in a checkpoint.
"""

from dataclasses import dataclass

from agents.core.state import InSyncState
from langgraph.graph import StateGraph
from sqlalchemy.orm import Session, sessionmaker


@dataclass(frozen=True)
class WorkflowContext:
    sessions: sessionmaker[Session]


def workflow_graph() -> StateGraph:
    """A new graph over ``InSyncState`` whose nodes may read ``WorkflowContext``."""
    return StateGraph(InSyncState, context_schema=WorkflowContext)
