"""The application's workflows (registered at startup by ``app.main``).

Feature issues add their workflows and events here, for example material
processing, quiz generation and progress analysis:

.. code-block:: python

    router.add_workflow("progress_analysis", progress_graph())
    router.route("progress.analysis_requested", workflow="progress_analysis",
                 producers={"api"})

Requests then call ``app.state.workflows.router.submit(event)``; the background
worker (#19) runs the job, and ``GET /jobs/{job_id}`` reports its status. No
workflow is registered yet, so the worker does not start.
"""

from agents.core.router import EventRouter


def register_workflows(router: EventRouter) -> None:
    """Register the application's workflows on ``router``. None yet (#19)."""
